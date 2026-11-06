"""Annual allowance rows against the sealed original-only appendix census."""

import gzip
import hashlib
import json
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from spicy_docs.reading.house_allowance_summaries import (
    iter_house_allowance_summary_pages,
    validate_allowance_record,
)
from tests.summary_table_fixtures import CASES, replay


def allowance_cases():
    return [
        case for case in CASES if not case["source_rows"] or case["source_rows"][0]["family"] == "annual_allowance_rows"
    ]


def test_original_table_rows_keep_names_caucuses_district_literals_and_exact_amounts(monkeypatch):
    sources = defaultdict(list)
    for case in allowance_cases():
        sources[case["source_id"]].append(case)
    for cases in sources.values():
        pages = replay(monkeypatch, iter_house_allowance_summary_pages, cases)
        for case, page in zip(cases, pages, strict=True):
            assert len(page["records"]) == len(case["source_rows"])
            for row, source in zip(page["records"], case["source_rows"], strict=True):
                assert row["values"]["name_literal"] == source["label"]
                assert row["values"]["state_literal"] == source["state_literal"]
                assert row["values"]["district_literal"] == source["district_literal"]
                assert Decimal(row["values"]["allowance_amount"]) == Decimal(
                    source["fields"]["allowance_amount"]["value"]
                )
                assert row["raw_fields"]["allowance_amount"] == source["fields"]["allowance_amount"]["literal"]
                assert row["printed_title_year"] == source["printed_context"]["title"]["year"]
                assert row["row_kind"] == "annual_allowance"


def test_amended_section_has_its_own_observed_period_and_keeps_equal_rows(monkeypatch):
    cases = [case for case in CASES if case["source_id"] == "house-2017-10-01-pdf-full"]
    pages = {page["source_page"]: page for page in replay(monkeypatch, iter_house_allowance_summary_pages, cases)}
    current = pages[2499]["records"][0]
    amended = pages[2515]["records"][0]
    assert current["values"] == amended["values"]
    assert current["amended"] is False and current["period_start"] is None and current["period_end"] is None
    assert amended["amended"] is True
    assert (amended["period_start"], amended["period_end"]) == ("2017-07-01", "2017-09-30")
    assert current["section_origin"]["source_page"] == 2498
    assert amended["section_origin"]["source_page"] == 2514
    assert amended["issues"] == []
    assert pages[2514]["status"] == "allowance_formula_unparsed"
    assert pages[2514]["native_text"]
    assert pages[2514]["unread"][0]["reason"] == "formula_units_and_conditions_not_normalized"


def test_headerless_continuation_keeps_first_row_and_contiguous_header_evidence(monkeypatch):
    cases = [case for case in CASES if case["source_id"] == "house-2009-07-01-pdf-full" and case["source_page"] >= 3337]
    pages = replay(monkeypatch, iter_house_allowance_summary_pages, cases)
    assert pages[2]["records"][0]["row"] == 0
    assert pages[2]["records"][0]["values"]["name_literal"] == "Blumenauer, Earl"
    assert all(row["column_origin"]["source_page"] == 3338 and row["issues"] == [] for row in pages[2]["records"])
    isolated = replay(monkeypatch, iter_house_allowance_summary_pages, [cases[2]])[0]
    assert len(isolated["records"]) == len(pages[2]["records"])
    assert isolated["records"][0]["column_origin"] is None
    assert isolated["records"][0]["section_origin"] is None
    assert isolated["records"][0]["amended"] is None
    assert isolated["records"][0]["issues"] == ["allowance_column_header_not_read", "allowance_section_not_read"]


def test_reviewed_year_repairs_only_the_governed_year_and_preserves_both_literals(monkeypatch):
    cases = [case for case in CASES if case["source_id"] == "house-2013-01-01-pdf-full" and case["source_page"] < 2978]
    pages = replay(monkeypatch, iter_house_allowance_summary_pages, cases)
    for page in pages[1:]:
        for row in page["records"]:
            assert row["printed_title_year"] == 2013
            assert row["printed_column_year"] == 2012
            assert row["allowance_year"] == 2013
            assert row["issues"] == []
            assert row["column_origin"]["raw_fields"]["allowance_amount"] == "2012 MRA"
            assert row["repairs"][0]["method"] == "source_specific_cross_quarter_reconciliation"
            assert row["repairs"][0]["independent_approval"]["sha256"] == (
                "sha256:d99f86e11fea1e2eab7532e92f480e40dafd7d2e14783f2f7e829090fd3ea4a7"
            )
    assert "FY 2012" in pages[0]["native_text"]


def test_other_originals_with_conflicting_years_remain_unresolved(monkeypatch):
    cases = deepcopy(
        [case for case in CASES if case["source_id"] == "house-2013-01-01-pdf-full" and case["source_page"] < 2978]
    )
    for case in cases:
        case["metadata"]["source_sha256"] = "0" * 64
    pages = replay(monkeypatch, iter_house_allowance_summary_pages, cases)
    assert all(
        row["allowance_year"] is None and row["issues"] == ["printed_title_column_year_conflict"]
        for page in pages[1:]
        for row in page["records"]
    )


