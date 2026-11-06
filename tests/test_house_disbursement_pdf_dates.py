"""Reviewed date corrections preserve every original House occurrence."""

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from spicy_docs.reading import house_disbursements_pdf as reader

FIXTURES = Path(__file__).parent / "fixtures/house_disbursements"
PROVENANCE = json.loads((FIXTURES / "date-pair-provenance.json").read_text())
EXPECTED = json.loads((FIXTURES / "date-pair-expectations.json").read_text())["cases"]
PATTERNS = json.loads((FIXTURES / "date-pattern-provenance.json").read_text())
PATTERN_EXPECTED = json.loads((FIXTURES / "date-pattern-expectations.json").read_text())["cases"]
CREDITS = json.loads((FIXTURES / "date-credit-provenance.json").read_text())
CREDIT_EXPECTED = json.loads((FIXTURES / "date-credit-expectations.json").read_text())["cases"]
FOLLOWUPS = json.loads((FIXTURES / "date-followup-provenance.json").read_text())
FOLLOWUP_EXPECTED = json.loads((FIXTURES / "date-followup-expectations.json").read_text())["cases"]
ACS = json.loads((FIXTURES / "date-acs-provenance.json").read_text())
ACS_EXPECTED = json.loads((FIXTURES / "date-acs-expectations.json").read_text())["cases"]
POMPEO = json.loads((FIXTURES / "date-pompeo-provenance.json").read_text())
POMPEO_EXPECTED = json.loads((FIXTURES / "date-pompeo-expectations.json").read_text())["cases"]
REVIEWED_SOURCES = (
    [(source, EXPECTED, [PROVENANCE["control"]]) for source in PROVENANCE["excerpts"]]
    + [(source, PATTERN_EXPECTED, PATTERNS["controls"]) for source in PATTERNS["excerpts"]]
    + [(source, CREDIT_EXPECTED, CREDITS["controls"]) for source in CREDITS["excerpts"]]
    + [(source, FOLLOWUP_EXPECTED, FOLLOWUPS["controls"]) for source in FOLLOWUPS["excerpts"]]
    + [(source, ACS_EXPECTED, ACS["controls"]) for source in ACS["excerpts"]]
    + [(source, POMPEO_EXPECTED, POMPEO["controls"]) for source in POMPEO["excerpts"]]
)


def read(source):
    body = (FIXTURES / source["file"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["sha256"]
    return {
        page["source_page"]: page
        for page in reader.iter_house_disbursements_pages(
            body,
            report_period_start=date.fromisoformat(source["report_period_start"]),
            report_period_end=date.fromisoformat(source["report_period_end"]),
            source_page_numbers=dict(enumerate(source["original_pages"], 1)),
        )
    }


def excerpt_rules(source, expected=EXPECTED):
    ids = {case["id"] for case in expected if case["file"] == source["file"]}
    rules = deepcopy([rule for rule in reader._DATE_REPAIRS if rule["id"] in ids])
    assert {rule["id"] for rule in rules} == ids
    for rule in rules:
        assert rule["source_sha256"] == source["original_sha256"]
        rule.update(source_sha256=source["sha256"], source_byte_size=source["bytes"])
    return rules


@pytest.mark.parametrize(
    "source,expected_cases,controls", REVIEWED_SOURCES, ids=[item[0]["file"] for item in REVIEWED_SOURCES]
)
def test_source_corrections_change_only_the_independently_reviewed_endpoints(
    source, expected_cases, controls, monkeypatch
):
    before = read(source)
    assert not any(row["repairs"] for page in before.values() for row in page["records"])
    # Only this mechanics test qualifies the derived cut. Production rules
    # name complete original bytes and never recognize an excerpt as original.
    monkeypatch.setattr(reader, "_DATE_REPAIRS", excerpt_rules(source, expected_cases))
    after = read(source)
    expected = {(case["source_page"], case["line"]): case for case in expected_cases if case["file"] == source["file"]}
    changed = set()
    for number, page in after.items():
        old_page = before[number]
        assert {k: v for k, v in page.items() if k != "records"} == {
            k: v for k, v in old_page.items() if k != "records"
        }
        for old, row in zip(old_page["records"], page["records"], strict=True):
            key = number, row["line"]
            if key not in expected:
                assert row == old
                continue
            case = expected[key]
            changed.add(key)
            assert row["amount"] == case["raw_facts"]["amount"]
            permitted = {change["field"] for change in case["approved_changes"]} | {"repairs", "issues"}
            assert all(row[field] == old[field] for field in row if field not in permitted)
            for change in case["approved_changes"]:
                assert row["raw_fields"][change["field"]] == change["original_literal"]
                assert row[change["field"]] == change["proposed"]
            assert "reversed_service_dates" not in row["issues"]
            assert len(row["repairs"]) == 1 and row["repairs"][0]["id"] == case["id"]
            assert row["repairs"][0]["corroborating_records"]
            if "inference_limit" in case:
                assert row["repairs"][0]["inference_limit"] == case["inference_limit"]
            if "confidence" in case:
                assert row["repairs"][0]["confidence"] == case["confidence"]
                assert row["repairs"][0]["review_sha256"] == case["review_sha256"]
                assert all(w["source_sha256"].startswith("sha256:") for w in row["repairs"][0]["corroborating_records"])
            if case["id"] == "house-2012-10-01-pdf-full-p557-l3-franklin-followup":
                audit = row["repairs"][0]
                assert audit["confidence"] == "medium" and len(audit["external_evidence"]) == 2
                assert audit["external_evidence"][0]["original"]["sha256"] == (
                    "sha256:2d091faf3e9ebd9595df493e4e3e23744c86d883d12c938c140764dce1d751bd"
                )
            if case["id"] == "house-2015-10-01-pdf-full-p575-l8-source-pattern":
                audit = row["repairs"][0]
                assert audit["confidence"] == "medium"
                assert len(audit["external_evidence"]) == 2
                assert audit["external_evidence"][0]["source_sha256"] == (
                    "sha256:069fb190a046aace3fa3142515588c0ab73be58e55cec3056a9c7c3f9440a270"
                )
            assert ("service_after_report_period" in row["issues"]) == (
                row["service_end_date"] > source["report_period_end"]
            )
    assert changed == set(expected)
    for control in controls:
        if source["file"] != control["file"]:
            continue
        row = next(row for row in after[control["source_page"]]["records"] if row["line"] == control["line"])
        assert row["raw_fields"] == control["raw_fields"]
        assert row["issues"] == control["expected_issues"]
        assert "reversed_service_dates" in row["issues"] and row["repairs"] == []


@pytest.mark.parametrize("mutation", ["byte_size", "raw_amount", "line", "account", "prior_date", "amount_field"])
def test_changed_source_identity_or_account_cannot_receive_a_date_repair(monkeypatch, mutation):
    source = PROVENANCE["excerpts"][0]
    rules = excerpt_rules(source)
    rule = rules[0]
    if mutation == "byte_size":
        rule["source_byte_size"] += 1
    elif mutation == "raw_amount":
        rule["raw_fields"]["qtd_amount"] = "1.01"
    elif mutation == "line":
        rule["line"] += 1
    elif mutation == "account":
        rule["row_context"]["fiscal_or_legislative_year"] = "FISCAL YEAR 2099"
    elif mutation == "prior_date":
        rule["changes"][0]["normalized_before"] = "2000-01-01"
    else:
        rule["changes"][0]["field"] = "amount"
    monkeypatch.setattr(reader, "_DATE_REPAIRS", rules)
    with pytest.raises(ValueError, match="Disbursement date repair"):
        read(source)
