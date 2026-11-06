"""Compare native summary readings to independently transcribed original pages."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from spicy_docs.reading.senate_disbursement_summaries import iter_senate_summary_pages

FIXTURES = Path(__file__).parent / "fixtures/senate_summaries"
CASES = json.loads((FIXTURES / "manual-expectations.json").read_text())["cases"]
SOURCES = {item["fixture"]: item for item in json.loads((FIXTURES / "provenance.json").read_text())["files"]}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["source_id"] + "-" + str(case["physical_page"]))
def test_every_manually_reviewed_summary_cell_and_role_survives(case):
    source = SOURCES[case["fixture"]]
    body = (FIXTURES / case["fixture"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["fixture_sha256"]
    (page,) = iter_senate_summary_pages(
        body,
        pages=[case["fixture_page"]],
        source_page_numbers={case["fixture_page"]: case["physical_page"]},
    )
    assert page["source_page"] == case["physical_page"]
    assert len(page["records"]) == len(case["rows"])
    for actual, expected in zip(page["records"], case["rows"], strict=True):
        assert actual["values"] == expected["cells"]
        assert actual["period_start"] == case["period_start"]
        assert actual["period_end"] == case["period_end"]
        assert actual["row_kind"] == {"report_appropriation_total": "report_total"}.get(
            expected["role"], expected["role"]
        )
        for field in ("label", "appropriation_title", "appropriation_number", "funding_year_literal"):
            if field in expected:
                assert actual[field] == expected[field]
        assert not actual["issues"]
    assert not page["issues"]
    assert sum(len(grid["header_money_annotations"]) for grid in page["grids"]) == len(
        case["header_numeric_annotations"]
    )
    assert all(not grid["unassigned_money_word_indices"] for grid in page["grids"])
    positions = [(row["table"], row["ruled_row"], row["line"]) for row in page["records"]]
    assert len(positions) == len(set(positions))


def test_repeated_summary_labels_remain_distinct_occurrences():
    case = next(case for case in CASES if case["source_id"] == "senate-2025-04-01-pdf-full")
    (page,) = iter_senate_summary_pages((FIXTURES / case["fixture"]).read_bytes())
    payroll = [row for row in page["records"] if row["label"] == "Net Payroll Expenses"]
    assert [row["values"]["period_net_expenditures"] for row in payroll] == ["0.00", "-21400.79"]
    assert [row["values"]["total_funding_ytd"] for row in payroll] == ["-3956.00", "-542413.52"]
    assert payroll[0]["line"] != payroll[1]["line"]


def test_filled_backgrounds_and_split_native_amounts_preserve_reviewed_columns():
    source = json.loads((FIXTURES / "2021-10-01-appropriation-native.json").read_text())
    body = (FIXTURES / source["fixture"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["fixture_sha256"]
    pages = list(iter_senate_summary_pages(body, source_page_numbers=dict(enumerate(source["source_pages"], 1))))
    assert all(page["status"] == "summary_read" for page in pages)
    first = pages[0]
    assert first["table_reading"]["method"] == "lines_strict_after_unrecognized_appropriation_grid"
    assert first["table_reading"]["initial_observations"][0]["column_count"] == 8
    assert first["grids"][0]["observation"]["column_count"] == 9
    assert len(first["records"]) == len(source["page11_rows"])
    for actual, expected in zip(first["records"], source["page11_rows"], strict=True):
        assert actual["values"] == expected["values"]
        assert actual["appropriation_number"] == expected["account_number"]
        assert actual["funding_year_literal"] == expected["funding_period_literal"]
        assert actual["period_start"] == source["period_start"]
        assert actual["period_end"] == source["period_end"]
        assert not actual["issues"]
    last = first["records"][-1]
    assert last["raw_fields"]["unexpended_balance"] == "131,882, 706.04"
    assert last["money_readings"] == [
        {
            "field": "unexpended_balance",
            "source_word_indices": [199, 200],
            "literal": "131,882, 706.04",
            "value": "131882706.04",
            "method": "native_fragments_within_ruled_money_cell",
        }
    ]
    assert [first["words"][i]["text"] for i in (199, 200)] == ["131,882,", "706.04"]
    assert {199, 200} <= set(last["money_word_indices"])


def test_two_complete_money_values_in_one_cell_remain_ambiguous():
    from spicy_docs.extraction import Box
    from spicy_docs.reading.senate_disbursement_summaries import _money_rows

    words = [
        {"index": i, "text": value, "x": 10 + i * 20, "y": 20, "bbox": [5 + i * 20, 15, 15 + i * 20, 25]}
        for i, value in enumerate(("12.34", "56.78"))
    ]
    (row,) = _money_rows(words, {"amount": {"box": Box(0, 0, 1, 1)}}, ("amount",), 100)
    assert row["values"] == {"amount": None}
    assert row["raw_fields"] == {"amount": "12.34 56.78"}
    assert row["issues"] == ["multiple_amounts_in_amount"]


def encoded_font_fixture(monkeypatch):
    from spicy_docs.reading import senate_disbursement_summaries as reader

    source = json.loads((FIXTURES / "2017-04-01-encoded-fonts.json").read_text())
    body = (FIXTURES / source["fixture"]).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == source["fixture_sha256"]
    rules = deepcopy(reader._FONT_REPAIRS)
    assert len(rules) == 1
    rules[0].update(source_sha256=source["fixture_sha256"], source_byte_size=source["fixture_bytes"])
    for font in rules[0]["fonts"]:
        font["encoding_object_text_sha256"] = source["fixture_font_encoding_text_sha256"][font["font"]]
    monkeypatch.setattr(reader, "_FONT_REPAIRS", rules)
    return reader, source, body


def test_reviewed_font_codes_recover_every_manual_cell_and_preserve_native_words(monkeypatch):
    reader, source, body = encoded_font_fixture(monkeypatch)
    from spicy_docs.reading.senate_disbursements import iter_senate_disbursements_pages

    options = {"source_page_numbers": dict(enumerate(source["source_pages"], 1))}
    before = list(iter_senate_disbursements_pages(body, **options))
    after = list(reader.iter_senate_summary_pages(body, **options))
    assert all(page["status"] == "summary_read" for page in after)
    for native, page in zip(before, after, strict=True):
        assert page["words"] == native["words"]
        assert page["text"] == native["text"]
        assert page["font_reading"]["initial_observations"]
        for word in page["font_reading"]["words"]:
            assert word["native_text"] == page["words"][word["word_index"]]["text"]
    for actual, expected in zip(after[0]["records"], source["page11_rows"], strict=True):
        assert actual["values"] == expected["values"]
        assert actual["appropriation_number"] == expected["account_number"]
        assert actual["funding_year_literal"] == expected["funding_period_literal"]
        assert (actual["period_start"], actual["period_end"]) == (source["period_start"], source["period_end"])
        assert not actual["issues"]


def test_font_recovery_requires_the_reviewed_original_and_page(monkeypatch):
    source = json.loads((FIXTURES / "2017-04-01-encoded-fonts.json").read_text())
    body = (FIXTURES / source["fixture"]).read_bytes()
    (unselected,) = iter_senate_summary_pages(body, pages=[1], source_page_numbers={1: 11})
    assert "font_reading" not in unselected and not unselected["records"]
    reader, _, body = encoded_font_fixture(monkeypatch)
    (wrong_page,) = reader.iter_senate_summary_pages(body, pages=[1], source_page_numbers={1: 10})
    assert "font_reading" not in wrong_page and not wrong_page["records"]


@pytest.mark.parametrize("field", ["font_bytes", "encoding_object_text_sha256", "mapping"])
def test_reviewed_font_or_character_drift_refuses(field, monkeypatch):
    reader, _, body = encoded_font_fixture(monkeypatch)
    font = reader._FONT_REPAIRS[0]["fonts"][0]
    if field == "font_bytes":
        font[field]["sha256"] = "sha256:" + "0" * 64
    elif field == "mapping":
        del font[field]["!"]
    else:
        font[field] = "sha256:" + "0" * 64
    with pytest.raises(ValueError, match="font.*differs|unreviewed character"):
        list(reader.iter_senate_summary_pages(body, pages=[1], source_page_numbers={1: 11}))


def test_visible_digit_repair_keeps_the_wrong_invisible_literal_and_valid_same_glyph(monkeypatch):
    from spicy_docs.reading import senate_disbursement_summaries as reader

    source = json.loads((FIXTURES / "2021-10-01-appropriation-native.json").read_text())
    body = (FIXTURES / source["fixture"]).read_bytes()
    (before,) = reader.iter_senate_summary_pages(body, pages=[4])
    rules = deepcopy(reader._AMOUNT_REPAIRS)
    assert len(rules) == 1
    rules[0].update(source_sha256=source["fixture_sha256"], source_byte_size=len(body), source_page=4)
    monkeypatch.setattr(reader, "_AMOUNT_REPAIRS", rules)
    (after,) = reader.iter_senate_summary_pages(body, pages=[4])
    assert after["invisible_native_text"] == before["invisible_native_text"]
    assert 45 in after["invisible_native_text"]["word_indices"]
    for original, row in zip(before["records"], after["records"], strict=True):
        if row["appropriation_number"] != "0140":
            assert row == original
            continue
        assert row["raw_fields"]["net_expenditures"] == "-602,323.90"
        assert row["values"]["net_expenditures"] == "-802323.90"
        assert row["values"]["revolving_fund_receipts"] == "475640.20"
        assert row["repairs"] == rules
        row["values"]["net_expenditures"] = original["values"]["net_expenditures"]
        del row["repairs"]
        assert row == original
    assert after == before


def test_visible_digit_repair_refuses_changed_source_words(monkeypatch):
    from spicy_docs.reading import senate_disbursement_summaries as reader
    from spicy_docs.reading.financial_repairs import apply_reviewed_cells

    source = json.loads((FIXTURES / "2021-10-01-appropriation-native.json").read_text())
    body = (FIXTURES / source["fixture"]).read_bytes()
    (page,) = reader.iter_senate_summary_pages(body, pages=[4])
    rules = deepcopy(reader._AMOUNT_REPAIRS)
    rules[0].update(source_sha256=source["fixture_sha256"], source_byte_size=len(body), source_page=4)
    page["words"][45]["text"] = "-502,323.90"
    with pytest.raises(ValueError, match="reviewed literal row"):
        apply_reviewed_cells(page, len(body), rules, chamber="Senate")


def test_every_rendered_2021_cell_matches_after_exact_source_recovery(monkeypatch):
    from spicy_docs.reading import senate_disbursement_summaries as reader

    source = json.loads((FIXTURES / "2021-10-01-appropriation-native.json").read_text())
    body = (FIXTURES / source["fixture"]).read_bytes()
    rules = deepcopy(reader._AMOUNT_REPAIRS)
    rules[0].update(source_sha256=source["fixture_sha256"], source_byte_size=len(body), source_page=4)
    monkeypatch.setattr(reader, "_AMOUNT_REPAIRS", rules)
    for page, oracle in zip(reader.iter_senate_summary_pages(body), source["rendered_pages"], strict=True):
        assert source["source_pages"][page["page"] - 1] == oracle["source_page"]
        assert page["invisible_native_text"]["word_indices"]
        for actual, expected in zip(page["records"], oracle["rows"], strict=True):
            assert actual["values"] == expected["values"]
            assert actual["appropriation_number"] == expected["account_number"]
            # The image oracle establishes funding identity; its manual spaces
            # do not replace the separately retained native spelling.
            if expected["funding_period_literal"] is None:
                assert actual["funding_year_literal"] is None
            else:
                assert "".join(actual["funding_year_literal"].split()) == "".join(
                    expected["funding_period_literal"].split()
                )
            assert (actual["period_start"], actual["period_end"]) == (source["period_start"], source["period_end"])