@pytest.mark.parametrize("changed", ["size", "header_literal", "header_box", "title"])
def test_known_original_with_changed_year_witness_refuses(monkeypatch, changed):
    cases = deepcopy(
        [case for case in CASES if case["source_id"] == "house-2013-01-01-pdf-full" and case["source_page"] < 2978]
    )
    target = cases[1]
    if changed == "size":
        target["metadata"]["source_size_bytes"] += 1
    elif changed == "header_literal":
        target["tables"][0]["cells"][0][3] = "2013 MRA"
    elif changed == "header_box":
        target["tables"][0]["cell_boxes"][0][3]["x0"] += 0.01
    else:
        for block in target["native_blocks"]:
            if "2013 Members" in block["text"]:
                block["text"] = block["text"].replace("2013 Members", "2014 Members")
    with pytest.raises(ValueError, match="reviewed"):
        replay(monkeypatch, iter_house_allowance_summary_pages, cases)


def wider_cases(source):
    root = Path(__file__).parent / "fixtures/house_appendix_summaries"
    provenance = json.loads((root / "wider-layouts-provenance.json").read_text())
    body = (root / provenance["fixture"]["file"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == provenance["fixture"]["sha256"]
    return [case for case in json.loads(gzip.decompress(body)) if case["source_id"] == source]


def test_same_page_amended_formula_and_four_allowance_rows_remain_distinct(monkeypatch):
    [page] = replay(monkeypatch, iter_house_allowance_summary_pages, wider_cases("house-2017-07-01-pdf-full"))
    assert page["status"] == "allowance_summary_read"
    assert page["unread"] == [
        {"reason": "formula_units_and_conditions_not_normalized", "scope": "native_text_above_allowance_table"}
    ]
    assert [(row["values"]["name_literal"], row["values"]["allowance_amount"]) for row in page["records"]] == [
        ("8th District of Ohio", "1242364.00"),
        ("Fattah, Chaka", "1271084.00"),
        ("Takai, Mark", "1341726.00"),
        ("Whitfield, Ed", "1264210.00"),
    ]
    assert all(
        row["amended"] is True
        and row["allowance_year"] == 2016
        and row["section_origin"]["source_page"] == 2628
        and row["period_start"] is None
        and row["period_end"] is None
        and row["issues"] == []
        for row in page["records"]
    )


def test_wrapped_legislative_year_heading_witnesses_the_following_table(monkeypatch):
    formula, table = replay(monkeypatch, iter_house_allowance_summary_pages, wider_cases("house-2024-01-01-pdf-full"))
    assert formula["status"] == "allowance_formula_unparsed"
    assert formula["section_origin"]["heading"] == "MEMBERS’ REPRESENTATIONAL ALLOWANCE LEGISLATIVE YEAR 2024"
    assert len(formula["section_origin"]["blocks"]) == 2
    assert table["records"]
    assert all(row["section_origin"] == formula["section_origin"] and row["issues"] == [] for row in table["records"])


def test_native_amount_positions_resolve_a_shared_cell_without_inventing_a_border(monkeypatch):
    [page] = replay(monkeypatch, iter_house_allowance_summary_pages, wider_cases("house-2021-10-01-pdf-full"))
    first, second = page["records"][9:11]
    assert page["tables"][0]["cells"][9][3] == "$1,518,721.00\n$884,492.00"
    assert page["tables"][0]["cells"][10][3] is None
    assert page["tables"][0]["cell_boxes"][10][3] is None
    assert [row["raw_fields"]["allowance_amount"] for row in (first, second)] == ["$1,518,721.00", "$884,492.00"]
    assert [row["values"]["allowance_amount"] for row in (first, second)] == ["1518721.00", "884492.00"]
    for row, block in [(first, 42), (second, 46)]:
        assert row["cell_origins"]["allowance_amount"] == {
            "method": "native_line_in_merged_amount_cell",
            "table": 0,
            "cell_row": 9,
            "column": 3,
            "alignment_row": row["row"],
            "native_block": block,
        }
        validate_allowance_record(page, row)


@pytest.mark.parametrize("changed", ["value", "other_row_block", "native_position"])
def test_changed_merged_amount_witness_refuses(monkeypatch, changed):
    [page] = replay(monkeypatch, iter_house_allowance_summary_pages, wider_cases("house-2021-10-01-pdf-full"))
    row = page["records"][10]
    if changed == "value":
        row["values"]["allowance_amount"] = "884492.01"
    elif changed == "other_row_block":
        row["cell_origins"]["allowance_amount"]["native_block"] = 42
    else:
        page["native_blocks"][46]["box"] = page["native_blocks"][42]["box"]
    with pytest.raises(ValueError, match="native"):
        validate_allowance_record(page, row)


def test_ambiguous_native_amount_lines_refuse_instead_of_creating_a_blank(monkeypatch):
    cases = wider_cases("house-2021-10-01-pdf-full")
    cases[0]["native_blocks"].append(deepcopy(cases[0]["native_blocks"][46]))
    with pytest.raises(ValueError, match="complete native text"):
        replay(monkeypatch, iter_house_allowance_summary_pages, cases)


def test_currency_spacing_remains_in_the_observed_literal(monkeypatch):
    [page] = replay(monkeypatch, iter_house_allowance_summary_pages, wider_cases("house-2025-01-01-pdf-full"))
    row = page["records"][0]
    assert row["raw_fields"]["allowance_amount"] == "$ 1,925,725.00"
    assert row["values"]["allowance_amount"] == "1925725.00"
    assert "cell_origins" not in row
