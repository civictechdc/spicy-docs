"""Formula source values and refusals against independent original-page expectations."""

import gzip
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from spicy_docs.reading import house_allowance_formulas as reader
from tests.house_formula_expectations import check_source_expectations
from tests.summary_table_fixtures import CASES as APPENDIX_CASES
from tests.summary_table_fixtures import replay

FIXTURES = Path(__file__).parent / "fixtures/house_allowance_formulas"
PROVENANCE = json.loads((FIXTURES / "provenance.json").read_text())
for fixture in PROVENANCE["fixtures"]:
    assert "sha256:" + hashlib.sha256((FIXTURES / fixture["file"]).read_bytes()).hexdigest() == fixture["sha256"]
CASES = json.loads(gzip.decompress((FIXTURES / "native-observations.json.gz").read_bytes()))
EXPECTED = json.loads(gzip.decompress((FIXTURES / "source-expectations.json.gz").read_bytes()))
ADJACENT = json.loads(gzip.decompress((FIXTURES / "adjacent-context-observations.json.gz").read_bytes()))


def parsed(monkeypatch, index):
    return replay(monkeypatch, reader.iter_house_allowance_formula_pages, [CASES[index]])[0]


@pytest.mark.parametrize("index", range(len(CASES)))
def test_formula_values_and_source_roles(monkeypatch, index):
    page = parsed(monkeypatch, index)
    case = CASES[index]
    (occurrence,) = [
        item
        for item in EXPECTED["occurrences"]
        if (item["source_id"], item["source_page"]) == (case["source_id"], case["source_page"])
    ]
    check_source_expectations(page, EXPECTED["variants"][occurrence["variant"]], occurrence)
    reader.validate_formula_page(page)


@pytest.mark.parametrize("mutation", ["value", "unit", "origin", "duplicate", "partition", "literal", "audit"])
def test_native_witness_validation_rejects_changed_output(monkeypatch, mutation):
    page = deepcopy(parsed(monkeypatch, 14))
    row = next(row for row in page["records"] if row["parameter"] == "clerk_hire_base")
    if mutation == "value":
        row["values"]["value"] = "944672.00"
    elif mutation == "unit":
        row["value_specs"]["value"]["unit"] = "days"
    elif mutation == "origin":
        row["origin"]["start"] += 1
    elif mutation == "duplicate":
        page["records"].append(deepcopy(row))
    elif mutation == "partition":
        page["formula_block_indices"].append(page["formula_block_indices"][0])
    else:
        row = next(row for row in page["records"] if row["parameter"] == "mail_calculation")
        if mutation == "literal":
            row["operation_literal"] = "product"
        else:
            row["repairs"] = []
    with pytest.raises(ValueError):
        reader.validate_formula_page(page)


def test_source_correction_refuses_changed_complete_original_size(monkeypatch):
    case = deepcopy(CASES[14])
    case["metadata"]["source_size_bytes"] += 1
    with pytest.raises(ValueError, match="reviewed complete original"):
        replay(monkeypatch, reader.iter_house_allowance_formula_pages, [case])


def test_unlisted_original_does_not_receive_mail_repair(monkeypatch):
    case = deepcopy(CASES[14])
    case["metadata"]["source_sha256"] = "0" * 64
    page = replay(monkeypatch, reader.iter_house_allowance_formula_pages, [case])[0]
    row = next(row for row in page["records"] if row["parameter"] == "mail_calculation")
    assert row["operation"] == "sum"
    assert row["issues"] == ["printed_mail_sum_requires_source_review"]
    assert "repairs" not in row


def test_non_formula_page_is_explicitly_unrecognized(monkeypatch):
    case = next(
        case
        for case in APPENDIX_CASES
        if case["source_id"] == "house-2009-07-01-pdf-full" and case["source_page"] == 3338
    )
    page = replay(monkeypatch, reader.iter_house_allowance_formula_pages, [case])[0]
    assert page["status"] == "no_recognized_allowance_formula"
    assert not page["records"]
    assert page["unread"] == [{"reason": "formula_heading_not_read", "scope": "complete_native_page"}]


@pytest.mark.parametrize("context", ADJACENT, ids=lambda case: case["source_id"])
def test_formula_year_requires_selected_adjacent_title_and_dated_adjustment(monkeypatch, context):
    formula = next(case for case in CASES if case["source_id"] == context["source_id"])
    isolated = replay(monkeypatch, reader.iter_house_allowance_formula_pages, [formula])[0]
    assert all(row["target_year"] is None for row in isolated["records"])
    result, witness_page = replay(monkeypatch, reader.iter_house_allowance_formula_pages, [formula, context])
    assert witness_page["status"] == "allowance_formula_context_read"
    witness = result["target_year_origin"]
    assert witness["target_year"] == 2013
    assert witness["source_page"] == formula["source_page"] + 1 == context["source_page"]
    assert witness["title_literal"].strip() == "2013 Members’ Representational Allowance"
    assert result["issues"] == []
    assert all(row["target_year"] == 2013 and row["target_year_origin"] == witness for row in result["records"])
    normalized = deepcopy(result)
    normalized.pop("target_year_origin")
    normalized["issues"] = isolated["issues"]
    for row in normalized["records"]:
        row["target_year"] = None
        row.pop("target_year_origin")
        row.pop("target_year_basis")
    assert normalized == isolated


def test_context_gap_does_not_supply_formula_year(monkeypatch):
    formula = next(case for case in CASES if case["source_id"] == ADJACENT[0]["source_id"])
    context = deepcopy(ADJACENT[0])
    context["source_page"] += 1
    context["metadata"]["page"] += 1
    result, _ = replay(monkeypatch, reader.iter_house_allowance_formula_pages, [formula, context])
    assert all(row["target_year"] is None for row in result["records"])


def test_reviewed_historical_rate_keeps_explicit_unresolved_meaning(monkeypatch):
    page = parsed(monkeypatch, 0)
    row = [row for row in page["records"] if row["parameter"] == "mileage_rate"][-1]
    assert row["values"]["rate"] == "1.32"
    assert row["issues"] == ["historical_terminal_mileage_rate_meaning_unresolved"]
    assert row["source_dispositions"][0]["value_unchanged"] == "1.32"
    row["source_dispositions"] = []
    with pytest.raises(ValueError, match="source disposition"):
        reader.validate_formula_page(page)
