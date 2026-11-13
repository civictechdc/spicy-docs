"""Bounded real first-page controls; full PDF qualification remains separate."""

import copy
import json
from pathlib import Path

import pytest

from spicy_docs.extraction.model import Raster
from spicy_docs.schemas.cbo_estimate_cards import CBO_ESTIMATE_CARD_SCHEMA, CBO_ESTIMATE_CARDS, card_row, validate_card
from spicy_docs.sources.cbo import CboSourceError
from spicy_docs.sources.cbo_pdf_cards import (
    PdfIdentity,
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
    with pytest.raises(CboSourceError, match="millions unit"):
        parse_pdf_card_text(text.replace("Millions of Dollars", "Billions of Dollars"), identity=identity("61232"))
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
