"""Offline replay of measured geometry, retained model readings and raw-image assertions."""

import copy
import hashlib
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from spicy_docs.extraction import Box, Raster
from spicy_docs.extraction.model import Recognition, TextBlock
from spicy_docs.reading.house_disbursements_ocr import (
    DEFAULT_MAX_REGION_PIXELS,
    HouseOcrView,
    house_ocr_witness_region,
    plan_house_disbursements_ocr,
    read_house_disbursements_ocr,
)
from spicy_docs.reading.ocr_observations import pixels_sha256

FIXTURES = Path(__file__).parent / "fixtures/house_disbursements_ocr"


def read(name):
    return json.loads((FIXTURES / name).read_text())


def checked(name, sha):
    body = (FIXTURES / name).read_bytes()
    assert "sha256:" + hashlib.sha256(body).hexdigest() == sha
    return body


def recognition(body):
    value = json.loads(body)
    blocks = tuple(
        TextBlock(b["text"], Box(**b["box"]) if b["box"] else None, b.get("confidence")) for b in value["blocks"]
    )
    return Recognition(
        value["text"], value["configuration"], value["raw"], blocks=blocks, text_format=value["text_format"]
    )


@pytest.fixture(scope="module")
def cases():
    result = {}
    for spec in read("provenance.json")["cases"]:
        image = Raster(checked(spec["image_file"], spec["image_sha256"]), *spec["pixels"])
        geometry = recognition(checked(spec["geometry_file"], spec["geometry_sha256"]))
        plan = plan_house_disbursements_ocr(
            image, geometry, source_sha256=spec["source_sha256"], source_page=spec["source_page"]
        )
        views = []
        for selected in spec["views"]:
            if "primary_region" in selected:
                region = next(r for r in plan.regions if r.id == selected["primary_region"])
            else:
                region = house_ocr_witness_region(
                    plan, selected["targeted_row"], block_index=selected["field_block_index"]
                )
            if "input_file" in selected:
                # Manual review binds this crop's exact model-input bytes, which a
                # replay re-encoder need not reproduce; the retained file supplies them.
                body = checked(selected["input_file"], selected["input_sha256"])
                region = replace(region, raster=replace(region.raster, data=body))
            assert pixels_sha256(region.raster.data) == selected["input_pixels_sha256"]
            view = HouseOcrView(region, recognition(checked(selected["reading_file"], selected["reading_file_sha256"])))
            views.append(view)
        manual = spec["manual_transcriptions"]
        result[spec["id"]] = (
            plan,
            tuple(views),
            manual,
            read_house_disbursements_ocr(plan, tuple(views), manual_transcriptions=manual),
        )
    return result


def source_order(result):
    return sorted(result["associations"], key=lambda r: r["source_row_union_box"][1])


def expected_money(case_id):
    if case_id == "q1-part1":
        raw = read("house-2008q1-page13-manual-assertions-v2.json")
        rows = list(raw["summary_rows"])
        for category in ("OTHER SERVICES", "SUPPLIES AND MATERIALS", "EQUIPMENT"):
            rows.extend(r for r in raw["detail_rows"] if r["category_literal"] == category)
            rows.extend(r for r in raw["category_totals"] if r["description_literal"] == category + " TOTALS")
    elif case_id == "q1-part3":
        rows = [
            {"quarterly_amount": r["amount"]} for r in read("house-2008q1-part3-page13-money-assertions.json")["rows"]
        ]
    elif case_id == "q2-part1":
        raw = read("house-2008q2-part1-page13-manual-oracle-v2.json")
        rows = [*raw["summary_rows"], *raw["details"], raw["detail_total"]]
    else:
        rows = read("house-2008q3-addendum-page7-manual-oracle.json")["rows"]
    return [
        tuple(Decimal(row[k]) for k in ("ytd_amount", "quarterly_amount") if row.get(k) is not None) for row in rows
    ]


