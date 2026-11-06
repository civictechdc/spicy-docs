"""Stream explicit PDF pages through the remote harness, retaining unqualified observations.

Unlike qualification, capture has no answer key and never reports source accuracy.
Requests are compressed once per page; response journals and recognizers are shared
with the qualification harness. A caller owns chunk scheduling and remote retention.
"""

from __future__ import annotations

import argparse
import base64
import copy
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from time import monotonic

from spicy_docs.extraction import DefaultReader, ExtractionError, Raster
from spicy_docs.transport.credentials import read_api_key
from tools.analysis import ocr_remote as remote
from tools.analysis.ocr_qualification import retained_json


def implementation():
    return {**remote.implementation(), "capture": remote.pin(Path(__file__))}


def _write_exact(path, payload):
    """Close a local write interrupted before its seal, only for identical bytes."""
    if path.exists():
        if path.read_bytes() != payload:
            raise ValueError("Existing unsealed artifact differs from its reconstructed bytes")
        return remote.pin(path)
    return remote.write_bytes(path, payload)


def _json_exact(path, value):
    return _write_exact(path, remote.encoded(value) + b"\n")


def prepare(
    manifest,
    output,
    *,
    configuration,
    dpi=300,
    max_pages=100,
    max_source_bytes=128 * 1024**2,
    max_pixels=20_000_000,
    max_request_bytes=16 * 1024**2,
    min_free_bytes=8 * 1024**3,
    orientation=None,
):
    """Freeze a bounded source/page selection; make no model calls or rasters."""
    manifest, output = Path(manifest).resolve(), Path(output).resolve()
    value = json.loads(manifest.read_bytes())
    if value.get("version") != 1 or not value.get("scope") or not value.get("sources"):
        raise ValueError("Capture requires version 1, scope and explicit sources")
    limits = {
        "max_pages": max_pages,
        "max_source_bytes": max_source_bytes,
        "max_pixels": max_pixels,
        "max_request_bytes": max_request_bytes,
        "min_free_bytes": min_free_bytes,
    }
    if any(type(v) is not int or v < 1 for v in limits.values()):
        raise ValueError("Capture bounds must be positive integers")
    if configuration.get("service_tier") not in {"flex", "default", "standard"}:
        raise ValueError("Capture requires an explicit online service tier")
    backend = remote.recognizer(configuration)
    configuration = {
        **copy.deepcopy(configuration),
        "generation": backend.generation,
        "prompt": backend.prompt,
        "schema": backend.outcome_schema,
    }
    DefaultReader(dpi=dpi, max_pixels=max_pixels)
    selected, seen, sources = 0, set(), []
    for source in value["sources"]:
        identity, pages = source["id"], source["pages"]
        if not re.fullmatch(r"[a-z0-9_-]+", identity) or identity in seen:
            raise ValueError("Capture source IDs must be unique filename-safe identifiers")
        seen.add(identity)
        count = source["physical_pages"]
        if type(count) is not int or count < 1 or not isinstance(pages, list) or not pages:
            raise ValueError("Capture needs physical page counts and a nonempty page list")
        if any(type(p) is not int or not 1 <= p <= count for p in pages) or pages != sorted(set(pages)):
            raise ValueError("Capture pages must be distinct, increasing and inside the original")
        original = source["original"]
        path = Path(original["path"]).resolve()
        if not 0 < original["bytes"] <= max_source_bytes or path.stat().st_size != original["bytes"]:
            raise ValueError("Capture original exceeds the source bound or changed size")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if original["sha256"] != actual:
            raise ValueError("Capture original differs from its pinned digest")
        sources.append({**source, "original": {**original, "path": str(path)}})
        selected += len(pages)
    if selected > max_pages:
        raise ValueError("Capture selection exceeds max_pages")
    if orientation is not None:
        for item in orientation.values():
            remote.verified(item)
    plan = {
        "version": 1,
        "purpose": "capture",
        "scope": value["scope"],
        "manifest": remote.pin(manifest),
        "sources": sources,
        "configuration": configuration,
        "reader": {"dpi": dpi, "max_pixels": max_pixels},
        "orientation": orientation,
        "limits": limits,
        "implementation": implementation(),
    }
    output.mkdir(parents=True, exist_ok=False)
    remote.write_new(output / "plan-pin.json", remote.write_new(output / "plan.json", plan))
    return {"status": "prepared", "pages": selected, "model_calls": 0}


