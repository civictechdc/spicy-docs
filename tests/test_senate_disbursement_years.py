"""Original itinerary and vendor sequences repair only reviewed start years."""

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from spicy_docs.reading import senate_disbursements as reader

FIXTURES = Path(__file__).parent / "fixtures/senate_expenditures"
PROVENANCE = json.loads((FIXTURES / "three-year-provenance.json").read_text())


def read(source):
    body = (FIXTURES / source["file"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["sha256"]
    return {
        page["source_page"]: page
        for page in reader.iter_senate_disbursements_pages(
            body,
            report_period_start=date.fromisoformat(source["report_period_start"]),
            report_period_end=date.fromisoformat(source["report_period_end"]),
            source_page_numbers=dict(enumerate(source["original_pages"], 1)),
        )
    }


@pytest.mark.parametrize("source", PROVENANCE["excerpts"], ids=lambda source: source["file"])
def test_original_endpoints_notes_amounts_and_parallel_sequences_are_preserved(source, monkeypatch):
    before = read(source)
    cases = {
        (case["source_page"], case["line"]): case
        for case in PROVENANCE["cases"]
        if source["file"].startswith(case["source_id"].removesuffix("-pdf-full"))
    }
    ids = {case["id"] for case in cases.values()}
    rules = deepcopy([rule for rule in reader._DATE_REPAIRS if rule["id"] in ids])
    for rule in rules:
        rule.update(source_sha256=source["sha256"], source_byte_size=source["bytes"])
    monkeypatch.setattr(reader, "_DATE_REPAIRS", rules)
    after = read(source)
    changed = set()
    for number, page in after.items():
        old_page = before[number]
        assert {k: v for k, v in page.items() if k != "records"} == {
            k: v for k, v in old_page.items() if k != "records"
        }
        for old, row in zip(old_page["records"], page["records"], strict=True):
            key = number, row["line"]
            if key not in cases:
                assert row == old
                continue
            case = cases[key]
            changed.add(key)
            assert all(row[k] == old[k] for k in row if k not in {"service_start", "issues", "repairs"})
            assert row["raw_fields"] == case["raw_fields"]
            assert row["amount"] == case["original_amount"]
            assert row["service_end"] == case["original_service_end"]
            assert row["service_start"] == case["approved_changes"][0]["proposed"]
            assert len(row["repairs"]) == 1 and row["repairs"][0]["id"] == case["id"]
            assert row["repairs"][0]["raw_peer_witnesses"]
            assert "invalid_service_start" not in row["issues"] and "reversed_service_dates" not in row["issues"]
            if case["id"].startswith("perspecta"):
                assert row["service_end"] == "2025-09-30" and row["issues"] == ["service_after_report_period"]
            if case["id"].startswith("hirono"):
                assert row["repairs"][0]["external_evidence"]["printed_page"] == "S32"
    assert changed == set(cases)
