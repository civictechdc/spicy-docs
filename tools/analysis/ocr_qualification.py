"""Qualify an explicit extraction choice against pinned, reviewed page expectations.

Run ``python -m tools.analysis.ocr_qualification --help``. A passing report covers
only its declared checks, never every character or an entire source population.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import platform
import resource
import sys
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path

from spicy_docs.extraction import DocumentExtractor, FullPage, NativeText


def retained_json(value):
    """Retain byte values explicitly; refuse unsupported objects instead of stringifying them."""
    if is_dataclass(value):
        return retained_json(asdict(value))
    if isinstance(value, bytes):
        return {"encoding": "base64", "data": base64.b64encode(value).decode("ascii")}
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("evidence object keys must be strings")
        return {key: retained_json(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [retained_json(item) for item in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise ValueError(f"unsupported evidence value: {type(value).__name__}")


def _text(value):
    return " ".join(value.split())


def score_page(page, expected):
    """Compare independent expectations with an observation; never infer financial associations."""
    failures = []
    text = _text(page.text)
    for phrase in expected.get("required", []):
        if _text(phrase) not in text:
            failures.append({"kind": "missing-text", "expected": phrase})
    for phrase in expected.get("forbidden", []):
        if _text(phrase) in text:
            failures.append({"kind": "unexpected-text", "expected_absent": phrase})
    if "exact_text" in expected and text != _text(expected["exact_text"]):
        failures.append({"kind": "text-mismatch", "expected": expected["exact_text"], "actual": page.text})
    offset = 0
    for phrase in expected.get("ordered", []):
        found = text.find(_text(phrase), offset)
        if found < 0:
            failures.append({"kind": "reading-order", "expected_next": phrase})
        else:
            offset = found + len(_text(phrase))
    for cell in expected.get("table_cells", []):
        try:
            actual = page.tables[cell["table"]].cells[cell["row"]][cell["column"]]
        except IndexError:
            failures.append({"kind": "missing-cell", "expected": cell})
            continue
        # Preserve exact strings, missing cells (None), blanks (""), and numeric spelling.
        if actual != cell["value"]:
            failures.append({"kind": "cell-mismatch", "expected": cell, "actual": actual})
    return failures


def _check_keys(value, allowed, required):
    if not isinstance(value, dict) or set(value) - allowed or not required <= set(value):
        raise ValueError(f"expected keys {sorted(required)}; allowed {sorted(allowed)}")


def load_manifest(path, *, content=None):
    """Validate the experiment plan before constructing or invoking a recognition engine."""
    manifest = json.loads(path.read_bytes() if content is None else content)
    _check_keys(manifest, {"version", "scope", "cases"}, {"version", "scope", "cases"})
    if manifest["version"] != 1 or not isinstance(manifest["scope"], str) or not manifest["scope"]:
        raise ValueError("expected manifest version 1 and a nonempty scope")
    if not isinstance(manifest["cases"], list) or not manifest["cases"]:
        raise ValueError("manifest must name cases")
    ids, splits = set(), {}
    for case in manifest["cases"]:
        _check_keys(
            case,
            {"id", "source", "sha256", "media_type", "split", "review", "whole_document", "pages"},
            {"id", "source", "sha256", "media_type", "split", "review", "whole_document", "pages"},
        )
        for name in ("id", "source", "media_type", "review"):
            if not isinstance(case[name], str) or not case[name]:
                raise ValueError(f"case {name} must be nonempty text")
        if not case["id"].isascii() or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in case["id"]):
            raise ValueError("case id must be a lowercase filename-safe identifier")
        if case["id"] in ids:
            raise ValueError("duplicate case id")
        ids.add(case["id"])
        digest = case["sha256"]
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid source SHA-256")
        if case["split"] not in {"development", "heldout"}:
            raise ValueError("split must be development or heldout")
        if digest in splits and splits[digest] != case["split"]:
            raise ValueError("the same source cannot appear in both development and heldout splits")
        splits[digest] = case["split"]
        if type(case["whole_document"]) is not bool or not isinstance(case["pages"], list) or not case["pages"]:
            raise ValueError("declare whole_document and nonempty page expectations")
        numbers = []
        for page in case["pages"]:
            _check_keys(page, {"page", "required", "forbidden", "ordered", "exact_text", "table_cells"}, {"page"})
            if type(page["page"]) is not int or page["page"] < 1:
                raise ValueError("page numbers must be positive integers")
            numbers.append(page["page"])
            checks = int("exact_text" in page)
            if "exact_text" in page and not isinstance(page["exact_text"], str):
                raise ValueError("exact_text must be a string")
            for name in ("required", "forbidden", "ordered"):
                values = page.get(name, [])
                if not isinstance(values, list) or any(not isinstance(v, str) or not _text(v) for v in values):
                    raise ValueError(f"{name} must contain nonempty strings")
                checks += len(values)
            cells = page.get("table_cells", [])
            if not isinstance(cells, list):
                raise TypeError("table_cells must be a list")
            for cell in cells:
                _check_keys(cell, {"table", "row", "column", "value"}, {"table", "row", "column", "value"})
                if any(type(cell[k]) is not int or cell[k] < 0 for k in ("table", "row", "column")):
                    raise ValueError("table coordinates must be nonnegative integers")
                if cell["value"] is not None and not isinstance(cell["value"], str):
                    raise ValueError("cell value must be exact text or null")
            if not checks and not cells:
                raise ValueError("every selected page needs an explicit expectation")
        if numbers != sorted(set(numbers)):
            raise ValueError("page expectations must be unique and increasing")
        if case["whole_document"] and numbers != list(range(1, len(numbers) + 1)):
            raise ValueError("whole-document expectations must cover contiguous pages starting at 1")
    return manifest


def qualify(manifest_path, output, extractor, *, split="all", backend="injected"):
    """Retain every delivered page and reject incomplete delivery even after earlier successful pages."""
    manifest_bytes = manifest_path.read_bytes()
    manifest = load_manifest(manifest_path, content=manifest_bytes)
    cases = [c for c in manifest["cases"] if split == "all" or c["split"] == split]
    if not cases:
        raise ValueError("selected split has no cases")
    # Verify every source before the first provider call.
    for case in cases:
        with (manifest_path.parent / case["source"]).open("rb") as source_file:
            if hashlib.file_digest(source_file, "sha256").hexdigest() != case["sha256"]:
                raise ValueError(f"source digest differs for {case['id']}")
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for case in cases:
        rows, failures, error = [], [], None
        expected_pages = [p["page"] for p in case["pages"]]
        started = time.monotonic()
        stream = None
        try:
            # Keep one original in memory and check it again against changes since preflight.
            source = (manifest_path.parent / case["source"]).read_bytes()
            if hashlib.sha256(source).hexdigest() != case["sha256"]:
                raise ValueError(f"source changed after preflight for {case['id']}")
            stream = extractor.extract(
                source,
                media_type=case["media_type"],
                pages=None if case["whole_document"] else expected_pages,
            )
            for page in stream:
                rows.append(page)  # noqa: PERF402 -- keep earlier pages when a later yield fails.
        except Exception as exc:  # noqa: BLE001 -- experiment failures are retained outcomes, not successes.
            # Backend adapters own credential scrubbing; the remote CLI uses the shared bounded transport.
            error = {
                "type": type(exc).__name__,
                "message": str(exc),
                "details": retained_json(getattr(exc, "details", None)),
            }
        finally:
            if hasattr(stream, "close"):
                stream.close()
        seconds = time.monotonic() - started
        delivered = [p.metadata.get("page") for p in rows]
        if error is not None:
            failures.append({"kind": "extraction-failed"})
        if delivered != expected_pages:
            failures.append({"kind": "page-coverage", "expected": expected_pages, "actual": delivered})
        for page, expected in zip(rows, case["pages"]):
            if page.metadata.get("page") != expected["page"]:
                continue
            if page.metadata.get("source_sha256") != case["sha256"]:
                failures.append({"kind": "source-identity", "page": expected["page"]})
            if case["whole_document"] and page.metadata.get("page_count") != len(expected_pages):
                failures.append({"kind": "document-coverage", "page": expected["page"]})
            failures.extend({"page": expected["page"], **f} for f in score_page(page, expected))
        evidence = {"case": case, "pages": retained_json(rows), "error": error}
        encoded = json.dumps(evidence, ensure_ascii=False, allow_nan=False, indent=2).encode()
        name = f"{case['id']}.json"
        (output / name).write_bytes(encoded)
        results.append(
            {
                "id": case["id"],
                "split": case["split"],
                "passed": not failures,
                "failures": failures,
                "seconds": seconds,
                "evidence": name,
                "evidence_sha256": hashlib.sha256(encoded).hexdigest(),
            }
        )
    report = {
        "version": 1,
        "scope": manifest["scope"],
        "backend": backend,
        "split": split,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "passed": all(r["passed"] for r in results),
        "cases": results,
        "resources": {
            "platform": platform.platform(),
            "process_peak_rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "rss_unit": "bytes" if platform.system() == "Darwin" else "KiB",
            "scope": "process lifetime including setup; not isolated provider memory",
        },
        "limit": "Only declared expectations are checked; a pass is not corpus-wide OCR accuracy.",
    }
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
    return report


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in {"remote", "batch"}:
        from tools.analysis.ocr_remote import main as remote_main

        return remote_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path, help="New receipt directory; existing outputs are never overwritten")
    parser.add_argument("--backend", choices=("native", "apple", "rapidocr", "docling"), required=True)
    parser.add_argument("--split", choices=("all", "development", "heldout"), default="all")
    args = parser.parse_args(argv)
    load_manifest(args.manifest)
    if args.backend == "native":
        strategy = NativeText()
    else:
        from spicy_docs.extraction.ocr import AppleVision, Docling, RapidOCR

        provider = {"apple": AppleVision, "rapidocr": RapidOCR, "docling": Docling}[args.backend]()
        strategy = FullPage(provider)
    report = qualify(
        args.manifest, args.output, DocumentExtractor(strategy, tables=True), split=args.split, backend=args.backend
    )
    print(json.dumps({"passed": report["passed"], "report": str(args.output / "report.json")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