def _orient(image, policy):
    if policy is None:
        return image, {"method": "publisher-render", "clockwise_degrees": 0}
    from PIL import Image

    command = [
        policy["binary"]["path"],
        "stdin",
        "stdout",
        "--psm",
        "0",
        "-l",
        "osd",
        "--tessdata-dir",
        str(Path(policy["osd_data"]["path"]).parent),
    ]
    process = subprocess.run(command, input=image.data, capture_output=True, timeout=60, check=False)
    stdout, stderr = process.stdout.decode(errors="replace"), process.stderr.decode(errors="replace")
    match = re.search(r"Rotate: (0|90|180|270)\b", stdout)
    angle = int(match.group(1)) if process.returncode == 0 and match else 0

    def confidence(label):
        found = re.search(rf"(?m)^{label}: ([0-9]+(?:\.[0-9]+)?)$", stdout)
        return float(found.group(1)) if found else None

    script = re.search(r"(?m)^Script: (.+)$", stdout)
    evidence = {
        "method": "tesseract-osd",
        "command": command,
        "returncode": process.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "clockwise_degrees": angle,
        "orientation_suggestion_available": bool(process.returncode == 0 and match),
        # A successful OSD invocation can still choose an upside-down image.
        # Its confidence is evidence, not a source-reviewed orientation decision.
        "orientation_resolved": False,
        "orientation_confidence": confidence("Orientation confidence"),
        "script": script.group(1) if script else None,
        "script_confidence": confidence("Script confidence"),
        "unrotated_image_sha256": remote.digest(image.data),
    }
    if not angle:
        return image, evidence
    with Image.open(io.BytesIO(image.data)) as source:
        rotated = source.transpose(
            {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[angle]
        )
        encoded = io.BytesIO()
        rotated.save(encoded, format="PNG")
        return Raster(encoded.getvalue(), rotated.width, rotated.height), evidence


def _request_image(body, provider, member):
    from PIL import Image

    if provider == "gemini":
        data = body["contents"][0]["parts"][0]["inlineData"]["data"]
    else:
        data = body["input"][0]["content"][0]["image_url"].split(";base64,", 1)[1]
    decoded = base64.b64decode(data, validate=True)
    if remote.digest(decoded) != member["image"]["sha256"] or len(decoded) != member["image"]["bytes"]:
        raise ValueError("Retained request image differs from the prepared page")
    with Image.open(io.BytesIO(decoded)) as image:
        if image.format != "PNG" or image.size != (member["image"]["width"], member["image"]["height"]):
            raise ValueError("Retained image dimensions or media type differ")
    return Raster(decoded, member["image"]["width"], member["image"]["height"])


def _prepared(output, index, source, number, plan, document):
    path = output / f"page-{index:05}.json"
    binding = {
        "key": f"{source['id']}-p{number}",
        "source_id": source["id"],
        "source_sha256": source["original"]["sha256"],
        "page": number,
        "plan_sha256": remote.pin(output / "plan.json")["sha256"],
    }
    if path.exists() and (output / f"page-pin-{index:05}.json").exists():
        member = json.loads(
            remote.verified(json.loads((output / f"page-pin-{index:05}.json").read_bytes())).read_bytes()
        )
        if any(member.get(k) != v for k, v in binding.items()):
            raise ValueError("Retained page belongs to different source/configuration")
        if Path(member["request"]["path"]).stat().st_size > plan["limits"]["max_request_bytes"] + 1024:
            raise ValueError("Retained compressed request exceeds its bound")
        with gzip.open(remote.verified(member["request"]), "rb") as stream:
            payload = stream.read(plan["limits"]["max_request_bytes"] + 1)
        if len(payload) > plan["limits"]["max_request_bytes"] or remote.digest(payload) != member["request_sha256"]:
            raise ValueError("Retained request digest or size differs")
        body = json.loads(payload)
        image = _request_image(body, plan["configuration"]["provider"], member)
        if remote.recognizer(plan["configuration"]).prepare_request(image) != body:
            raise ValueError("Retained request differs from the configured recognizer")
        return member, body, image
    if document is None:
        raise ValueError("A missing page render requires the verified original")
    image, orientation = _orient(document.page(number).render(), plan["orientation"])
    body = remote.recognizer(plan["configuration"]).prepare_request(image)
    payload = remote.encoded(body)
    if len(payload) > plan["limits"]["max_request_bytes"]:
        raise ValueError("One rendered request exceeds max_request_bytes")
    request = _write_exact(output / f"request-{index:05}.json.gz", gzip.compress(payload, mtime=0))
    member = {
        **binding,
        "key": f"{source['id']}-p{number}",
        "request": request,
        "request_sha256": remote.digest(payload),
        "orientation": orientation,
        "image": {
            "sha256": remote.digest(image.data),
            "bytes": len(image.data),
            "width": image.width,
            "height": image.height,
        },
    }
    _json_exact(output / f"page-pin-{index:05}.json", _json_exact(path, member))
    return member, body, image


def _observe(plan, body, image, answer):
    if "response" not in answer:
        return {"status": "provider_failed", "error": answer["error"]}

    class Replay:
        last_metadata = answer.get("transport")

        def generate(self, model, request):
            if model != plan["configuration"]["model"] or request != body:
                raise ValueError("Recognition replay differs from the actual paid request")
            return copy.deepcopy(answer["response"])

    try:
        reading = remote.recognizer(plan["configuration"], Replay()).recognize(image)
    except ExtractionError as error:
        # The complete raw response/request already have their own immutable pins.
        return {"status": "recognition_failed", "error": {"type": type(error).__name__, "message": str(error)[:500]}}
    return {
        "status": "observed_unqualified",
        "text": reading.text,
        "outcome": reading.raw.get("outcome"),
        "configuration": reading.configuration,
        "issues": retained_json(reading.issues),
        "model_geometry": None,
    }


def run(output, client):
    """Capture one bounded chunk; reuse closed pages before opening the original."""
    output = Path(output).resolve()
    with remote.locked(output):
        plan = json.loads(remote.verified(json.loads((output / "plan-pin.json").read_bytes())).read_bytes())
        if plan.get("purpose") != "capture" or plan["implementation"] != implementation():
            raise ValueError("Capture implementation/runtime changed; use a new output")
        remote.verified(plan["manifest"])
        for item in (plan["orientation"] or {}).values():
            remote.verified(item)
        rows, index = [], 0
        for source in plan["sources"]:
            # Reopen once per chunk, and only if a missing request requires a render.
            missing = any(not (output / f"page-pin-{index + n:05}.json").exists() for n in range(len(source["pages"])))
            context = None
            document = None
            if missing:
                body = remote.verified(source["original"]).read_bytes()
                context = DefaultReader(**plan["reader"]).open(body, "application/pdf")
                document = context.__enter__()
                if document.page_count != source["physical_pages"]:
                    context.__exit__(None, None, None)
                    raise ValueError("Original physical page count differs from the selection")
            try:
                for number in source["pages"]:
                    if (
                        shutil.disk_usage(output).free
                        < plan["limits"]["min_free_bytes"] + 3 * plan["limits"]["max_request_bytes"]
                    ):
                        raise ValueError("Insufficient disk for the next bounded page beside the retained reserve")
                    started = monotonic()
                    member, body, image = _prepared(output, index, source, number, plan, document)
                    result_path = output / f"observation-{index:05}.json"
                    prior_attempt = (
                        result_path.exists()
                        or (output / f"observation-pin-{index:05}.json").exists()
                        or (output / "completion.json").exists()
                    )
                    if prior_attempt and not (output / f"response-pin-{index:05}.json").exists():
                        raise ValueError("Retained observation lost its paid-response journal; do not resubmit")
                    answer, response = remote.online_request(
                        output, index, member, body, plan["configuration"]["model"], client
                    )
                    seal = output / f"observation-pin-{index:05}.json"
                    if seal.exists():
                        result_pin = json.loads(seal.read_bytes())
                        result = json.loads(remote.verified(result_pin).read_bytes())
                        if (
                            result["page"] != remote.pin(output / f"page-{index:05}.json")
                            or result["response"] != response
                        ):
                            raise ValueError("Retained observation differs from its page/response")
                    else:
                        result = {
                            "page": remote.pin(output / f"page-{index:05}.json"),
                            "response": response,
                            **_observe(plan, body, image, answer),
                        }
                        result_pin = _json_exact(result_path, result)
                        _json_exact(seal, result_pin)
                    rows.append(
                        {
                            "source_id": source["id"],
                            "page": number,
                            "status": result["status"],
                            "observation": result_pin,
                            "request": member["request"],
                            "seconds_this_invocation": monotonic() - started,
                        }
                    )
                    print(json.dumps({"page": member["key"], "status": result["status"]}), flush=True)
                    index += 1
                    if result["status"] != "observed_unqualified":
                        return _report(output, plan, rows)
            finally:
                if context is not None:
                    context.__exit__(None, None, None)
        return _report(output, plan, rows)


def _report(output, plan, rows):
    expected = sum(len(s["pages"]) for s in plan["sources"])
    states = dict(Counter(row["status"] for row in rows))
    result = {
        "status": "observed_unqualified" if states.get("observed_unqualified") == expected else "incomplete",
        "plan": remote.pin(output / "plan.json"),
        "expected_pages": expected,
        "pages": rows,
        "states": states,
        "qualified_pages": 0,
        "limit": "Capture is provider/schema completion, not financial accuracy or source completeness.",
    }
    path = output / "completion.json"
    if path.exists():
        previous = json.loads(path.read_bytes())

        def stable(value):
            return {
                **value,
                "pages": [{k: v for k, v in row.items() if k != "seconds_this_invocation"} for row in value["pages"]],
            }

        if stable(previous) != stable(result):
            raise ValueError("Retained capture completion differs from replay")
        return previous
    remote.write_new(path, result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare")
    prep.add_argument("manifest", type=Path)
    prep.add_argument("output", type=Path)
    prep.add_argument("--configuration", type=Path, required=True)
    prep.add_argument("--orientation", type=Path)
    prep.add_argument("--dpi", type=int, default=300)
    prep.add_argument("--max-pages", type=int, default=100)
    prep.add_argument("--max-request-bytes", type=int, default=16 * 1024**2)
    live = actions.add_parser("run")
    live.add_argument("output", type=Path)
    live.add_argument("--env-file", type=Path)
    live.add_argument("--timeout", type=float, default=900)
    args = parser.parse_args(argv)
    if args.action == "prepare":
        result = prepare(
            args.manifest,
            args.output,
            configuration=json.loads(args.configuration.read_bytes()),
            orientation=json.loads(args.orientation.read_bytes()) if args.orientation else None,
            dpi=args.dpi,
            max_pages=args.max_pages,
            max_request_bytes=args.max_request_bytes,
        )
    else:
        plan = json.loads((args.output / "plan.json").read_bytes())
        provider = plan["configuration"]["provider"]
        name = "OPENAI_API_KEY" if provider == "openai" else "GEMINI_API_KEY"
        key = read_api_key(args.env_file, name) if args.env_file else os.environ.get(name, "")
        factory = remote.OpenAIClient if provider == "openai" else remote.GeminiClient
        with factory(api_key=key, timeout=args.timeout) as client:
            result = run(args.output, client)
    print(json.dumps(result), flush=True)
    return int(result["status"] == "incomplete")


if __name__ == "__main__":
    raise SystemExit(main())