@pytest.mark.parametrize("case_id", ("q1-part1", "q1-part3", "q2-part1", "q3-addendum"))
def test_every_raw_money_occurrence_has_its_own_source_row_and_column(cases, case_id):
    plan, _, _, result = cases[case_id]
    actual = [
        tuple(Decimal(m["model_decimal_literal"].replace(",", "")) for m in row["money_cells"])
        for row in source_order(result)
    ]
    assert actual == expected_money(case_id)
    assert len({row["source_row_id"] for row in result["associations"]}) == len(plan.rows)
    assert result["unmatched_source_financial_rows"] == []
    assert result["multiply_associated_source_rows"] == []
    for row in result["associations"]:
        assert row["model"]["model_box"] is None
        for money in row["money_cells"]:
            original = plan.geometry.blocks[money["measured_observation_index"] - 1]
            assert money["measured_box"] == [original.box.x0, original.box.y0, original.box.x1, original.box.y1]
            assert money["measured_raw_text"] == original.text
            assert money["model_geometry"] is None


def test_automatic_regions_retain_complete_measured_rows_and_admitted_capacity(cases):
    for plan, _, _, _ in cases.values():
        selected = [key for region in plan.regions for key in region.row_ids]
        assert sorted(selected) == sorted(row["id"] for row in plan.rows)
        assert len(selected) == len(set(selected))
        assert all(r.raster.width * r.raster.height <= DEFAULT_MAX_REGION_PIXELS for r in plan.regions)
        assert sorted(w["index"] for line in plan.lines for w in line["blocks"]) == list(
            range(1, len(plan.geometry.blocks) + 1)
        )
    assert [r.id for r in cases["q1-part3"][0].regions] == ["full"]


def test_identical_payments_require_distinct_positioned_witnesses(cases):
    plan, views, _, result = cases["q1-part3"]
    before = read_house_disbursements_ocr(plan, views[:1])
    assert {r["id"] for r in before["unmatched_source_financial_rows"]} == {"line-39", "line-40"}
    assert all(r["reason"] == "ambiguous_rows" for r in before["unmatched_model_financial_lines"])
    pair = [r for r in result["associations"] if r["source_row_id"] in {"line-39", "line-40"}]
    assert len(pair) == 2 and pair[0]["source_row_union_box"] != pair[1]["source_row_union_box"]
    assert (
        pair[0]["literal_fields"]
        == pair[1]["literal_fields"]
        == {
            "posting_date_literal": "01-23",
            "data_source_literal": "C1",
            "voucher_literal": "NW200801803",
            "payee_literal": "DO",
            "service_start_literal": "12/31/07",
            "service_end_literal": "12/31/07",
            "description_literal": "BOTTLED WATER",
        }
    )
    assert sum(Decimal(row["money_cells"][0]["model_decimal_literal"]) for row in pair) == Decimal("4.00")
    assert len({row["model"]["evidence"]["input_sha256"] for row in pair}) == 2
    # Earlier full-page ambiguity stays visible beside the selected witnesses.
    assert len(result["unmatched_model_financial_lines"]) == 2


def test_manual_name_transcription_never_changes_the_model_accuracy_record(cases):
    _, _, _, result = cases["q1-part1"]
    row = next(r for r in result["associations"] if r["source_row_id"] == "line-34")
    assert row["model"]["parsed"]["fields"]["payee_literal"] == "KIMBALL INT L MARKETING"
    assert row["literal_fields"]["payee_literal"] == "KIMBALL INT'L MARKETING"
    (repair,) = row["manual_transcriptions"]
    assert repair["method"] == "manual_review"
    assert repair["original_ocr_text"] == repair["before"] == "KIMBALL INT L MARKETING"
    assert result["manual_transcription_count"] == 1


