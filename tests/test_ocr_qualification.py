"""The qualification gate detects omissions, reordered text, wrong cells and incomplete reads."""

import hashlib
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from spicy_docs.extraction.model import PageContent, PageResult, TextBlock
from tools.analysis.ocr_qualification import load_manifest, qualify, retained_json, score_page


def page(text="Do not approve. Amount $1,500.00.", *, number=1, cells=(("Account", "Amount"), ("A17", "1,500.00"))):
    return PageResult(
        {"page": number, "page_count": 1, "source_sha256": hashlib.sha256(b"source").hexdigest()},
        PageContent((TextBlock(text),), ()),
        (SimpleNamespace(cells=cells),),
    )


def test_text_presence_does_not_prove_financial_binding_or_reading_order():
    expected = {
        "required": ["1,500.00"],
        "ordered": ["Do not approve.", "Amount"],
        "table_cells": [
            {"table": 0, "row": 1, "column": 0, "value": "A17"},
            {"table": 0, "row": 1, "column": 1, "value": "1,500.00"},
        ],
    }
    assert score_page(page(), expected) == []
    wrong = page("Amount $1,500.00. Do not approve.", cells=(("Account", "Amount"), ("1,500.00", "A17")))
    assert {f["kind"] for f in score_page(wrong, expected)} == {"reading-order", "cell-mismatch"}


@pytest.mark.parametrize("actual", [None, "0", "0.00"])
def test_empty_cell_is_not_unknown_or_zero(actual):
    expected = {"table_cells": [{"table": 0, "row": 0, "column": 0, "value": ""}]}
    assert score_page(page(cells=((actual,),)), expected)[0]["kind"] == "cell-mismatch"


def manifest(tmp_path):
    (tmp_path / "source.pdf").write_bytes(b"source")
    case = {
        "id": "letter",
        "source": "source.pdf",
        "sha256": hashlib.sha256(b"source").hexdigest(),
        "media_type": "application/pdf",
        "split": "development",
        "review": "synthetic declared text",
        "whole_document": True,
        "pages": [{"page": 1, "exact_text": "Do not approve. Amount $1,500.00."}],
    }
    data = {"version": 1, "scope": "synthetic", "cases": [case]}
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    return path, data


def test_partial_generator_never_earns_completion_and_retains_delivered_text(tmp_path):
    path, _ = manifest(tmp_path)

    class Partial:
        def extract(self, *args, **kwargs):
            yield replace(page(), tables=())
            raise RuntimeError("second page failed")

    result = qualify(path, tmp_path / "receipt", Partial())
    assert not result["passed"]
    evidence = json.loads((tmp_path / "receipt/letter.json").read_text())
    assert evidence["error"]["message"] == "second page failed"
    assert evidence["pages"][0]["content"]["blocks"][0]["text"].startswith("Do not approve")


def test_input_drift_refused_before_provider_call(tmp_path):
    path, _ = manifest(tmp_path)
    (tmp_path / "source.pdf").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest differs"):
        qualify(path, tmp_path / "receipt", None)
    assert not (tmp_path / "receipt").exists()


def test_split_leakage_and_empty_expectations_refused(tmp_path):
    path, data = manifest(tmp_path)
    data["cases"].append({**data["cases"][0], "id": "leak", "split": "heldout"})
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="both development and heldout"):
        load_manifest(path)
    data["cases"] = [data["cases"][0]]
    data["cases"][0]["pages"] = [{"page": 1}]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="explicit expectation"):
        load_manifest(path)


def test_exact_transcription_detects_deleted_negation():
    assert score_page(page("Do approve."), {"exact_text": "Do not approve."})[0]["kind"] == "text-mismatch"
    assert retained_json(b"evidence") == {"encoding": "base64", "data": "ZXZpZGVuY2U="}
    with pytest.raises(ValueError, match="unsupported evidence"):
        retained_json(object())


def test_report_pins_the_manifest_read_before_extraction(tmp_path):
    path, _ = manifest(tmp_path)
    original_digest = hashlib.sha256(path.read_bytes()).hexdigest()

    class Mutating:
        def extract(self, *args, **kwargs):
            path.write_text("changed while extraction ran")
            yield replace(page(), tables=())

    report = qualify(path, tmp_path / "receipt", Mutating())
    assert report["passed"]
    assert report["manifest_sha256"] == original_digest


def test_whole_document_plan_cannot_skip_first_page(tmp_path):
    path, data = manifest(tmp_path)
    data["cases"][0]["pages"][0]["page"] = 2
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="contiguous pages"):
        load_manifest(path)


def test_qualification_reads_one_original_at_a_time_after_preflight(tmp_path, monkeypatch):
    from pathlib import Path

    path, data = manifest(tmp_path)
    (tmp_path / "second.pdf").write_bytes(b"second-source")
    data["cases"].append(
        {
            **data["cases"][0],
            "id": "second",
            "source": "second.pdf",
            "sha256": hashlib.sha256(b"second-source").hexdigest(),
        }
    )
    path.write_text(json.dumps(data))
    read_bytes, originals, calls = Path.read_bytes, [], []

    def observe(current):
        if current.suffix == ".pdf":
            originals.append(current.name)
        return read_bytes(current)

    class Sequential:
        def extract(self, source, **kwargs):
            calls.append(source)
            assert len(originals) == len(calls)  # Later originals have not been materialized yet.
            yield replace(
                page(), metadata={**page().metadata, "source_sha256": hashlib.sha256(source).hexdigest()}, tables=()
            )

    monkeypatch.setattr(Path, "read_bytes", observe)
    assert qualify(path, tmp_path / "receipt", Sequential())["passed"]
    assert originals == ["source.pdf", "second.pdf"]


def test_source_change_after_preflight_is_retained_without_calling_the_next_provider(tmp_path):
    path, data = manifest(tmp_path)
    second = tmp_path / "second.pdf"
    second.write_bytes(b"source")
    data["cases"].append({**data["cases"][0], "id": "second", "source": "second.pdf"})
    path.write_text(json.dumps(data))
    calls = []

    class Mutating:
        def extract(self, source, **kwargs):
            calls.append(source)
            second.write_bytes(b"changed after preflight")
            yield replace(page(), tables=())

    assert not qualify(path, tmp_path / "receipt", Mutating())["passed"]
    assert len(calls) == 1
    evidence = json.loads((tmp_path / "receipt/second.json").read_text())
    assert "changed after preflight" in evidence["error"]["message"]
