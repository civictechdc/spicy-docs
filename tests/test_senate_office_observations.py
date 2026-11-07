"""Original-reviewed office scope: reporting dates, funding year and blank rows."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from spicy_docs.reading.ocr_observations import observation_sha256
from spicy_docs.reading.senate_office_observations import (
    read_senate_office_observation,
    validate_senate_office_observation,
)

FIXTURE = Path(__file__).parent / "fixtures/senate_structured_summaries/senate-2008-p20-capture.json"


@pytest.fixture
def case():
    return json.loads(FIXTURE.read_text())


def read(case):
    q = case["qualification"]
    return read_senate_office_observation(
        case["outcome"], binding=q["binding"], qualification=q, configuration=case["configuration"]
    )


def rebind_without_corrections(case):
    q = case["qualification"]
    q["corrections"] = []
    q["raw_outcome_sha256"] = q["normalized_outcome_sha256"] = observation_sha256(case["outcome"])


def test_reviewed_source_preserves_reporting_period_and_distinct_funding_year(case):
    result = read(case)
    assert result["printed_page"] == "B-1"
    assert result["context"]["funding_year"] == "2006"
    assert result["context"]["office"] == "CHAIRMAN MINORITY CONFERENCE COMMITTEE (D)"
    assert result["context"]["account_label"] is None
    for row, expected in zip(result["records"], case["expected"], strict=True):
        assert list(row["values"].values()) == expected["money"]
        assert list(row["raw_fields"].values()) == expected["raw_money"]
        assert (row["period_start"], row["period_end"]) == ("2008-04-01", "2008-09-30")
        assert row["funding_year_literal"] == "2006"
        assert row["appropriation_number"] is None
    assert result["structured_observation"] == case["outcome"]
    assert result["structured_observation"]["page_label"] == "51"
    assert result["normalized_observation"]["uncertainties"] == case["outcome"]["uncertainties"]
    assert len(result["observation_corrections"][0]["edits"]) == 4
    assert result["issues"] == ["text_not_fully_source_qualified"]
    validate_senate_office_observation(result)


def test_all_blank_component_and_empty_ledger_are_observed_states(case):
    result = read(case)
    row = result["records"][4]
    assert row["label"] == "Land and Structures"
    assert list(row["values"].values()) == [None, None, None]
    assert list(row["raw_fields"].values()) == ["", "", ""]
    assert result["empty_ledgers"] == [
        {"table": 1, "status": "observed_empty", "observation": case["outcome"]["tables"][1]}
    ]
    values = [value for row in result["records"] for value in row["values"].values()]
    assert len(values) == 21 and values.count(None) == 13 and values.count("0.00") == 6
    assert result["records"][3]["values"]["net_funds_available"] == "-5000.00"
    assert result["records"][5]["row_kind"] == "organization_total"
    assert result["records"][6]["row_kind"] == "unexpended_balance"


def test_retained_json_page_roundtrip_is_exact(case):
    result = read(case)
    retained = json.loads(json.dumps(result))
    assert retained == result
    validate_senate_office_observation(retained)


def test_observed_wrong_reporting_dates_require_the_source_correction(case):
    rebind_without_corrections(case)
    case["outcome"]["page_label"] = "B-1"
    rebind_without_corrections(case)
    with pytest.raises(ValueError, match="reporting period"):
        read(case)


@pytest.mark.parametrize("change", ["amount", "funding_year", "printed_page", "blank_to_zero"])
def test_typed_page_reconstruction_rejects_changed_facts(case, change):
    result = read(case)
    if change == "amount":
        result["records"][0]["values"]["net_funds_available"] = "5001.00"
    elif change == "funding_year":
        result["context"]["funding_year"] = "2008"
    elif change == "printed_page":
        result["printed_page"] = "51"
    else:
        result["records"][4]["values"]["net_funds_available"] = "0.00"
    with pytest.raises(ValueError, match="differs from its retained observation"):
        validate_senate_office_observation(result)


@pytest.mark.parametrize(
    "change", ["missing_blank_row", "ledger_payment", "missing_table", "funding_as_period", "boolean_table"]
)
def test_source_scope_and_role_refusals(case, change):
    result = read(case)
    case["outcome"] = deepcopy(result["normalized_observation"])
    if change == "missing_blank_row":
        case["outcome"]["tables"][0]["rows"].pop(4)
    elif change == "ledger_payment":
        case["outcome"]["tables"][1]["rows"].append({"context": "", "cells": ["", "", "", "", "", "", "1.00"]})
    elif change == "missing_table":
        case["qualification"]["table_roles"].pop()
    elif change == "funding_as_period":
        case["qualification"]["report_period_start"] = "2006-04-01"
    else:
        case["qualification"]["table_roles"][0]["table"] = False
    rebind_without_corrections(case)
    with pytest.raises(ValueError):
        read(case)


def test_summary_corrections_cannot_edit_money(case):
    rule = case["qualification"]["corrections"][0]
    rule["edits"].append({"path": ["tables", 0, "rows", 0, "cells", 1], "before": "$5,000.00", "after": "$5,001.00"})
    with pytest.raises(ValueError, match="cannot alter monetary cells"):
        read(case)


def test_unreviewed_observation_change_is_refused(case):
    case["outcome"]["tables"][0]["rows"][0]["cells"][1] = "$5,001.00"
    with pytest.raises(ValueError, match="reviewed identity"):
        read(case)