@pytest.mark.parametrize(
    "field,value",
    (
        ("source_sha256", "sha256:" + "0" * 64),
        ("source_page", 14),
        ("image_sha256", "sha256:" + "0" * 64),
        ("crop_sha256", "sha256:" + "0" * 64),
        ("model_response_sha256", "sha256:" + "0" * 64),
        ("original_ocr_text", "corrected silently"),
        ("before", "different payee"),
        ("method", "automatic"),
        ("independent_review_sha256", "missing-review"),
    ),
)
def test_manual_transcription_refuses_unbound_evidence(cases, field, value):
    plan, views, manual, _ = cases["q1-part1"]
    bad = copy.deepcopy(manual)
    bad[0][field] = value
    with pytest.raises(ValueError):
        read_house_disbursements_ocr(plan, views, manual_transcriptions=bad)


def test_office_scope_and_missing_continuation_context_remain_explicit(cases):
    _, _, _, addendum = cases["q3-addendum"]
    rows = source_order(addendum)
    assert rows[4]["context"]["row_scope"] == "office"
    assert rows[4]["context"]["program_heading"] is None
    assert rows[4]["context"]["nearest_program_heading"]["literal"] == "MODULAR FURNITURE"
    assert all(row["source_kind"] == "summary" for row in rows)
    assert sum(m["model_decimal_literal"] == "0.00" for row in rows for m in row["money_cells"]) == 2
    _, _, _, continuation = cases["q1-part3"]
    assert continuation["issues"] == ["source_amount_column_header_unread"]
    assert all(row["context"]["office_heading"] is None for row in continuation["associations"])
    assert all(
        m["source_role"] == "unqualified_amount" for row in continuation["associations"] for m in row["money_cells"]
    )


def test_equipment_heading_corrects_its_complete_source_block_without_rewriting_ocr(cases):
    plan, _, _, result = cases["q1-part1"]
    expected_rows = {f"line-{number}" for number in range(34, 47)}
    corrected = []
    for row in result["associations"]:
        category = row["context"]["category_heading"]
        if row["source_row_id"] not in expected_rows:
            assert not category or "model_heading_witnesses" not in category
            continue
        corrected.append(row)
        assert category["literal"] == "EQUIPMENT"
        assert category["observed_literal"] == plan.geometry.blocks[106].text == "EOUIPMENT"
        assert category["block_index"] == 107
        assert len(category["model_heading_witnesses"]) == 1
        witness = category["model_heading_witnesses"][0]
        assert (witness["view_id"], witness["raw_text"], witness["model_box"]) == ("band-04", "EQUIPMENT", None)
    assert {row["source_row_id"] for row in corrected} == expected_rows
    assert sum(
        Decimal(m["model_decimal_literal"].replace(",", "")) for row in corrected for m in row["money_cells"]
    ) == Decimal("45684.51")


def changed_text(view, transform):
    raw = copy.deepcopy(view.reading.raw)
    response = raw["pages"][0]["predictions"]["vlm_response"]
    response["text"] = transform(response["text"])
    return replace(view, reading=replace(view.reading, raw=raw))


def accepted_rows(result):
    return {
        row["source_row_id"]: (row["literal_fields"], tuple(m["model_decimal_literal"] for m in row["money_cells"]))
        for row in result["associations"]
        if row["status"] == "uniquely_associated_reading"
    }


def test_model_line_order_never_assigns_rows(cases):
    plan, views, manual, original = cases["q1-part1"]
    reordered = tuple(
        changed_text(view, lambda text: "\n".join(reversed(text.splitlines())))
        if view.region.field_block_index is None
        else view
        for view in views
    )
    result = read_house_disbursements_ocr(plan, reordered, manual_transcriptions=manual)
    assert accepted_rows(result) == accepted_rows(original)
    assert {
        row["source_row_id"]: row["context"]["category_heading"]["literal"]
        for row in result["associations"]
        if row["context"]["category_heading"]
    } == {
        row["source_row_id"]: row["context"]["category_heading"]["literal"]
        for row in original["associations"]
        if row["context"]["category_heading"]
    }


