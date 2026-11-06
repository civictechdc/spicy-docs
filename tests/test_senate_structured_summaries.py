"""Actual retained observations against the independently read source cells."""

import copy
import gzip
import hashlib
import json
from pathlib import Path

import pytest

from spicy_docs.extraction import Box, ExtractionError, Raster
from spicy_docs.extraction.gemini import Gemini, read_structured_response
from spicy_docs.reading.senate_disbursement_summaries import (
    read_senate_summary_observation,
    validate_senate_structured_summary,
)

FIXTURES = Path(__file__).parent / "fixtures/senate_structured_summaries"
CASES = json.loads((FIXTURES / "provenance.json").read_text())["cases"]
ROLES = {"opening": "funds_available", "closing": "unexpended_balance"}


def inputs(case):
    return (
        gzip.decompress((FIXTURES / case["result_file"]).read_bytes()),
        Raster((FIXTURES / case["image_file"]).read_bytes(), case["image_width"], case["image_height"]),
        copy.deepcopy(case["qualification"]),
    )


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_every_independently_read_cell_and_account_occurrence(case):
    data, image, qualification = inputs(case)
    page = read_senate_summary_observation(data, image, qualification=qualification)
    validate_senate_structured_summary(page)
    expected = case["expected"]
    assert page["printed_page"] == expected["printed_page"]
    assert len(page["records"]) == len(expected["rows"])
    for actual, source in zip(page["records"], expected["rows"], strict=True):
        assert actual["appropriation_title"] == source["appropriation_title_literal"]
        assert actual["appropriation_number"] == source["account_literal"]
        assert actual["funding_year_literal"] == source["funding_literal"]
        assert actual["period_start"] == expected["period_start"]
        assert actual["period_end"] == expected["period_end"]
        assert len(actual["values"]) == len(source["cells"]) == 7
        for cell in source["cells"]:
            role = ROLES.get(cell["role"], cell["role"])
            assert actual["values"][role] == cell["value"]
            assert actual["raw_fields"][role] == ("" if cell["state"] == "visually_blank" else cell["literal"])
    assert "words" not in page and "text" not in page
    assert page["structured_provenance"]["geometry"] is None
    for grid in page["grids"]:
        assert grid["observation"]["bbox"] is None
        assert all(box is None for row in grid["observation"]["cell_boxes"] for box in row)
    # The model supplied no context strings on these two actual observations.
    if case["id"] in {"senate-2016-04-01-pdf-full", "senate-2018-10-01-pdf-full"}:
        assert all(row["source_origin"]["context_literal"] == "" for row in page["records"])


@pytest.mark.parametrize("mutation", ["sign", "blank_to_zero", "drop", "duplicate", "wrong_account", "box", "position"])
def test_actual_page_copy_mutations_refuse(mutation):
    data, image, q = inputs(CASES[0])
    page = read_senate_summary_observation(data, image, qualification=q)
    if mutation == "sign":
        page["records"][0]["values"]["rescissions_withdrawals"] = "206040.98"
    elif mutation == "blank_to_zero":
        page["records"][0]["values"]["revolving_fund_receipts"] = "0.00"
    elif mutation == "drop":
        page["records"].pop()
    elif mutation == "duplicate":
        page["records"].append(copy.deepcopy(page["records"][-1]))
    elif mutation == "wrong_account":
        page["records"][0]["appropriation_number"] = "0126"
    elif mutation == "box":
        page["grids"][0]["observation"]["bbox"] = {"x0": 0, "y0": 0, "x1": 1, "y1": 1}
    else:
        page["records"][1]["source_origin"]["cells"]["funds_available"]["row"] = 1
    with pytest.raises(ValueError):
        validate_senate_structured_summary(page)


