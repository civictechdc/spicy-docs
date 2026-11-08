"""Compare retained image readings with independently corrected source literals."""

import copy
import hashlib
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from spicy_docs.extraction import Box, Raster, Recognition, TextBlock
from spicy_docs.reading.ocr_observations import OcrView, pixels_sha256
from spicy_docs.reading.senate_disbursements_ocr import (
    plan_senate_disbursements_ocr,
    read_senate_disbursements_ocr,
)

FIXTURES = Path(__file__).parent / "fixtures/senate_disbursements_ocr"


def _load(name):
    return json.loads((FIXTURES / name).read_text())


def _reading(value):
    return Recognition(
        value["text"],
        value["configuration"],
        value["raw"],
        blocks=tuple(
            TextBlock(b["text"], Box(**b["box"]) if b["box"] else None, b.get("confidence")) for b in value["blocks"]
        ),
        text_format=value.get("text_format", "plain"),
    )


@pytest.fixture(scope="module")
def case():
    spec = _load("provenance.json")
    for item in spec["files"]:
        body = (FIXTURES / item["file"]).read_bytes()
        assert "sha256:" + hashlib.sha256(body).hexdigest() == item["sha256"]
        assert len(body) == item["bytes"]
    plan = plan_senate_disbursements_ocr(
        Raster((FIXTURES / "image.png").read_bytes(), *spec["pixels"]),
        _reading(_load("geometry.json")["observations"][0]),
        source_sha256=spec["source_sha256"],
        source_page=spec["source_page"],
    )
    views = []
    for region in plan.regions:
        retained = _load(region.id + ".json")
        view = OcrView(region, _reading(retained["observations"][0]))
        assert pixels_sha256(region.raster.data) == spec["input_pixels_sha256"][region.id]
        assert list(region.row_ids) == retained["selected_row_ids"]
        views.append(view)
    return plan, tuple(views)


def _rows(result):
    return sorted(result["associations"], key=lambda row: row["money_cells"][0]["measured_box"][1])


def _text(view, text):
    raw = copy.deepcopy(view.reading.raw)
    raw["pages"][0]["predictions"]["vlm_response"]["text"] = text
    return replace(view, reading=replace(view.reading, raw=raw))


def test_every_original_field_amount_and_local_account_is_preserved(case):
    plan, views = case
    result = read_senate_disbursements_ocr(plan, views)
    expected = _load("expectations.json")
    rows = _rows(result)
    assert len(rows) == len(expected["transaction_records"]) == 16
    assert result["unmatched_source_financial_rows"] == result["unmatched_model_financial_lines"] == []
    for row, source in zip(rows, expected["transaction_records"], strict=True):
        assert row["literal_fields"] == {key: source[key] for key in row["literal_fields"]}
        (money,) = row["money_cells"]
        assert money["model_decimal_literal"] == source["amount"]
        block = plan.geometry.blocks[money["measured_observation_index"] - 1]
        assert money["measured_raw_text"] == block.text
        assert money["measured_box"] == [block.box.x0, block.box.y0, block.box.x1, block.box.y1]
        assert money["model_geometry"] is row["model"]["model_box"] is None
        assert row["status"] == "uniquely_associated_reading"
    context = rows[0]["context"]
    assert context["office_literal"] == expected["manual_context"]["office"]
    assert context["funding_year_start_literal"] == "2020"
    assert context["funding_year_end_literal"] == "2024"
    assert context["appropriation_title_literal"] == expected["manual_context"]["appropriation_title"]
    assert sum(Decimal(row["money_cells"][0]["model_decimal_literal"]) for row in rows) == Decimal("61855.38")


def test_printed_missing_slash_survives_its_separate_normalization(case):
    result = read_senate_disbursements_ocr(*case)
    row = _rows(result)[10]
    assert row["literal_fields"]["document"] == "VSAA22304703"
    assert row["literal_fields"]["service_end_literal"] == "03/202023"
    assert row["normalized_dates"]["service_end_literal"] == "2023-03-20"
    assert row["date_normalizations"] == [
        {
            "field": "service_end_literal",
            "raw": "03/202023",
            "value": "2023-03-20",
            "rule": "missing-year-date-separator",
            "measured_observation_indices": [126],
        }
    ]
    assert sum(len(r["date_normalizations"]) for r in result["associations"]) == 1
    assert "03/202023" in row["model"]["raw_text"]


