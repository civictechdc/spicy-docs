"""HRC source facts are keyed records; image geometry stays in private evidence."""

from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator, ValidationError

from spicy_docs.sources.scorecards.hrc_outcomes import (
    HOUSE_ITEMS,
    RATING_PERIODS,
    SENATE_ITEMS,
    outcome_prompt,
    outcome_schema,
    validate_outcome,
)


def _senate():
    return {
        "uncertainties": [],
        "notes": [{"marker_text": str(number), "text": f"Synthetic note {number}"} for number in range(1, 8)],
        "scoring_notes": [],
        "result_definitions": [{"result_text": "⊗", "meaning_text": "Did not vote"}],
        "members": [
            {
                "member_name_text": f"Example {number}",
                "party_text": "(I)",
                "state_text": "SYNTHETIC",
                "district_text": None,
                "footnote_markers": [],
                "ratings": [
                    {"period_text": period, "value_text": value}
                    for period, value in zip(RATING_PERIODS, ["100", "100^", "N/A"], strict=True)
                ],
                "item_results": [{"item_key": key, "result_text": "⊗" if key == "I" else "●"} for key in SENATE_ITEMS],
            }
            for number in range(20)
        ],
    }


def test_schemas_describe_records_without_visual_geometry():
    for number in range(1, 28):
        schema = outcome_schema(number)
        Draft202012Validator.check_schema(schema)
        assert "source facts" in outcome_prompt(number)
        for unwanted in (
            "panel",
            "visible_score_headers",
            "row_ordinal",
            "row_center_y",
            "score_values",
            "action_values",
        ):
            assert unwanted not in str(schema)
    with pytest.raises(ValueError):
        outcome_schema(28)


def test_rating_and_item_order_does_not_change_meaning():
    result = _senate()
    result["members"].reverse()
    for member in result["members"]:
        member["ratings"].reverse()
        member["item_results"].reverse()
    original = deepcopy(result)
    validate_outcome(6, result)
    assert result == original


@pytest.mark.parametrize("field", ["ratings", "item_results"])
def test_missing_or_repeated_source_key_refuses(field):
    result = _senate()
    result["members"][0][field].pop()
    with pytest.raises(ValueError, match="source keys"):
        validate_outcome(6, result)
    result = _senate()
    result["members"][0][field][1] = deepcopy(result["members"][0][field][0])
    with pytest.raises(ValueError, match="source keys"):
        validate_outcome(6, result)


@pytest.mark.parametrize("value", [None, "", "yes", "×"])
def test_unreadable_or_substituted_result_refuses(value):
    result = _senate()
    result["members"][0]["item_results"][8]["result_text"] = value
    with pytest.raises(ValueError, match="item result"):
        validate_outcome(6, result)


@pytest.mark.parametrize("count", [0, 19, 21])
def test_member_coverage_is_checked_after_generation(count):
    result = _senate()
    result["members"] = (result["members"] * 2)[:count]
    with pytest.raises(ValueError, match="member count"):
        validate_outcome(6, result)


def test_crop_scope_does_not_invent_endnotes_or_claim_whole_page():
    result = _senate()
    result["notes"] = []
    validate_outcome(6, result, member_grid_only=True)
    with pytest.raises(ValueError, match="seven source endnotes"):
        validate_outcome(6, result)


def test_uncertainty_and_party_literal_loss_refuse():
    result = _senate()
    result["uncertainties"] = ["Cannot read one mark"]
    with pytest.raises(ValueError, match="uncertainty"):
        validate_outcome(6, result)
    result = _senate()
    result["members"][0]["party_text"] = "I"
    with pytest.raises(ValueError, match="identity"):
        validate_outcome(6, result)


def test_house_results_are_keyed_without_geometry_or_invented_state():
    result = _senate()
    result["notes"] = []
    result["members"] = [deepcopy(result["members"][0]) for _ in range(26)]
    for number, member in enumerate(result["members"]):
        member.update(member_name_text=f"Example {number}", district_text=str(number + 1), state_text=None)
        member["item_results"] = [{"item_key": key, "result_text": "○"} for key in HOUSE_ITEMS]
    validate_outcome(10, result)
    assert result["members"][0]["state_text"] is None


def test_unknown_fields_and_duplicate_identities_refuse():
    result = _senate()
    result["members"][0]["official_bioguide"] = "not-a-source-field"
    with pytest.raises(ValidationError):
        validate_outcome(6, result)
    result = _senate()
    result["members"][1] = deepcopy(result["members"][0])
    with pytest.raises(ValueError, match="repeats"):
        validate_outcome(6, result)
