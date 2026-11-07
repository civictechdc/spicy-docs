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


@pytest.mark.parametrize(
    ("literal", "year", "end"),
    [
        ("X (NO-YEAR)", "X", None),
        ("X (REVOLVING)", "X", None),
        ("0509", "0509", None),
        ("2021 - 2023", "2021", "2023"),
    ],
)
def test_reviewed_funding_literal_keeps_annotation_and_span_spacing(case, literal, year, end):
    case["outcome"] = deepcopy(read(case)["normalized_observation"])
    field, index = case["qualification"]["context_fields"]["funding_label"]
    case["outcome"][field][index] = "Funding Year " + literal
    rebind_without_corrections(case)
    result = read(case)
    assert (result["context"]["funding_year"], result["context"]["funding_year_end"]) == (year, end)
    assert {row["funding_year_literal"] for row in result["records"]} == {literal}
    assert result["normalized_observation"][field][index] == "Funding Year " + literal
    validate_senate_office_observation(result)


@pytest.fixture(params=[26, 271])
def referenced_context_case(request):
    return json.loads(FIXTURE.with_name(f"senate-2008-p{request.param}-capture.json").read_text())


def test_original_reviewed_context_references_preserve_every_source_slot(referenced_context_case):
    case = referenced_context_case
    result = read(case)
    number = result["page"]
    year = "2006" if number == 26 else "X"
    assert result["context"]["funding_year"] == year
    assert result["context"]["funding_year_end"] is None
    assert result["printed_page"] == ("B-7" if number == 26 else "B-252")
    for row, expected in zip(result["records"], case["expected"], strict=True):
        assert row["label"] == expected["label"]
        assert list(row["raw_fields"].values()) == expected["raw_money"]
        assert list(row["values"].values()) == expected["money"]
        assert row["funding_year_literal"] == year
        assert (row["period_start"], row["period_end"]) == ("2008-04-01", "2008-09-30")
    contexts = [row["context"] for row in case["outcome"]["tables"][0]["rows"]]
    assert [row["source_origin"]["context_literal"] for row in result["records"]] == contexts
    assert result["structured_observation"] == case["outcome"]
    assert result["normalized_observation"]["uncertainties"] == case["outcome"]["uncertainties"]
    assert result["empty_ledgers"][0]["status"] == "observed_empty"
    validate_senate_office_observation(json.loads(json.dumps(result)))


def test_context_alias_requires_its_reviewed_field_declaration(referenced_context_case):
    case = referenced_context_case
    case["qualification"].pop("row_context_fields")
    with pytest.raises(ValueError, match="conflicts with its office"):
        read(case)


@pytest.mark.parametrize(
    "declarations",
    [
        None,
        {"fields": ["office"], "separator": ""},
        [{"literal": "unreviewed", "fields": ["office"], "separator": ""}],
        [{"fields": [], "separator": ""}],
        [{"fields": "office", "separator": ""}],
        [{"fields": [False], "separator": ""}],
        [{"fields": ["section_heading"], "separator": ""}],
        [{"fields": ["office", "office"], "separator": "; "}],
        [{"fields": ["office", "funding_label"], "separator": " "}],
    ],
)
def test_unreviewed_or_malformed_context_references_refuse(case, declarations):
    case["qualification"]["row_context_fields"] = declarations
    with pytest.raises(ValueError, match="row context"):
        read(case)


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


@pytest.fixture
def titled_case():
    return json.loads(FIXTURE.with_name("senate-2008-p24-capture.json").read_text())