def test_summary_and_ambiguous_positioned_text_stay_outside_ledger_qualification(case):
    plan, views = case
    result = read_senate_disbursements_ocr(plan, views)
    assert result["issues"] == ["non_ledger_content_not_read"]
    assert any(b["text"] == "128,753,000.00" for b in result["other_measured_blocks"])
    assert [b["index"] for b in result["ambiguous_row_blocks"]] == [69]
    assert all(69 not in [b["index"] for b in r["source_measured_blocks"]] for r in result["associations"])
    assert result["qualification"] == "bounded_source_observations_not_publication"


def test_model_order_cannot_assign_source_positions(case):
    plan, views = case
    ledger = views[0]
    reversed_view = _text(ledger, "\n".join(reversed(ledger.text.splitlines())))
    actual = _rows(read_senate_disbursements_ocr(plan, (reversed_view, views[1])))
    expected = _rows(read_senate_disbursements_ocr(plan, views))
    assert [r["literal_fields"] for r in actual] == [r["literal_fields"] for r in expected]
    assert [r["source_row_id"] for r in actual] == [r["source_row_id"] for r in expected]


@pytest.mark.parametrize("change", ["sign", "missing", "duplicate"])
def test_money_mutation_missing_and_duplicate_model_rows_never_pass_as_complete(case, change):
    plan, views = case
    lines = views[0].text.splitlines()
    if change == "sign":
        lines[3] = lines[3].replace("$9,323.00", "-$9,323.00")
    elif change == "missing":
        del lines[3]
    else:
        lines.append(lines[3])
    result = read_senate_disbursements_ocr(plan, (_text(views[0], "\n".join(lines)), views[1]))
    assert [r["id"] for r in result["unmatched_source_financial_rows"]] == ["money-165"]
    if change == "duplicate":
        assert result["multiply_associated_source_rows"] == ["money-165"]
        assert all(
            r["status"] == "refused_multiple_model_readings"
            for r in result["associations"]
            if r["source_row_id"] == "money-165"
        )


@pytest.mark.parametrize("change", ["missing", "different"])
def test_missing_or_disagreeing_context_never_inherits_an_account(case, change):
    plan, views = case
    selected = views[:1] if change == "missing" else (views[0], _text(views[1], views[1].text.replace("2024", "2025")))
    result = read_senate_disbursements_ocr(plan, selected)
    assert len(result["associations"]) == 16
    assert all(r["context"]["status"] == "unread" for r in result["associations"])
    assert any(issue.startswith("source_account_context_") for issue in result["issues"])


@pytest.mark.parametrize("change", ["pixels", "row_ids", "duplicate_view"])
def test_forged_image_regions_and_duplicate_views_refuse(case, change):
    plan, views = case
    if change == "pixels":
        region = replace(views[0].region, raster=replace(views[0].region.raster, data=b"wrong crop"))
        selected = (replace(views[0], region=region), views[1])
    elif change == "row_ids":
        selected = (replace(views[0], region=replace(views[0].region, row_ids=("money-165",))), views[1])
    else:
        selected = (*views, views[0])
    with pytest.raises(ValueError):
        read_senate_disbursements_ocr(plan, selected)


def test_unlocated_recognition_and_missing_headers_cannot_be_empty_success(case):
    plan, _ = case
    for blocks in ((), tuple(b for b in plan.geometry.blocks if b.text != "AMOUNT ($)"), (TextBlock("unplaced"),)):
        with pytest.raises(ValueError):
            plan_senate_disbursements_ocr(
                plan.image,
                replace(plan.geometry, blocks=blocks),
                source_sha256=plan.source_sha256,
                source_page=plan.source_page,
            )


def test_date_separator_repair_requires_an_exact_measured_literal(case):
    plan, views = case
    rows = copy.deepcopy(plan.rows)
    for row in rows:
        row["blocks"] = [w for w in row["blocks"] if w["index"] != 126]
    result = read_senate_disbursements_ocr(replace(plan, rows=rows), views)
    row = _rows(result)[10]
    assert row["literal_fields"]["service_end_literal"] == "03/202023"
    assert row["normalized_dates"]["service_end_literal"] is None
    assert row["date_normalizations"] == []
