"""Qualify retained Gemini/OpenAI page requests in standard, Flex or Batch mode.

Requests are frozen before submission. Collection polls once and never submits
work, retries failed items, substitutes a model or converts pending work to success.
"""

from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import importlib.metadata
import inspect
import json
import os
import re
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

from spicy_docs.extraction import DefaultReader, DocumentExtractor, ExtractionError, FullPage
from spicy_docs.extraction.gemini import Gemini, GeminiClient
from spicy_docs.extraction.openai import OpenAI, OpenAIClient
from spicy_docs.transport.credentials import CredentialRefusedError, read_api_key
from tools.analysis.ocr_qualification import load_manifest, qualify
from tools.analysis.ocr_remote_providers import encoded, protocol


def digest(value):
    return hashlib.sha256(value).hexdigest()


def pin(path):
    body = path.read_bytes()
    return {"path": str(path.resolve()), "sha256": digest(body), "bytes": len(body)}


def verified(value):
    path = Path(value["path"])
    if pin(path) != value:
        raise ValueError("Batch input or retained result changed: " + str(path))
    return path


def write_new(path, value):
    return write_bytes(path, encoded(value) + b"\n")


def write_bytes(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return pin(path)


def implementation():
    from spicy_docs.extraction import _structured, api, gemini, model, openai, pages, remote
    from tools.analysis import ocr_qualification, ocr_remote_providers

    return {
        "files": [
            pin(Path(inspect.getfile(module)))
            for module in (
                api,
                gemini,
                model,
                pages,
                openai,
                remote,
                _structured,
                ocr_qualification,
                ocr_remote_providers,
            )
        ]
        + [pin(Path(__file__))],
        "python": sys.version.split()[0],
        "packages": {name: importlib.metadata.version(name) for name in ("pymupdf", "pillow", "jsonschema")},
    }


def recognizer(config, client=None):
    factory = {"gemini": Gemini, "openai": OpenAI}[config.get("provider", "gemini")]
    kwargs = {"detail": config["detail"]} if factory is OpenAI else {}
    return factory(
        client,
        model=config["model"],
        mode=config["mode"],
        prompt=config["prompt"],
        generation=config["generation"],
        outcome_schema=config["schema"],
        service_tier=config.get("service_tier"),
        **kwargs,
    )


def prepare(
    manifest_path,
    output,
    *,
    model,
    prompt=None,
    schema=None,
    generation=None,
    split="all",
    dpi=300,
    provider="gemini",
    execution_mode="batch",
    detail="high",
    max_batch_bytes=8 * 1024**2,
    max_requests=200,
    max_total_bytes=256 * 1024**2,
):
    """Render only selected pages and retain the exact independent requests; no API access."""
    if not 1024 <= max_batch_bytes <= 16 * 1024**2 or max_requests < 1 or max_total_bytes < max_batch_bytes:
        raise ValueError("Require bounded batches of 1 KiB..16 MiB and positive request/total limits")
    if split not in {"all", "development", "heldout"}:
        raise ValueError("Invalid qualification split")
    manifest_path, output = Path(manifest_path).resolve(), Path(output).resolve()
    manifest = load_manifest(manifest_path)
    cases = [case for case in manifest["cases"] if split == "all" or case["split"] == split]
    if not cases or sum(len(case["pages"]) for case in cases) > max_requests:
        raise ValueError("Selected page count is empty or exceeds max_requests")
    if provider not in {"gemini", "openai"} or execution_mode not in {"standard", "flex", "batch"}:
        raise ValueError("Choose gemini/openai and standard/flex/batch")
    kind = provider
    adapter = protocol({"provider": kind})
    config = {
        "provider": kind,
        "model": model,
        "mode": "structured" if schema is not None else "single",
        "prompt": prompt,
        "schema": schema,
        "generation": generation,
        "detail": detail,
        "service_tier": ("flex" if execution_mode == "flex" else "default" if kind == "openai" else "standard")
        if execution_mode != "batch"
        else None,
    }
    provider = recognizer(config)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", model):
        raise ValueError("model must be a provider model name")
    reader = DefaultReader(dpi=dpi)
    output.mkdir(parents=True, exist_ok=False)
    (output / "input-manifest.json").write_bytes(manifest_path.read_bytes())
    run_id, jobs, members, queued, total_bytes = uuid.uuid4().hex, [], [], [], 0

    def display_name():
        return f"spicy-ocr-{run_id}-{len(jobs)}"

    def flush():
        nonlocal queued, total_bytes
        if queued:
            body = adapter.input_bytes(display_name(), queued)
            total_bytes += len(body)
            if total_bytes > max_total_bytes:
                raise ValueError("Prepared request bytes exceed max_total_bytes")
            job = {
                "index": len(jobs),
                "display_name": display_name(),
                "keys": [item["metadata"]["key"] for item in queued],
                "input": write_bytes(output / f"batch-{len(jobs):05}.{adapter.suffix}", body),
            }
            jobs.append(job)
            queued = []

    for case in cases:
        source_path = (manifest_path.parent / case["source"]).resolve()
        if source_path.stat().st_size > 64 * 1024**2:
            raise ValueError("Source exceeds the qualification extractor's 64 MiB input bound")
        source = source_path.read_bytes()
        if digest(source) != case["sha256"]:
            raise ValueError("Source digest differs for " + case["id"])
        with reader.open(source, case["media_type"]) as document:
            numbers = [page["page"] for page in case["pages"]]
            if any(number > document.page_count for number in numbers) or (
                case["whole_document"] and numbers != list(range(1, document.page_count + 1))
            ):
                raise ValueError("Page selection differs from the actual source: " + case["id"])
            for number in numbers:
                page = document.page(number)
                raster = page.render()
                request = provider.prepare_request(raster)
                key = f"{case['id']}-p{number}"
                metadata = {"key": key, "request_sha256": digest(encoded(request))}
                item = {"metadata": metadata, "request": request}
                if len(adapter.input_bytes(display_name(), [item])) > max_batch_bytes:
                    raise ValueError("One page exceeds max_batch_bytes; reduce DPI or use a larger explicit limit")
                if queued and len(adapter.input_bytes(display_name(), [*queued, item])) > max_batch_bytes:
                    flush()
                queued.append(item)
                members.append(
                    {
                        **metadata,
                        "case_id": case["id"],
                        "page": number,
                        "job": len(jobs),
                        "source_sha256": case["sha256"],
                        "image_sha256": digest(raster.data),
                        "image_bytes": len(raster.data),
                        "width": raster.width,
                        "height": raster.height,
                    }
                )
    flush()
    plan = {
        "version": 1,
        "provider": kind,
        "execution_mode": execution_mode,
        "run_id": run_id,
        "manifest": pin(manifest_path),
        "split": split,
        "configuration": {
            **config,
            "model": model,
            "mode": provider.mode,
            "prompt": provider.prompt,
            "schema": provider.outcome_schema,
            "generation": provider.generation,
        },
        "reader": {"dpi": dpi},
        "jobs": jobs,
        "requests": members,
        "limits": {
            "max_batch_bytes": max_batch_bytes,
            "max_requests": max_requests,
            "max_total_bytes": max_total_bytes,
        },
        "implementation": implementation(),
        "scope": manifest["scope"],
    }
    plan_pin = write_new(output / "plan.json", plan)
    write_new(output / "plan-pin.json", plan_pin)
    return {
        "status": "prepared",
        "jobs": len(jobs),
        "requests": len(members),
        "request_bytes": total_bytes,
        "plan": plan_pin,
        "model_calls": 0,
    }


@contextmanager
def locked(output):
    with (output / ".lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def load_plan(output):
    plan = json.loads(verified(json.loads((output / "plan-pin.json").read_text())).read_bytes())
    if plan["version"] != 1 or plan["implementation"] != implementation():
        raise ValueError("Batch harness implementation or runtime differs from the prepared run")
    for job in plan["jobs"]:
        verified(job["input"])
    verified(plan["manifest"])
    if plan["execution_mode"] != "batch":
        for index, member in enumerate(plan["requests"]):
            seal = output / f"response-pin-{index:05}.json"
            if seal.exists():
                _online_response(output, index, member)
    return plan


def _error(error):
    return {"type": type(error).__name__, "message": str(error), "details": getattr(error, "details", None)}


def _upload(output, client, job):
    receipt = output / f"uploaded-{job['index']:05}.json"
    if receipt.exists():
        saved = json.loads(receipt.read_bytes())
        verified(saved["operation"])
        if saved["input"] != job["input"]:
            raise ValueError("Uploaded file names a changed input")
        return saved
    intent = output / f"upload-intent-{job['index']:05}.json"
    if intent.exists():
        raise ValueError("Upload outcome is unresolved; attach-file with its known provider file id")
    write_new(intent, {"input": job["input"]})
    try:
        value = client.upload_batch(verified(job["input"]).read_bytes())
        captured = write_new(output / f"uploaded-operation-{job['index']:05}.json", value)
        if not re.fullmatch(r"file-[A-Za-z0-9_-]+", value.get("id", "")):
            raise ValueError("Provider returned an invalid uploaded file id")
        saved = {"file_id": value["id"], "input": job["input"], "operation": captured}
        write_new(receipt, saved)
        return saved
    except Exception as error:
        write_new(output / f"upload-error-{uuid.uuid4().hex}.json", _error(error))
        raise


def _submitted(output, job):
    value = json.loads((output / f"submitted-{job['index']:05}.json").read_bytes())
    captured = json.loads(verified(value["operation"]).read_bytes())
    if value["input"] != job["input"] or (captured.get("name") or captured.get("id")) != value["name"]:
        raise ValueError("Submitted batch names a changed input or operation")
    return value


def submit(output, client):
    """Submit untouched chunks; uncertain POSTs require an explicit verified attachment."""
    output = Path(output).resolve()
    with locked(output):
        plan = load_plan(output)
        if plan["execution_mode"] != "batch":
            raise ValueError("Use run for standard/flex mode")
        adapter = protocol(plan)
        for job in plan["jobs"]:
            if (output / f"submitted-{job['index']:05}.json").exists():
                _submitted(output, job)
                continue
            upload = _upload(output, client, job) if plan["provider"] == "openai" else None
            intent = output / f"submission-intent-{job['index']:05}.json"
            if intent.exists():
                raise ValueError("Submission outcome is unresolved; attach its known provider job before resuming")
            write_new(intent, {"input": job["input"], "plan": pin(output / "plan.json")})
            try:
                operation = adapter.submit(client, job, plan, verified(job["input"]).read_bytes(), upload)
                captured = write_new(output / f"submitted-operation-{job['index']:05}.json", operation)
                value = {"name": adapter.name(operation), "operation": captured, "input": job["input"]}
                if upload:
                    value["file_id"] = upload["file_id"]
                write_new(output / f"submitted-{job['index']:05}.json", value)
            except Exception as error:
                write_new(output / f"submission-error-{job['index']:05}.json", _error(error))
                raise
        return {"status": "submitted", "jobs": len(plan["jobs"]), "requests": len(plan["requests"])}


def attach(output, client, index, name, *, file=False):
    """Reconcile a known uploaded file or batch after a lost reply; never submit work."""
    output = Path(output).resolve()
    with locked(output):
        plan = load_plan(output)
        if plan["execution_mode"] != "batch" or not 0 <= index < len(plan["jobs"]):
            raise ValueError("Batch index is outside the prepared run")
        job, adapter = plan["jobs"][index], protocol(plan)
        if file:
            if plan["provider"] != "openai" or not (output / f"upload-intent-{index:05}.json").exists():
                raise ValueError("Only an attempted OpenAI file upload can be attached")
            data = client.file_content(name)
            captured = write_bytes(output / f"attachment-file-{uuid.uuid4().hex}.jsonl", data)
            if data != verified(job["input"]).read_bytes():
                raise ValueError("Uploaded file differs from the prepared input")
            return write_new(
                output / f"uploaded-{index:05}.json", {"file_id": name, "operation": captured, "input": job["input"]}
            )
        if not (output / f"submission-intent-{index:05}.json").exists():
            raise ValueError("Only an attempted submission can attach an existing job")
        operation = client.get_batch(name)
        captured = write_new(output / f"attachment-{uuid.uuid4().hex}.json", operation)
        value = {"name": name, "operation": captured, "input": job["input"]}
        if plan["provider"] == "openai":
            value["file_id"] = _upload(output, client, job)["file_id"]
        adapter.validate(operation, job, plan, value)
        return write_new(output / f"submitted-{index:05}.json", value)


def _requests(plan):
    result = {}
    for job in plan["jobs"]:
        items = protocol(plan).requests(verified(job["input"]).read_bytes())
        if len(items) != len(job["keys"]):
            raise ValueError("Prepared input count changed")
        for key, item in zip(job["keys"], items, strict=True):
            result[key] = item["request"]
    return result


class _ReplayExtractor:
    """Feed captured answers into the ordinary recognizer and qualification scorer."""

    def __init__(self, plan, manifest, requests, answers):
        self.plan, self.requests, self.answers = plan, requests, answers
        self.cases = iter(
            case for case in manifest["cases"] if plan["split"] == "all" or case["split"] == plan["split"]
        )

    def extract(self, source, *, media_type, pages):
        case = next(self.cases)
        selected = [item["page"] for item in case["pages"]]
        if (
            digest(source) != case["sha256"]
            or media_type != case["media_type"]
            or pages != (None if case["whole_document"] else selected)
        ):
            raise ValueError("Batch replay case differs from its prepared source selection")
        keys = iter(f"{case['id']}-p{number}" for number in selected)
        owner = self

        class ReplayClient:
            def generate(self, model, body):
                key = next(keys)
                if model != owner.plan["configuration"]["model"] or body != owner.requests[key]:
                    raise ValueError("Batch replay request differs from the exact submitted page")
                answer = owner.answers[key]
                self.last_metadata = answer.get("transport")
                if "response" not in answer:
                    raise ExtractionError("Batch page did not return a successful response", details=answer)
                return copy.deepcopy(answer["response"])

        reader = DefaultReader(**self.plan["reader"])
        yield from DocumentExtractor(
            FullPage(recognizer(self.plan["configuration"], ReplayClient())), reader=reader, tables=True
        ).extract(source, media_type=media_type, pages=pages)


def _cached(output):
    path = output / "completion.json"
    if not path.exists():
        return None
    completion = json.loads(path.read_bytes())
    if completion["plan"] != pin(output / "plan.json"):
        raise ValueError("Cached completion belongs to a different prepared run")
    for value in completion["evidence"]:
        verified(value)
    return json.loads(verified(completion["report"]).read_bytes())


def _check_result_bound(plan, snapshots):
    if sum(item["bytes"] for item in snapshots) > plan["limits"]["max_total_bytes"]:
        raise ValueError("Retained results exceed the prepared total byte bound")


def _finish(output, plan, answers, states, snapshots, *, terminal, success):
    report = {
        "status": "pending",
        "provider": plan["provider"],
        "execution_mode": plan["execution_mode"],
        "states": states,
        "snapshots": snapshots,
        "expected_requests": len(plan["requests"]),
        "returned_responses": sum("response" in item for item in answers.values()),
        "returned_errors": sum("error" in item for item in answers.values()),
        "missing_results": sum("missing" in item for item in answers.values()),
        "new_submissions": 0,
    }
    evidence = list(snapshots)
    if terminal:
        manifest_path = verified(plan["manifest"])
        directory = output / ("qualification-" + uuid.uuid4().hex)
        qualification = qualify(
            manifest_path,
            directory,
            _ReplayExtractor(plan, load_manifest(manifest_path), _requests(plan), answers),
            split=plan["split"],
            backend=plan["provider"] + "-" + plan["execution_mode"],
        )
        report.update(
            status="passed" if success and qualification["passed"] else "failed",
            qualification=pin(directory / "report.json"),
        )
        evidence += [pin(path) for path in sorted(directory.iterdir()) if path.is_file()]
    report_pin = write_new(output / f"collection-{uuid.uuid4().hex}.json", report)
    if terminal:
        write_new(
            output / "completion.json", {"report": report_pin, "evidence": evidence, "plan": pin(output / "plan.json")}
        )
    return report


def collect(output, client):
    """Poll once; retain every result and score terminal answers without inference."""
    output = Path(output).resolve()
    with locked(output):
        plan = load_plan(output)
        if plan["execution_mode"] != "batch":
            raise ValueError("Use run for standard/flex mode")
        if (cached := _cached(output)) is not None:
            return cached
        adapter = protocol(plan)
        expected = {
            item["key"]: {field: item[field] for field in ("key", "request_sha256")} for item in plan["requests"]
        }
        answers, states, snapshots = {}, {}, []
        for job in plan["jobs"]:
            if not (output / f"submitted-{job['index']:05}.json").exists():
                states[str(job["index"])] = "NOT_SUBMITTED"
                continue
            submitted = _submitted(output, job)
            try:
                operation = client.get_batch(submitted["name"])
            except Exception as error:
                write_new(output / f"poll-error-{job['index']:05}-{uuid.uuid4().hex}.json", _error(error))
                raise
            snapshots.append(write_new(output / f"poll-{job['index']:05}-{uuid.uuid4().hex}.json", operation))
            _check_result_bound(plan, snapshots)
            adapter.validate(operation, job, plan, submitted)
            state = adapter.state(operation)
            if state not in adapter.pending | adapter.terminal:
                raise ValueError("Provider returned an unknown batch state")
            states[str(job["index"])] = state
            if state in adapter.pending:
                continue

            def capture(name, data):
                snapshots.append(write_bytes(output / f"result-{uuid.uuid4().hex}.jsonl", data))
                _check_result_bound(plan, snapshots)

            found = adapter.results(operation, job, expected, client, capture)
            for key in job["keys"]:
                answers[key] = found.get(
                    key,
                    {
                        "missing": True,
                        "batch_state": state,
                        "batch_error": operation.get("error", operation.get("errors")),
                    },
                )
        return _finish(
            output,
            plan,
            answers,
            states,
            snapshots,
            terminal=all(state in adapter.terminal for state in states.values()),
            success=all(state == adapter.success for state in states.values()),
        )


def _online_identity(output, member):
    return {
        "key": member["key"],
        "request_sha256": member["request_sha256"],
        "plan_sha256": pin(output / "plan.json")["sha256"],
    }


def _online_response(output, index, member):
    snapshot = json.loads((output / f"response-pin-{index:05}.json").read_bytes())
    expected = _online_identity(output, member)
    if snapshot["path"] != str(output / f"response-{index:05}.json"):
        raise ValueError("Retained response path differs from its prepared request")
    answer = json.loads(verified(snapshot).read_bytes())
    intent = json.loads((output / f"request-intent-{index:05}.json").read_bytes())
    if answer.get("request") != expected or intent != expected:
        raise ValueError("Retained response identity differs from its prepared request")
    if answer.get("error", {}).get("type") == "CredentialRefusedError":
        raise CredentialRefusedError(
            "This run retains a credential refusal; use a new explicit run after resolving access"
        )
    return answer, snapshot


def run(output, client):
    """Execute unattempted standard/Flex pages once, with durable intent and outcome."""
    output = Path(output).resolve()
    with locked(output):
        plan = load_plan(output)
        if plan["execution_mode"] == "batch":
            raise ValueError("Use submit/collect for batch mode")
        if (cached := _cached(output)) is not None:
            return cached
        answers, snapshots = {}, []
        for index, (key, body) in enumerate(_requests(plan).items()):
            receipt = output / f"response-{index:05}.json"
            seal = output / f"response-pin-{index:05}.json"
            intent = output / f"request-intent-{index:05}.json"
            if seal.exists():
                answers[key], snapshot = _online_response(output, index, plan["requests"][index])
                snapshots.append(snapshot)
                _check_result_bound(plan, snapshots)
                continue
            if intent.exists():
                raise ValueError("Online request outcome is unresolved; inspect retained evidence before a new run")
            identity = _online_identity(output, plan["requests"][index])
            write_new(intent, identity)
            try:
                answer = {"request": identity, "response": client.generate(plan["configuration"]["model"], body)}
            except Exception as error:
                answer = {"request": identity, "error": _error(error)}
                if isinstance(error, CredentialRefusedError):
                    snapshot = write_new(receipt, answer)
                    write_new(seal, snapshot)
                    raise
            if getattr(client, "last_metadata", None):
                answer["transport"] = copy.deepcopy(client.last_metadata)
            snapshot = write_new(receipt, answer)
            write_new(seal, snapshot)
            answers[key] = answer
            snapshots.append(snapshot)
            _check_result_bound(plan, snapshots)
        return _finish(
            output,
            plan,
            answers,
            {},
            snapshots,
            terminal=True,
            success=all("response" in answer for answer in answers.values()),
        )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare", help="Freeze selected page requests without API access")
    prep.add_argument("manifest", type=Path)
    prep.add_argument("output", type=Path)
    prep.add_argument("--provider", choices=("gemini", "openai"), default="gemini")
    prep.add_argument("--execution-mode", choices=("standard", "flex", "batch"), default="batch")
    prep.add_argument("--model", required=True)
    prep.add_argument("--prompt", type=Path)
    prep.add_argument("--schema", type=Path)
    prep.add_argument("--generation", type=Path)
    prep.add_argument("--detail", choices=("auto", "low", "high", "original"), default="high")
    prep.add_argument("--split", choices=("all", "development", "heldout"), default="all")
    prep.add_argument("--dpi", type=int, default=300)
    prep.add_argument("--max-batch-bytes", type=int, default=8 * 1024**2)
    prep.add_argument("--max-requests", type=int, default=200)
    prep.add_argument("--max-total-bytes", type=int, default=256 * 1024**2)
    for action in ("submit", "collect", "attach", "attach-file", "run"):
        command = actions.add_parser(action)
        command.add_argument("output", type=Path)
        command.add_argument("--env-file", type=Path)
        command.add_argument("--timeout", type=float, default=900)
        if action.startswith("attach"):
            command.add_argument("--index", type=int, required=True)
            command.add_argument("--name", required=True)
    args = parser.parse_args(argv)
    if args.action == "prepare":
        result = prepare(
            args.manifest,
            args.output,
            model=args.model,
            provider=args.provider,
            execution_mode=args.execution_mode,
            detail=args.detail,
            prompt=args.prompt.read_text() if args.prompt else None,
            schema=json.loads(args.schema.read_bytes()) if args.schema else None,
            generation=json.loads(args.generation.read_bytes()) if args.generation else None,
            split=args.split,
            dpi=args.dpi,
            max_batch_bytes=args.max_batch_bytes,
            max_requests=args.max_requests,
            max_total_bytes=args.max_total_bytes,
        )
    else:
        plan = load_plan(args.output)
        name = "OPENAI_API_KEY" if plan["provider"] == "openai" else "GEMINI_API_KEY"
        key = read_api_key(args.env_file, name) if args.env_file else os.environ.get(name, "")
        factory = OpenAIClient if plan["provider"] == "openai" else GeminiClient
        with factory(api_key=key, timeout=args.timeout, max_response_bytes=32 * 1024**2) as client:
            if args.action.startswith("attach"):
                result = attach(args.output, client, args.index, args.name, file=args.action == "attach-file")
            else:
                result = {"submit": submit, "collect": collect, "run": run}[args.action](args.output, client)
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result.get("status") == "pending" else 1 if result.get("status") == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
