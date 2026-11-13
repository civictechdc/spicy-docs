"""Bounded real first-page controls; full PDF qualification remains separate."""

import copy
import json
from pathlib import Path

import pytest

from spicy_docs.extraction.model import Raster
from spicy_docs.schemas.cbo_estimate_cards import CBO_ESTIMATE_CARD_SCHEMA, CBO_ESTIMATE_CARDS
from spicy_docs.sources.cbo import CboSourceError, card_row, validate_card
from spicy_docs.sources.cbo_pdf_cards import (
    PdfIdentity,
    identity_from_page,
    parse_pdf_card_text,
    structured_card_observation,
    structured_pdf_reader,
)

FIXTURES = Path(__file__).parent / "fixtures/cbo/pdf"


def identity(pid):
    return PdfIdentity(
        pid, "https://www.cbo.gov/system/files/2025-02/hr649.pdf", "sha256:" + "1" * 64, "<urn:uuid:example>#payload"
    )


@pytest.mark.parametrize("pid", ["61232", "61369", "61611"])
def test_retained_first_pages_keep_three_windows_literals_and_thresholds(pid):
    card = parse_pdf_card_text((FIXTURES / f"{pid}-page1.txt").read_text(), identity=identity(pid))
    row = card_row(card, card_source="pdf-native")
    assert list(row) == list(CBO_ESTIMATE_CARD_SCHEMA["properties"]) == list(CBO_ESTIMATE_CARDS.columns)
    assert len(row["windows"]) == 3
    if pid == "61232":
        assert row["windows"][1]["spending_subject_to_appropriation_outlays_literal"] == "*"
        assert row["windows"][1]["spending_subject_to_appropriation_outlays_millions"] is None
        assert row["windows"][2]["spending_subject_to_appropriation_outlays_literal"] == "not estimated"
    else:
        assert row["answers"]["mandate_effect_private_sector"] == (
            "Yes, Over Threshold" if pid == "61369" else "Yes, Under Threshold"
        )


def test_unit_shape_and_invented_numeric_amount_refuse():
    text = (FIXTURES / "61232-page1.txt").read_text()
    with pytest.raises(CboSourceError, match="source unit"):
        parse_pdf_card_text(text.replace("Millions of Dollars", "Trillions of Dollars"), identity=identity("61232"))
    with pytest.raises(CboSourceError, match="identity"):
        parse_pdf_card_text(text, identity=None)
    row = card_row(parse_pdf_card_text(text, identity=identity("61232")))
    row["windows"][1]["spending_subject_to_appropriation_outlays_millions"] = 0
    with pytest.raises(ValueError, match="literal"):
        validate_card(row)


def test_existing_structured_interface_retains_schema_and_conversation():
    row = card_row(parse_pdf_card_text((FIXTURES / "61232-page1.txt").read_text(), identity=identity("61232")))

    class Client:
        def generate(self, model, body):
            assert body["generationConfig"]["responseJsonSchema"] == CBO_ESTIMATE_CARD_SCHEMA
            assert "untrusted source content" in body["contents"][0]["parts"][-1]["text"]
            return {
                "candidates": [
                    {"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": json.dumps(row)}]}}
                ]
            }

    recognizer = structured_pdf_reader(Client(), model="test-injected", identity=identity("61232"))
    result, observation = structured_card_observation(
        recognizer, Raster(b"test-image", 1, 1), identity=identity("61232")
    )
    assert result["card_source"] == "pdf-llm" and result["model_id"] == "test-injected"
    assert observation.raw["calls"][0]["request"] and observation.raw["calls"][0]["response"]
    assert observation.configuration["outcome_schema"] == CBO_ESTIMATE_CARD_SCHEMA
    changed = copy.deepcopy(result)
    changed["unreviewed"] = "fact"
    with pytest.raises(ValueError):
        validate_card(changed)


@pytest.mark.parametrize("pid", ["61241", "61486", "61538", "62486", "61381", "61707", "61554", "61419"])
def test_acquired_native_layouts_preserve_literals_units_unreviewed_values_and_context(pid):
    card = parse_pdf_card_text((FIXTURES / f"{pid}-page1.txt").read_text(), identity=identity(pid))
    row = card_row(card, card_source="pdf-native")
    assert len(row["windows"]) == 3 and row["reported_measures"] and row["notes"]
    if pid == "61241":
        assert row["source_unit"] == "billions-usd"
        assert row["windows"][2]["revenues_literal"] == "-4.5"
        assert row["windows"][2]["revenues_millions"] == -4500
        assert row["answers"]["increase_budget_deficits"] == "> $5 billion"
    if pid == "61486":
        assert row["windows"][0]["direct_spending_outlays_millions"] == -197000
        assert row["answers"]["pay_go"] == "n.a." and row["flags"]["pay_go"] is None
        assert "not applicable" in row["notes"][0]
    if pid == "61538":
        assert all(w["revenues_literal"] == "a" and w["revenues_millions"] is None for w in row["windows"])
        assert "no basis to estimate" in row["notes"][0]
    if pid == "62486":
        assert row["answers"]["increase_net_spending"] == "*"
        assert row["flags"]["increase_net_spending"] is None
    if pid == "61381":
        assert row["title"].startswith("Reconciliation Recommendations")
        assert all(w["spending_subject_to_appropriation_outlays_literal"] is None for w in row["windows"])
    if pid == "61707":
        assert row["windows"][2]["spending_subject_to_appropriation_outlays_literal"] == "Not estimated"
        assert row["windows"][2]["spending_subject_to_appropriation_outlays_millions"] is None
    if pid == "61554":
        assert row["title"].startswith("S. 1626")
        assert row["windows"][2]["spending_subject_to_appropriation_outlays_millions"] == 901
    if pid == "61419":
        assert "not reviewed" in row["notes"][0]
        assert row["windows"][2]["direct_spending_outlays_millions"] == 73458


def test_supporting_pdf_link_is_not_an_estimate_identity():
    from spicy_docs.sources.cbo import parse_cbo_estimate_card
    from tests.test_cbo_estimate_card import URL, page

    card = parse_cbo_estimate_card(
        page(extra='<a href="/system/files/2025-01/60044-2025-01-tef.pdf">Supporting baseline</a>'),
        publication_id="62720",
        archived_url=URL,
    )
    assert len(card.documents) == 2  # Every original explicit link stays available.
    assert card.estimate_documents == ("/system/files/2026-09/s4429.pdf",)
    pins = {"source_sha256": "sha256:" + "1" * 64, "source_locator": "<urn:uuid:example>#payload"}
    assert identity_from_page(card, pdf_url="https://www.cbo.gov/system/files/2026-09/s4429.pdf", **pins)
    with pytest.raises(CboSourceError, match="primary View Document"):
        identity_from_page(card, pdf_url="https://www.cbo.gov/system/files/2025-01/60044-2025-01-tef.pdf", **pins)