def test_original_reviewed_title_reuses_its_printed_heading(titled_case):
    result = read(titled_case)
    title = "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES"
    assert result["structured_observation"]["tables"][0]["title"] == title
    assert result["normalized_observation"]["tables"][0]["title"] == title
    assert result["structured_provenance"]["qualification"]["table_roles"][0]["title_field"] == ["headings", 0]
    assert result["printed_page"] == "B-5"
    assert result["context"]["funding_year"] == "2007"
    assert result["context"]["office"] == "CHAIRMAN MAJORITY POLICY COMMITTEE (D)"
    for actual, expected in zip(result["records"], titled_case["expected"], strict=True):
        assert actual["label"] == expected["label"]
        assert list(actual["raw_fields"].values()) == expected["raw_money"]
        assert list(actual["values"].values()) == expected["money"]
        assert (actual["period_start"], actual["period_end"]) == ("2008-04-01", "2008-09-30")
    retained = json.loads(json.dumps(result))
    assert retained == result
    validate_senate_office_observation(retained)


@pytest.mark.parametrize(
    "change", ["unreviewed", "office_reference", "boolean_reference", "different_title", "blank_title"]
)
def test_title_requires_the_reviewed_source_heading(titled_case, change):
    titled_case["outcome"] = deepcopy(read(titled_case)["normalized_observation"])
    role = titled_case["qualification"]["table_roles"][0]
    if change == "unreviewed":
        role.pop("title_field")
    elif change == "office_reference":
        role["title_field"] = ["headings", 1]
        titled_case["outcome"]["tables"][0]["title"] = titled_case["outcome"]["headings"][1]
    elif change == "boolean_reference":
        role["title_field"] = ["headings", False]
    elif change == "different_title":
        titled_case["outcome"]["tables"][0]["title"] = "ANOTHER STATEMENT"
    else:
        titled_case["outcome"]["tables"][0]["title"] = ""
    rebind_without_corrections(titled_case)
    with pytest.raises(ValueError, match="table title"):
        read(titled_case)


@pytest.fixture
def mixed_case():
    return json.loads(FIXTURE.with_name("senate-2008-p527-capture.json").read_text())


def test_actual_reviewed_summary_keeps_nonempty_unreviewed_ledger(mixed_case):
    before = deepcopy(mixed_case)
    page = read(mixed_case)
    assert mixed_case == before
    assert page["page"] == 527 and page["printed_page"] == "B-508"
    assert page["context"]["office"] == "SENATOR JEFF BINGAMAN"
    assert page["context"]["funding_year"] == "2008"
    assert len(page["records"]) == 13 and len(page["grids"]) == 1
    for actual, expected in zip(page["records"], mixed_case["expected"], strict=True):
        assert actual["table"] == 0
        assert actual["label"] == expected["label"]
        assert list(actual["values"].values()) == expected["money"]
        assert list(actual["raw_fields"].values()) == expected["raw_money"]
        assert (actual["period_start"], actual["period_end"]) == ("2008-04-01", "2008-09-30")
    values = [value for row in page["records"] for value in row["values"].values()]
    assert len(values) == 39 and values.count(None) == 17 and values.count("0.00") == 3
    assert page["structured_observation"] == page["normalized_observation"] == mixed_case["outcome"]
    assert page["observation_corrections"] == [] and page["empty_ledgers"] == []
    (pending,) = page["unreviewed_ledgers"]
    assert pending == {
        "table": 1,
        "status": "nonempty_unreviewed",
        "reason": mixed_case["qualification"]["table_roles"][1]["reason"],
        "observed_rows": 25,
        "source_qualified_rows": 0,
        "complete_source_row_count": None,
        "observation_field": ["structured_observation", "tables", 1],
    }
    table = page
    for field in pending["observation_field"]:
        table = table[field]
    assert table == mixed_case["outcome"]["tables"][1]
    assert table["rows"][-1]["cells"][2] is None
    assert len(page["structured_observation"]["uncertainties"]) == 3
    assert page["issues"] == ["text_not_fully_source_qualified", "unreviewed_ledger_present"]
    assert page["structured_provenance"]["geometry"] is None
    validate_senate_office_observation(json.loads(json.dumps(page)))


@pytest.mark.parametrize("reason", [None, "", "  ", 1, [], {}])
def test_unreviewed_ledger_requires_a_nonblank_reason(mixed_case, reason):
    mixed_case["qualification"]["table_roles"][1]["reason"] = reason
    with pytest.raises(ValueError, match="explicit reason"):
        read(mixed_case)


