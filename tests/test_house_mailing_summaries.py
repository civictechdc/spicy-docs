"""Mailing quantities and costs against independently read historical originals."""

import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.reading.house_mailing_summaries import _number, iter_house_mailing_summary_pages
from tests.summary_table_fixtures import CASES, replay

FIXTURES = Path(__file__).parent / "fixtures/house_mailing_summaries"
PROVENANCE = json.loads((FIXTURES / "provenance.json").read_text())
EXPECTED = json.loads((FIXTURES / "expectations.json").read_text())
FIELDS = ("total_distributed", "average_distributed_per_household", "total_cost", "average_cost_per_household")


@pytest.fixture(scope="module")
def readings():
    result = {}
    for source in PROVENANCE:
        body = (FIXTURES / source["file"]).read_bytes()
        assert "sha256:" + hashlib.sha256(body).hexdigest() == source["sha256"]
        for page in iter_house_mailing_summary_pages(
            body, source_page_numbers=dict(enumerate(source["original_pages"], 1))
        ):
            result[source["source_id"], page["source_page"]] = page
    return result


@pytest.mark.parametrize("case", EXPECTED["complete_page_cases"])
def test_all_manually_reviewed_rows_preserve_units_dates_amendments_and_zeros(case, readings):
    page = readings[case["source_id"], case["physical_page"]]
    assert page["status"] == "mailing_summary_read"
    assert len(page["records"]) == len(case["rows"])
    for row, expected in zip(page["records"], case["rows"], strict=True):
        assert row["values"] == {field: expected[field] for field in ("representative_literal", *FIELDS)}
        assert [row["raw_fields"][field] for field in FIELDS] == expected["source_numeric_literals"]
        for field in ("period_start", "period_end", "table_kind", "amended"):
            assert row[field] == case[field]
        assert row["issues"] == []
        assert row["period_shape_notes"] == (["non_quarter_period"] if case["period_end"] == "2016-01-02" else [])


@pytest.mark.parametrize("case", EXPECTED["partial_page_cases"])
def test_older_precision_forms_pad_without_rounding_and_keep_printed_literals(case, readings):
    page = readings[case["source_id"], case["physical_page"]]
    (row,) = [
        row for row in page["records"] if row["values"]["representative_literal"] == case["representative_literal"]
    ]
    assert {field: row["values"][field] for field in FIELDS} == case["values"]
    assert {field: row["raw_fields"][field] for field in FIELDS} == case["raw_fields"]
    assert row["issues"] == []


@pytest.mark.parametrize("literal,scale", [("1.001", 2), ("0.12345", 4), ("1.0", 0), ("1,23.4", 4), ("(-2.00)", 2)])
def test_unsupported_precision_and_malformed_numbers_refuse(literal, scale):
    with pytest.raises(ValueError):
        _number(literal, scale)


def test_blank_numeric_cell_remains_distinct_from_printed_zero():
    assert _number(None, 2) is None and _number("", 2) is None
    assert _number("0", 2) == "0.00"
    assert _number("(12.3)", 2) == "-12.30"


def test_excerpt_map_cannot_repeat_original_page_identity():
    source = PROVENANCE[0]
    body = (FIXTURES / source["file"]).read_bytes()
    with pytest.raises(ValueError, match="uniquely name"):
        list(iter_house_mailing_summary_pages(body, source_page_numbers={1: 1, 2: 1}))


def test_expanded_source_rows_keep_real_blanks_honorific_typos_and_heading_dates(monkeypatch):
    from decimal import Decimal

    fields = dict(zip(("distributed", "average_distributed", "total_cost", "average_cost"), FIELDS, strict=True))
    blank_cells = 0
    typo_rows = 0
    for case in CASES:
        if not case["source_rows"] or not case["source_rows"][0]["family"].startswith("mass_"):
            continue
        (page,) = replay(monkeypatch, iter_house_mailing_summary_pages, [case])
        assert len(page["records"]) == len(case["source_rows"])
        for row, source in zip(page["records"], case["source_rows"], strict=True):
            assert row["values"]["representative_literal"] == source["label"]
            typo_rows += source["label"].startswith("Honroable")
            for source_field, field in fields.items():
                cell = source["fields"][source_field]
                if cell["literal"] is None:
                    blank_cells += 1
                    assert row["values"][field] is None and row["raw_fields"][field] == ""
                else:
                    assert Decimal(row["values"][field]) == Decimal(cell["value"])
                    assert row["raw_fields"][field] == cell["literal"]
            period = source["printed_context"]["period"]
            assert (row["period_start"], row["period_end"], row["amended"]) == (
                period["start"],
                period["end"],
                period["amended"],
            )
            assert row["issues"] == []
    assert blank_cells == 5 and typo_rows == 2


@pytest.mark.parametrize(
    "source_id,page_number,start,end",
    [
        ("house-2009-07-01-pdf-full", 3336, "2008-10-01", "2009-01-02"),
        ("house-2010-07-01-pdf-full", 3327, "2009-10-01", "2010-01-02"),
    ],
)
def test_observed_empty_amended_tables_keep_their_context(monkeypatch, source_id, page_number, start, end):
    case = next(case for case in CASES if (case["source_id"], case["source_page"]) == (source_id, page_number))
    (page,) = replay(monkeypatch, iter_house_mailing_summary_pages, [case])
    assert page["status"] == "recognized_empty_mailing_summary" and page["records"] == []
    (empty,) = page["empty_tables"]
    assert (empty["period_start"], empty["period_end"], empty["amended"]) == (start, end, True)
    assert empty["table_kind"] == "mailings_and_communications"
    assert empty["issues"] == []