@pytest.mark.parametrize("replacement", ["UNKNOWN HEADING", "EQUIPMENT\nEQUIPMENT"])
def test_missing_or_ambiguous_model_heading_does_not_carry_previous_category(cases, replacement):
    plan, views, manual, original = cases["q1-part1"]
    changed = tuple(
        changed_text(view, lambda text: text.replace("EQUIPMENT\n", replacement + "\n", 1))
        if view.region.id == "band-04"
        else view
        for view in views
    )
    result = read_house_disbursements_ocr(plan, changed, manual_transcriptions=manual)
    assert accepted_rows(result) == accepted_rows(original)
    affected = [row for row in result["associations"] if row["source_row_id"] in {f"line-{n}" for n in range(34, 47)}]
    assert len(affected) == 13
    assert all(row["context"]["category_heading"] is None for row in affected)
    assert all("source_category_context_unread" in row["context"]["issues"] for row in affected)


def test_sign_flip_cannot_silently_select_the_positive_sibling(cases):
    plan, views, _, _ = cases["q1-part3"]
    bad = (changed_text(views[0], lambda text: text.replace("-32.00", "32.00")), *views[1:])
    result = read_house_disbursements_ocr(plan, bad)
    assert "line-3" not in accepted_rows(result)
    assert result["multiply_associated_source_rows"]
    assert any(row["status"] == "refused_multiple_model_readings" for row in result["associations"])


def test_missing_model_region_leaves_source_rows_unread(cases):
    plan, views, _, _ = cases["q2-part1"]
    result = read_house_disbursements_ocr(plan, views[1:])
    assert {r["id"] for r in result["unmatched_source_financial_rows"]} == set(views[0].region.row_ids)


def test_wrong_row_crop_and_tampered_image_refuse(cases):
    plan, views, _, _ = cases["q1-part3"]
    target = views[-1]
    wrong = replace(target, region=replace(target.region, row_ids=("line-39",)))
    with pytest.raises(ValueError, match="omits"):
        read_house_disbursements_ocr(plan, (views[0], wrong))
    corrupt = replace(
        target, region=replace(target.region, raster=replace(target.region.raster, data=b"different bytes"))
    )
    with pytest.raises(ValueError, match="bytes"):
        read_house_disbursements_ocr(plan, (views[0], corrupt))


def test_crop_identity_is_its_pixels_not_one_encoder_s_bytes(cases):
    import io

    from PIL import Image

    plan, views, _, _ = cases["q1-part3"]
    target = views[-1]

    def encoded(change):
        with Image.open(io.BytesIO(target.region.raster.data)) as image:
            image = image.copy()
        change(image)
        out = io.BytesIO()
        image.save(out, format="PNG", compress_level=1)
        assert out.getvalue() != target.region.raster.data
        return replace(target, region=replace(target.region, raster=replace(target.region.raster, data=out.getvalue())))

    def unchanged(image):
        pass

    def one_pixel(image):
        image.putpixel((0, 0), tuple(255 - v for v in image.getpixel((0, 0))))

    assert read_house_disbursements_ocr(plan, (views[0], encoded(unchanged)))
    with pytest.raises(ValueError, match="bytes"):
        read_house_disbursements_ocr(plan, (views[0], encoded(one_pixel)))


def test_duplicate_view_ids_and_unknown_field_targets_refuse(cases):
    plan, views, _, _ = cases["q1-part1"]
    with pytest.raises(ValueError, match="identifiers"):
        read_house_disbursements_ocr(plan, (*views, views[0]))
    with pytest.raises(ValueError, match="belong"):
        house_ocr_witness_region(plan, "line-34", block_index=1)
    with pytest.raises(ValueError, match="Unknown"):
        house_ocr_witness_region(plan, "missing-row")


def test_unread_geometry_and_insufficient_capacity_are_not_empty_success(cases):
    plan, _, _, _ = cases["q1-part1"]
    with pytest.raises(ValueError, match="unread"):
        plan_house_disbursements_ocr(
            plan.image, Recognition("", {}, {}), source_sha256=plan.source_sha256, source_page=13
        )
    with pytest.raises(ValueError, match="Capacity|exceed"):
        plan_house_disbursements_ocr(
            plan.image, plan.geometry, source_sha256=plan.source_sha256, source_page=13, max_region_pixels=100
        )