@pytest.mark.parametrize(
    "change",
    [
        "missing_reason",
        "claimed_qualified_rows",
        "false_empty",
        "summary_role",
        "missing_role",
        "missing_table",
        "empty_rows",
        "null_rows",
        "null_columns",
        "wrong_columns",
        "null_title",
        "short_row",
        "extra_cell",
        "extra_row_field",
        "numeric_cell",
        "null_context",
    ],
)
def test_nonempty_ledger_role_and_observed_shape_refuse_inconsistent_claims(mixed_case, change):
    role = mixed_case["qualification"]["table_roles"][1]
    table = mixed_case["outcome"]["tables"][1]
    if change == "missing_reason":
        role.pop("reason")
    elif change == "claimed_qualified_rows":
        role["source_qualified_rows"] = 25
    elif change == "false_empty":
        role["role"] = "observed_empty_ledger"
    elif change == "summary_role":
        role["role"] = "office_summary"
    elif change == "missing_role":
        mixed_case["qualification"]["table_roles"].pop()
    elif change == "missing_table":
        mixed_case["outcome"]["tables"].pop()
    elif change in {"empty_rows", "null_rows"}:
        table["rows"] = [] if change == "empty_rows" else None
    elif change == "null_columns":
        table["columns"] = None
    elif change == "wrong_columns":
        table["columns"][-1] = "UNREVIEWED MEANING"
    elif change == "null_title":
        table["title"] = None
    elif change == "short_row":
        table["rows"][0]["cells"].pop()
    elif change == "extra_cell":
        table["rows"][0]["cells"].append("")
    elif change == "extra_row_field":
        table["rows"][0]["qualified"] = True
    elif change == "numeric_cell":
        table["rows"][0]["cells"][-1] = 0
    else:
        table["rows"][0]["context"] = None
    rebind_without_corrections(mixed_case)
    with pytest.raises(ValueError):
        read(mixed_case)


@pytest.mark.parametrize("column", [0, 6])
def test_summary_review_cannot_correct_unreviewed_ledger_fields(mixed_case, column):
    outcome, qualification = mixed_case["outcome"], mixed_case["qualification"]
    before = outcome["tables"][1]["rows"][0]["cells"][column]
    normalized = deepcopy(outcome)
    normalized["tables"][1]["rows"][0]["cells"][column] = "0.00"
    qualification["corrections"] = [
        {
            **qualification["binding"],
            "id": "unqualified-ledger-edit",
            "method": "manual_review",
            "reason": "A summary review does not qualify this ledger edit.",
            "review_evidence": qualification["review_evidence"],
            "edits": [{"path": ["tables", 1, "rows", 0, "cells", column], "before": before, "after": "0.00"}],
        }
    ]
    qualification["normalized_outcome_sha256"] = observation_sha256(normalized)
    with pytest.raises(ValueError, match="cannot be corrected|cannot alter monetary"):
        read(mixed_case)


@pytest.mark.parametrize(
    "change", ["ledger_money", "drop_ledger_row", "drop_uncertainty", "qualified_count", "reference", "scope", "issue"]
)
def test_typed_reconstruction_preserves_pending_ledger_evidence(mixed_case, change):
    page = read(mixed_case)
    if change == "ledger_money":
        page["structured_observation"]["tables"][1]["rows"][0]["cells"][-1] = "0.00"
    elif change == "drop_ledger_row":
        page["normalized_observation"]["tables"][1]["rows"].pop()
    elif change == "drop_uncertainty":
        page["structured_observation"]["uncertainties"].pop()
    elif change == "qualified_count":
        page["unreviewed_ledgers"][0]["source_qualified_rows"] = 1
    elif change == "reference":
        page["unreviewed_ledgers"][0]["observation_field"][-1] = 0
    elif change == "scope":
        page.pop("unreviewed_ledgers")
    else:
        page["issues"].remove("unreviewed_ledger_present")
    with pytest.raises(ValueError):
        validate_senate_office_observation(page)
