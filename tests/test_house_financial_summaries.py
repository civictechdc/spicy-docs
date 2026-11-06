"""House financial summaries against independent original-page observations."""

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from spicy_docs.reading import house_financial_summaries
from spicy_docs.reading.house_financial_summaries import iter_house_summary_pages

FIXTURES = Path(__file__).parent / "fixtures/house_financial_summaries"
PROVENANCE = json.loads((FIXTURES / "provenance.json").read_text())
MODERN_SOURCE = json.loads((FIXTURES / "2026-provenance.json").read_text())
PROVENANCE.append(MODERN_SOURCE)
EXPECTED = json.loads((FIXTURES / "expectations.json").read_text())["cases"]
EXPECTED += json.loads((FIXTURES / "2026-expectations.json").read_text())["cases"]
CONTINUATIONS = json.loads((FIXTURES / "continuation-expectations.json").read_text())["cases"]
VARIANTS = json.loads((FIXTURES / "variants-provenance.json").read_text())
VARIANT_EXPECTED = json.loads((FIXTURES / "variants-expectations.json").read_text())["cases"]
REVIEWED_AMOUNTS = json.loads((FIXTURES / "reviewed-amount-pages.json").read_text())["sources"]


def read(source, selected=None):
    body = (FIXTURES / source["file"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["sha256"]
    mapping = dict(enumerate(source["original_pages"], 1))
    selected = list(mapping) if selected is None else selected
    return {
        page["source_page"]: page
        for page in iter_house_summary_pages(
            body,
            report_period_start=date.fromisoformat(source["report_period_start"]),
            report_period_end=date.fromisoformat(source["report_period_end"]),
            pages=selected,
            source_page_numbers={number: mapping[number] for number in selected},
        )
    }


@pytest.mark.parametrize("case", EXPECTED)
def test_independent_money_columns_funding_periods_and_component_roles(case):
    source = next(source for source in PROVENANCE if source["file"] == case["file"])
    readings = read(source)
    for expected_page in case["pages"]:
        page = readings[expected_page["physical_page"]]
        assert page["printed_page"] == expected_page["printed_page"]
        assert page["unassigned_money_word_indices"] == []
        for key, kind in (
            ("accountability", "accountability"),
            ("appropriation_rows", "appropriation_summary"),
            ("receipt_rows", "receipts"),
        ):
            if key not in expected_page:
                continue
            rows = [row for row in page["records"] if row["table_kind"] == kind]
            for row, expected in zip(rows, expected_page[key], strict=True):
                assert row["issues"] == []
                if key == "appropriation_rows":
                    assert list(row["values"]) == expected_page["appropriation_column_order"]
                    assert list(row["values"].values()) == expected["values_in_source_column_order"]
                    assert row["appropriation_title"] == expected["appropriation_title"]
                    assert row["funding_period_literal"] == expected["funding_period_literal"]
                else:
                    assert row["values"]["amount"] == expected["amount"]
                    assert row["row_kind"] == expected["role"]
                    if expected["source_label"] == "Stefanik, Elisa M.":
                        # Native text joins the initial directly to ellipsis
                        # leaders; retain that witness without adding a period.
                        assert row["label"] == "Stefanik, Elisa M"
                        assert "M……" in row["raw_label"]
                    else:
                        assert row["label"] == expected["source_label"]
                    if "amount_column" in expected:
                        assert row["amount_column"] == expected["amount_column"]


@pytest.mark.parametrize("source", PROVENANCE)
def test_headerless_summary_continuations_require_contiguous_original_pages(source):
    pages = read(source)
    assert pages[7]["tables"][0]["header_basis"] == "previous_contiguous_summary_page"
    assert all(row["table_kind"] == "appropriation_summary" for row in pages[7]["records"])
    assert pages[8]["tables"] == []
    isolated = read(source, selected=[2])[7]
    assert isolated["status"] == "no_recognized_summary"
    assert isolated["records"] == [] and isolated["unassigned_money_word_indices"]


def test_continuing_funding_year_keeps_the_previous_page_title_witness():
    source = next(source for source in PROVENANCE if "2009" in source["file"])
    first = read(source)[7]["records"][0]
    assert first["appropriation_title"] == "Attending Physician"
    assert first["funding_period_literal"] == "2009"
    assert first["title_origin"]["source_page"] == 6
    assert first["values"] == {
        "funds_available": "2673889.56",
        "net_disbursements": "2344700.88",
        "transfers": None,
        "unexpended_balance": "329188.68",
    }


@pytest.mark.parametrize("case", CONTINUATIONS)
def test_complete_continuation_titles_and_columns_match_independent_original_reading(case):
    source = next(source for source in PROVENANCE if source["file"] == case["file"])
    page = read(source)[case["source_page"]]
    assert page["printed_page"] == case["printed_page"]
    for row, expected in zip(page["records"], case["rows"], strict=True):
        assert row["appropriation_title"] == expected["category"]
        assert row["title_origin"]["value"] == expected["category"]
        assert row["funding_period_literal"] == expected["funding_year_literal"]
        assert list(row["values"].values()) == expected["signed_amounts_by_column"]
        assert row["issues"] == []
        if expected["category"].startswith("Gifts to United States"):
            assert len(row["title_origin"]["source_lines"]) == 3
            words = [page["words"][index]["text"] for index in row["title_origin"]["word_indices"]]
            assert " ".join(words).rstrip(":") == expected["category"]


@pytest.mark.parametrize("source", PROVENANCE)
def test_each_native_word_has_exactly_one_primary_line_and_money_is_not_duplicated(source):
    for page in read(source).values():
        assert sorted(index for line in page["lines"] for index in line["word_indices"]) == list(
            range(len(page["words"]))
        )
        money = [index for row in page["records"] for index in row["money_word_indices"]]
        assert len(money) == len(set(money))


def test_unnamed_gift_component_and_subtotal_keep_distinct_zero_occurrences():
    page = read(MODERN_SOURCE)[8]
    component, subtotal = page["records"][1:3]
    assert component["row_kind"] == "member_salary_gift"
    assert subtotal["row_kind"] == "member_salary_gifts_subtotal"
    assert component["label"] is subtotal["label"] is None
    assert component["amount_column"] == "left"
    assert subtotal["amount_column"] == "right"
    assert component["values"] == subtotal["values"] == {"amount": "0.00"}
    assert component["line"] != subtotal["line"]
    assert set(component["money_word_indices"]).isdisjoint(subtotal["money_word_indices"])


def test_unnamed_gift_roles_refuse_when_amount_columns_cannot_be_distinguished(monkeypatch):
    page = deepcopy(read(MODERN_SOURCE)[8])
    money = [page["words"][index] for row in page["records"] for index in row["money_word_indices"]]
    right_edge = max(word["bbox"][2] for word in money)
    for word in money:
        shift = right_edge - word["bbox"][2]
        word["bbox"][0] += shift
        word["bbox"][2] += shift
        word["x"] += shift
    monkeypatch.setattr(
        house_financial_summaries, "iter_house_disbursements_pages", lambda *args, **kwargs: iter([page])
    )
    result = next(
        iter_house_summary_pages(b"", report_period_start=date(2026, 4, 1), report_period_end=date(2026, 6, 30))
    )
    for row in result["records"][1:3]:
        assert row["row_kind"] == "unresolved_component"
        assert row["label"] is None and row["values"] == {"amount": "0.00"}
        assert row["amount_column"] is None
        assert set(row["issues"]) == {
            "summary_amount_column_unresolved",
            "summary_component_role_unresolved",
            "summary_period_unresolved",
        }
        assert row["period_start"] is row["period_end"] is row["period_origin"] is None


def test_repeated_title_and_year_preserve_source_rows_and_heading_occurrences():
    page = read(MODERN_SOURCE)[6]
    rows = [row for row in page["records"] if row.get("appropriation_title") == "Intern Allowance"]
    assert [row["funding_period_literal"] for row in rows] == ["2024/2025", "2025/2026", "2026/2027"] * 2
    assert [row["values"]["net_disbursements"] for row in rows] == [
        "0.00",
        "0.00",
        "161403.13",
        "-154.02",
        "-2930.00",
        "4881549.38",
    ]
    assert len({row["line"] for row in rows}) == len(rows)
    assert len({tuple(row["title_origin"]["word_indices"]) for row in rows}) == 2
    first_indices = {index for row in rows[:3] for index in row["money_word_indices"]}
    second_indices = {index for row in rows[3:] for index in row["money_word_indices"]}
    assert first_indices.isdisjoint(second_indices)


def test_colonless_no_year_preserves_the_wrapped_source_title_and_funding_period():
    page = read(MODERN_SOURCE)[7]
    row = next(row for row in page["records"] if row.get("appropriation_title") == "House Stationery revolving fund")
    assert row["funding_period_literal"] == "no year"
    assert row["raw_label"] == "(no year)"
    assert row["title_origin"]["source_page"] == 7
    assert row["values"] == {
        "opening_unexpended_balance": "1769847.11",
        "transfers_appropriations": "0.00",
        "net_disbursements": "-99649.11",
        "closing_unexpended_balance": "1869496.22",
    }


@pytest.mark.parametrize("case", VARIANT_EXPECTED, ids=lambda case: case["source_id"])
def test_native_variants_match_complete_source_amount_blank_column_and_period_census(case):
    source = next(source for source in VARIANTS if source["file"] == case["file"])
    pages = read(source)
    for expected_page in case["pages"]:
        page = pages[expected_page["source_page"]]
        assert page["unassigned_money_word_indices"] == []
        for row, expected in zip(page["records"], expected_page["rows"], strict=True):
            assert row["table_kind"] == expected["kind"]
            assert row["values"] == expected["values"]
            assert row["issues"] == expected.get("issues", [])
            assert len(row["money_word_indices"]) == sum(value is not None for value in expected["values"].values())
            if expected["row_kind"]:
                assert row["row_kind"] == expected["row_kind"]
            for key in ("period_start", "period_end", "amended"):
                assert row[key] == expected["period"][key]
            assert row["period_origin"]["source_page"] == expected["period"]["source_page"]
            assert row["period_origin"]["literal"] == expected["period"]["literal"]
        indices = [index for row in page["records"] for index in row["money_word_indices"]]
        assert len(indices) == len(set(indices))


def variant(quarter):
    return read(next(source for source in VARIANTS if source["file"] == f"house-{quarter}-variants.pdf"))


def test_amended_prior_quarter_and_current_statement_keep_distinct_visible_period_witnesses():
    pages = variant("2011-01-01")
    for number in (6, 7):
        assert all(row["amended"] and row["period_start"] == "2010-10-01" for row in pages[number]["records"])
        assert all(row["period_origin"]["amendment_word_indices"] for row in pages[number]["records"])
    for number in (8, 9, 10):
        assert all(not row["amended"] and row["period_start"] == "2011-01-01" for row in pages[number]["records"])
        assert all(row["period_origin"]["source_page"] == 8 for row in pages[number]["records"])
    assert pages[6]["records"][1]["row_kind"] == "continuing_resolution_funds"
    assert pages[8]["records"][1]["row_kind"] == "continuing_resolution_funds"
    assert pages[7]["records"][0]["period_origin"]["basis"] == "previous_contiguous_statement"


def test_isolated_receipts_do_not_inherit_the_callers_report_period():
    source = next(source for source in VARIANTS if source["file"] == "house-2011-10-01-variants.pdf")
    page = read(source, selected=[3])[8]
    assert page["records"]
    assert all(row["period_start"] is row["period_end"] is row["amended"] is None for row in page["records"])
    assert all(row["issues"] == ["summary_period_unresolved"] for row in page["records"])


def test_subtotal_inset_still_uses_the_observed_right_column():
    subtotal = variant("2011-10-01")[8]["records"][-2]
    assert subtotal["values"] == {"amount": "32411.99"}
    assert subtotal["row_kind"] == "member_salary_gifts_subtotal"
    assert subtotal["amount_column"] == "right" and subtotal["label"] is None


def test_transfer_subheadings_do_not_invent_lapsed_status():
    lapsed = [
        row
        for row in variant("2012-07-01")[6]["records"]
        if row["values"].get("amount") in {"8975000.00", "23125274.92"}
    ]
    assert [row["label"] for row in lapsed] == ["Architect of the Capitol", "General fund of the Treasury"]
    assert all(row["row_kind"] == "lapsed_transfer" for row in lapsed)
    assert all(row["component_heading_origin"]["literal"] == "Lapsed appropriations transferred to:" for row in lapsed)
    transfer = next(row for row in variant("2016-07-01")[6]["records"] if row["values"].get("amount") == "8300000.00")
    assert transfer["row_kind"] == "transfer"
    assert transfer["component_heading_origin"]["literal"] == "Transfers:"


def test_wrapped_labels_finish_on_their_own_monetary_rows():
    pages = variant("2015-01-01")
    lapsed = next(row for row in pages[6]["records"] if row["values"].get("amount") == "362633.26")
    assert lapsed["label"] == "Lapsed appropriations transferred to General fund of the Treasury"
    rows = variant("2022-04-01")[6]["records"]
    disbursed = next(row for row in rows if row["row_kind"] == "disbursements")
    deposited = next(row for row in rows if row["row_kind"] == "deposited_receipts")
    assert disbursed["label"] == "Disbursements for salaries and expenses and canceled checks"
    assert deposited["label"] == "Deposited in general fund of the Treasury"
    assert set(disbursed["word_indices"]).isdisjoint(deposited["word_indices"])


def test_source_numeric_precision_leaders_and_split_signs_keep_their_native_witnesses():
    whole = variant("2025-10-01")[6]["records"][1]
    assert whole["values"] == {"amount": "2101911000.00"}
    assert whole["raw_fields"] == {"amount": "$ 2,101,911,000"}
    assert whole["money_readings"][0]["method"] == "currency_marked_whole_dollars"
    precision = next(
        row
        for row in variant("2018-10-01")[6]["records"]
        if row["raw_fields"].get("transfers_appropriations") == "25,378,875.0"
    )
    assert precision["values"]["transfers_appropriations"] == "25378875.00"
    gift = next(row for row in variant("2015-01-01")[8]["records"] if row["values"].get("amount") == "13072.92")
    assert gift["label"] == "Gibson, Christopher P."
    assert gift["money_readings"][0]["method"] == "amount_attached_to_leader_dots"
    total = variant("2020-01-01")[7]["records"][-1]
    assert total["values"]["transfers_appropriations"] == "-6878917.10"
    assert total["raw_fields"]["transfers_appropriations"] == "($ 6,878,917.10)"
    assert len(total["money_readings"][0]["source_word_indices"]) == 2
    assert variant("2020-04-01")[8]["records"][-1]["values"] == {"amount": "-5952.49"}


def test_malformed_decimal_comma_requires_the_distinct_same_row_source_witness(monkeypatch):
    pages = variant("2020-10-01")
    row = next(row for row in pages[7]["records"] if row["repairs"])
    assert row["values"]["transfers_appropriations"] == "28384.57"
    assert row["raw_fields"]["transfers_appropriations"] == "28,384,57"
    repair = row["repairs"][0]
    assert repair["code"] == "decimal_separator_from_same_row_repeated_amount"
    assert len(repair["witness_word_indices"]) == 3
    challenged = deepcopy(list(pages.values()))
    net = repair["witness_word_indices"][1]
    challenged[1]["words"][net]["text"] = "28,384.58"
    monkeypatch.setattr(house_financial_summaries, "iter_house_disbursements_pages", lambda *a, **kw: iter(challenged))
    result = list(
        iter_house_summary_pages(b"", report_period_start=date(2020, 10, 1), report_period_end=date(2020, 12, 31))
    )
    refused = next(
        row for row in result[1]["records"] if row["raw_fields"].get("transfers_appropriations") == "28,384,57"
    )
    assert refused["values"]["transfers_appropriations"] is None
    assert refused["repairs"] == []
    assert refused["issues"] == ["unresolved_monetary_punctuation_in_transfers_appropriations"]


def test_distant_negative_sign_fragments_remain_unread_instead_of_becoming_positive(monkeypatch):
    pages = list(variant("2020-01-01").values())
    total = pages[1]["records"][-1]
    prefix, number = total["money_readings"][0]["source_word_indices"]
    word = pages[1]["words"][prefix]
    word["bbox"][0] -= 30
    word["bbox"][2] -= 30
    word["x"] -= 30
    monkeypatch.setattr(house_financial_summaries, "iter_house_disbursements_pages", lambda *a, **kw: iter(pages))
    result = list(
        iter_house_summary_pages(b"", report_period_start=date(2020, 1, 1), report_period_end=date(2020, 3, 31))
    )
    assert number in result[1]["unassigned_money_word_indices"]
    assert result[1]["records"][-1]["values"]["transfers_appropriations"] is None


@pytest.mark.parametrize("source", REVIEWED_AMOUNTS[:2], ids=lambda source: source["source_id"])
def test_reviewed_openings_change_only_the_named_values_and_append_complete_source_audits(source):
    before = source["pages"][0]
    page = deepcopy(before)
    house_financial_summaries._apply_reviewed_amount_repairs(page, source["original"]["bytes"])
    expected = (
        {8: ("6796470.91", "high"), 14: ("6494340.21", "high")}
        if source["source_id"] == "house-2011-04-01-pdf-full"
        else {41: ("7140551.55", "medium")}
    )
    repaired = [row for row in page["records"] if row["repairs"]]
    assert {row["line"] for row in repaired} == set(expected)
    for row in repaired:
        value, confidence = expected[row["line"]]
        assert row["values"]["opening_unexpended_balance"] == value
        (repair,) = row["repairs"]
        assert repair["code"] == "opening_balance_from_cross_quarter_source_evidence"
        assert repair["method"] == "reviewed_source_correction"
        assert repair["source_sha256"] == page["source_sha256"]
        assert repair["source_byte_size"] == source["original"]["bytes"]
        assert repair["source_page"] == page["source_page"]
        assert repair["raw_before"] == row["raw_fields"][repair["field"]]
        assert repair["source_word"] == page["words"][repair["source_word"]["index"]]
        assert repair["independent_approval"]["confidence"] == confidence
        assert repair["independent_approval"]["sha256"] == (
            "sha256:04cffe081d10978021c516fa625c5af4dff5fe6bc27014eb6b52d05264ae1301"
        )
        assert repair["source_witnesses"] and repair["cross_quarter_evidence"]
        if confidence == "medium":
            assert "inference" in repair["independent_approval"]["limits"][0]
        house_financial_summaries._check_appropriation_balance(row)
        assert row["issues"] == []
        row["values"][repair["field"]] = repair["normalized_before"]
        row["repairs"] = []
    assert page == before


@pytest.mark.parametrize(
    "change",
    [
        "size",
        "physical_page",
        "printed_page",
        "missing_row",
        "duplicate_row",
        "raw",
        "value",
        "period",
        "title",
        "row_words",
        "money_words",
        "word",
        "missing_word",
    ],
)
def test_reviewed_opening_refuses_a_changed_original_page_or_literal_row(change):
    source = REVIEWED_AMOUNTS[0]
    page = deepcopy(source["pages"][0])
    size = source["original"]["bytes"]
    row = next(row for row in page["records"] if row["line"] == 8)
    if change == "size":
        size += 1
    elif change == "physical_page":
        page["page"] = 1
    elif change == "printed_page":
        page["printed_page"] = "VII"
    elif change == "missing_row":
        page["records"].remove(row)
    elif change == "duplicate_row":
        page["records"].append(deepcopy(row))
    elif change == "raw":
        row["raw_fields"]["opening_unexpended_balance"] = "6,796,470.91"
    elif change == "value":
        row["values"]["opening_unexpended_balance"] = "6794470.92"
    elif change == "period":
        row["period_start"] = "2010-10-01"
    elif change == "title":
        row["appropriation_title"] = "Allowances and Expenses"
    elif change == "row_words":
        row["word_indices"] = row["word_indices"][1:]
    elif change == "money_words":
        row["money_word_indices"] = row["money_word_indices"][1:]
    elif change == "word":
        page["words"][35]["text"] = "6,796,470.91"
    else:
        page["words"] = page["words"][:35]
    with pytest.raises(ValueError, match="reviewed original page|reviewed literal row"):
        house_financial_summaries._apply_reviewed_amount_repairs(page, size)


def test_same_literal_page_from_an_unapproved_original_is_not_repaired():
    source = REVIEWED_AMOUNTS[1]
    page = deepcopy(source["pages"][0])
    page["source_sha256"] = "sha256:" + "0" * 64
    before = deepcopy(page)
    house_financial_summaries._apply_reviewed_amount_repairs(page, source["original"]["bytes"])
    assert page == before
    # The bounded PDF excerpt is likewise not the approved complete original.
    row = next(row for row in variant("2025-10-01")[6]["records"] if row["line"] == 41)
    assert row["values"]["opening_unexpended_balance"] == "7140561.56"
    assert row["raw_fields"]["opening_unexpended_balance"] == "7,140,561.56"
    assert row["repairs"] == []
    assert row["issues"] == ["printed_appropriation_balance_mismatch"]


def test_original_unresolved_balances_are_annotated_without_changing_any_cell():
    pages = deepcopy(REVIEWED_AMOUNTS[2]["pages"])
    expected = {"1605189.30", "5183387.84", "43850994.28", "2405689.78", "1425468.12", "3180712.80"}
    flagged = set()
    for page in pages:
        for row in page["records"]:
            before = deepcopy(row)
            house_financial_summaries._check_appropriation_balance(row)
            if row["issues"]:
                assert row["issues"] == ["printed_appropriation_balance_mismatch"]
                flagged.add(row["values"]["opening_unexpended_balance"])
                row["issues"] = []
            assert row == before
    assert flagged == expected


def test_negative_transfers_use_the_source_column_convention_and_blanks_stay_unknown():
    page = REVIEWED_AMOUNTS[2]["pages"][0]
    control = deepcopy(
        next(row for row in page["records"] if row["values"].get("opening_unexpended_balance") == "108894.55")
    )
    assert control["values"]["transfers_appropriations"] == "-80000.00"
    house_financial_summaries._check_appropriation_balance(control)
    assert control["issues"] == []
    control["values"]["transfers_appropriations"] = "80000.00"
    house_financial_summaries._check_appropriation_balance(control)
    assert control["issues"] == ["printed_appropriation_balance_mismatch"]
    control["issues"] = []
    control["values"]["closing_unexpended_balance"] = None
    before = deepcopy(control)
    house_financial_summaries._check_appropriation_balance(control)
    assert control == before