def changed_observation(change):
    data, image, q = inputs(CASES[0])
    result = json.loads(data)
    observation = result["observations"][0]
    outcome = observation["raw"]["outcome"]
    change(outcome)
    text = json.dumps(outcome)
    observation["text"] = text
    observation["raw"]["calls"][0]["response"]["candidates"][0]["content"]["parts"] = [{"text": text}]
    data = json.dumps(result).encode()
    # Synthetic validation challenge, not a new independent qualification.
    q["result"] = {"sha256": "sha256:" + hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    return data, image, q


@pytest.mark.parametrize(
    "mutation", ["null", "missing", "extra", "invalid", "context", "columns", "group", "uncertain"]
)
def test_schema_valid_but_unread_or_ambiguous_content_refuses(mutation):
    def change(outcome):
        row = outcome["tables"][0]["rows"][1]
        if mutation == "null":
            row["cells"][2] = None
        elif mutation == "missing":
            row["cells"].pop()
        elif mutation == "extra":
            row["cells"].append("0.00")
        elif mutation == "invalid":
            row["cells"][2] = "206,04.98"
        elif mutation == "context":
            row["context"] = "WRONG ACCOUNT"
        elif mutation == "columns":
            outcome["tables"][0]["columns"][2] = "NET EXPENDITURES"
        elif mutation == "group":
            outcome["tables"][0]["columns"] = [
                label.removeprefix("FUNDING ADJUSTMENTS ") for label in outcome["tables"][0]["columns"]
            ]
        else:
            outcome["uncertainties"] = ["Unclear last digit"]

    data, image, q = changed_observation(change)
    with pytest.raises(ValueError):
        read_senate_summary_observation(data, image, qualification=q)


@pytest.mark.parametrize("context", ["MISCELLANEOUS ITEMS", "", "2016"])
def test_shifted_account_placement_requires_its_own_explicit_title(context):
    def move_heading(outcome):
        row = outcome["tables"][0]["rows"][0]
        row["cells"][0], row["cells"][1] = row["cells"][1], ""
        row["context"] = context

    data, image, q = changed_observation(move_heading)
    if context != "MISCELLANEOUS ITEMS":
        with pytest.raises(ValueError):
            read_senate_summary_observation(data, image, qualification=q)
        return
    page = read_senate_summary_observation(data, image, qualification=q)
    row = page["records"][0]
    assert (row["appropriation_number"], row["appropriation_title"]) == ("0123", context)
    assert (
        row["source_origin"]["account_heading_origin"]["normalization"] == "account_in_title_cell_with_explicit_context"
    )
    assert page["structured_observation"]["tables"][0]["rows"][0]["cells"][:2] == ["0123", ""]
    validate_senate_structured_summary(page)


@pytest.mark.parametrize("mutation", ["qualification", "input", "original", "count"])
def test_unqualified_or_misbound_observation_refuses(mutation):
    data, image, q = inputs(CASES[0])
    if mutation == "qualification":
        q["status"] = "observed_unqualified"
    elif mutation == "input":
        image = Raster(image.data + b"changed", image.width, image.height, Box())
    elif mutation == "original":
        q["source_sha256"] = "sha256:" + "0" * 64
    else:
        q["counts"]["blanks"] += 1
    with pytest.raises(ValueError):
        read_senate_summary_observation(data, image, qualification=q)


@pytest.mark.parametrize("mutation", ["before", "image", "result", "review", "money", "status"])
def test_actual_manual_correction_binding_refuses_changed_evidence(mutation):
    case = next(case for case in CASES if case["id"] == "senate-2021-04-01-pdf-full-p13")
    data, image, q = inputs(case)
    rule = q["corrections"][0]
    if mutation == "before":
        rule["edits"][0]["before"] += "wrong"
    elif mutation == "image":
        rule["image_sha256"] = "sha256:" + "0" * 64
    elif mutation == "result":
        rule["result_sha256"] = "sha256:" + "0" * 64
    elif mutation == "review":
        rule["review_evidence"] = []
    elif mutation == "money":
        rule["edits"][0]["path"] = ["tables", 0, "rows", 14, "cells", 2]
    else:
        q["status"] = "accepted_observation"
    with pytest.raises(ValueError):
        read_senate_summary_observation(data, image, qualification=q)


def test_manual_source_correction_never_rewrites_model_literal_or_geometry():
    case = next(case for case in CASES if case["id"] == "senate-2021-04-01-pdf-full-p13")
    data, image, q = inputs(case)
    page = read_senate_summary_observation(data, image, qualification=q)
    assert page["status"] == "summary_read_with_reviewed_observation_corrections"
    assert page["structured_observation"]["tables"][0]["rows"][13]["context"].startswith("SENATORS'")
    assert page["normalized_observation"]["tables"][0]["rows"][13]["context"].startswith("SENATORS’")
    assert page["observation_corrections"] == q["corrections"]
    assert any(row["source_origin"].get("manual_correction_ids") for row in page["records"])
    validate_senate_structured_summary(page)
    page["observation_corrections"] = []
    with pytest.raises(ValueError):
        validate_senate_structured_summary(page)


@pytest.mark.parametrize("mutation", ["source_page", "printed_page", "status", "context", "geometry"])
def test_actual_page_metadata_cannot_outgrow_its_qualified_scope(mutation):
    data, image, q = inputs(CASES[0])
    page = read_senate_summary_observation(data, image, qualification=q)
    if mutation == "source_page":
        page["source_page"] += 1
    elif mutation == "printed_page":
        page["printed_page"] = "A-99"
    elif mutation == "status":
        page["status"] = "fully_normalized"
    elif mutation == "context":
        page["context"] = {"office": "Invented office"}
    else:
        page["page_bbox"] = [0, 0, 100, 100]
    with pytest.raises(ValueError):
        validate_senate_structured_summary(page)


@pytest.mark.parametrize("mutation", ["incomplete", "invalid_json", "wrong_shape", "duplicate_key", "valid"])
def test_retained_and_live_structured_response_validation_are_identical(mutation):
    data, image, _ = inputs(CASES[0])
    observation = json.loads(data)["observations"][0]
    response = observation["raw"]["calls"][0]["response"]
    config = observation["configuration"]
    if mutation == "incomplete":
        response["candidates"][0]["finishReason"] = "MAX_TOKENS"
    elif mutation != "valid":
        text = {"invalid_json": "{", "wrong_shape": "{}", "duplicate_key": '{"tables": [], "tables": []}'}[mutation]
        response["candidates"][0]["content"]["parts"] = [{"text": text}]

    class RetainedClient:
        def generate(self, model, body):
            assert model == config["model"]
            assert body == observation["raw"]["calls"][0]["request"]
            return response

    live = Gemini(
        RetainedClient(),
        model=config["model"],
        mode="structured",
        prompt=config["prompts"]["structured"],
        outcome_schema=config["outcome_schema"],
        generation=config["generation"],
    )
    if mutation == "valid":
        text, outcome = read_structured_response(response, config["outcome_schema"])
        recognition = live.recognize(image)
        assert (recognition.text, recognition.raw["outcome"]) == (text, outcome)
    else:
        with pytest.raises(ExtractionError) as retained_error:
            read_structured_response(response, config["outcome_schema"])
        with pytest.raises(ExtractionError) as live_error:
            live.recognize(image)
        assert str(retained_error.value) == str(live_error.value)
