"""Literal blank/zero-score rows, exact rolls and source nomination references."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import ada
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in ada.PAGE_MEMBERS.items():
        for i in range(count):
            members.append(
                {
                    "record": {
                        "member_name_text": f"Synthetic {page}-{i}",
                        "state_text": "Vermont",
                        "party_text": "I",
                        "district_text": "AL" if page < 23 else None,
                        "score_text": "0%",
                        "results": dict.fromkeys((str(n) for n in range(1, 21)), "X"),
                    },
                    "evidence": {"physical_page": page},
                }
            )
    items = []
    for chamber, keys in ada.ITEM_KEYS.items():
        for k in keys:
            nomination = chamber == "Senate" and k == "132"
            items.append(
                {
                    "chamber": chamber,
                    "record": {
                        "publisher_item_key_text": k,
                        "title_text": f"Synthetic {chamber} {k}",
                        "item_kind_text": "Confirmation" if nomination else "Passage",
                        "item_date_text": "May 18, 2023",
                        "roll_number_text": k,
                        "bill_citation_text": None
                        if nomination or (chamber == "House" and k == "216")
                        else "H J Res 45",
                        "amendment_citation_text": None,
                        "references": [
                            {
                                "citation_text": "Synthetic Nominee" if nomination else "H J Res 45",
                                "kind": "nomination" if nomination else "bill",
                            }
                        ],
                        "publisher_position_text": "Y",
                        "methodology_text": "Synthetic publisher narrative",
                        "source_pages": [23 if chamber == "Senate" else 3],
                    },
                    "evidence": {"physical_page": 23 if chamber == "Senate" else 3},
                }
            )
    return {
        "format_version": "ada-qualified-source-facts/1",
        "source_sha256": ada.SOURCE_SHA256,
        "source_page_count": 31,
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {
                    "methodology_text": "Synthetic missed-vote penalty",
                    "legend": [{"value_text": "?", "meaning_text": "Did Not Vote"}],
                },
                "evidence": {"physical_page": 2},
            }
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF-1.7 synthetic ADA\n%%EOF"
    monkeypatch.setattr(ada, "SOURCE_SHA256", sha256(source).hexdigest())
    data["source_sha256"] = ada.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(ada, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    return ada.ADAReader(asset, retain).acquire_scorecard(ada.EDITION, context), context, retained, asset, retain


def test_blank_zero_source_rows_and_action_symbols_remain_literal(monkeypatch):
    data = facts()
    data["members"][0]["record"]["district_text"] = None
    data["members"][0]["record"]["results"] = dict.fromkeys((str(n) for n in range(1, 21)), "")
    data["members"][1]["record"]["results"]["1"] = "(-)"
    data["members"][1]["record"]["results"]["2"] = "(+)"
    result, *_ = acquire(monkeypatch, data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 547
    assert len(result.tables["scorecard_member_ratings"]) == 547
    assert len(result.tables["scorecard_items"]) == 40
    assert len(result.tables["scorecard_member_item_results"]) == 10940
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"X", "", "(-)", "(+)"}
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"0%"}
    assert all(r["value_number"] == "0" for r in result.tables["scorecard_member_ratings"])
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert all(r["congress_text"] is None and r["session_text"] is None for r in result.tables["scorecard_items"])
    assert {r["roll_number_text"] for r in result.tables["scorecard_items"]} == set(
        ada.ITEM_KEYS["House"] + ada.ITEM_KEYS["Senate"]
    )


def test_nomination_is_not_a_bill_and_repeated_bill_actions_remain_distinct(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    nomination = next(r for r in result.tables["scorecard_items"] if r["item_id"] == "Senate:132")
    reference = json.loads(nomination["references_json"])[0]
    assert reference["kind"] == "nomination"
    assert "bill_citation_text" not in reference
    assert nomination["bill_citation_text"] is None
    assert len({r["item_id"] for r in result.tables["scorecard_items"]}) == 40


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "duplicate",
        "missing_item",
        "fake_roll",
        "chosen_rule_bill",
        "missing_district_with_action",
        "raw_glyph",
        "missing_method",
    ],
)
def test_incomplete_or_invented_facts_refuse(mutation):
    data = facts()
    if mutation == "missing":
        data["members"].pop()
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "missing_item":
        data["items"].pop()
    elif mutation == "fake_roll":
        data["items"][0]["record"]["roll_number_text"] = "99"
    elif mutation == "chosen_rule_bill":
        next(
            e["record"]
            for e in data["items"]
            if e["chamber"] == "House" and e["record"]["publisher_item_key_text"] == "216"
        )["bill_citation_text"] = "HR 2494"
    elif mutation == "missing_district_with_action":
        data["members"][0]["record"]["district_text"] = None
    elif mutation == "raw_glyph":
        data["members"][0]["record"]["results"]["1"] = "?"
    else:
        data["methodology"].pop()
    with pytest.raises(ScorecardSourceError, match="complete qualified edition shape"):
        ada._facts(data)


def test_changed_pins_refuse_before_retention(monkeypatch):
    _, context, retained, asset, retain = acquire(monkeypatch, facts())
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        ada.ADAReader(asset + b" ", retain).acquire_scorecard(ada.EDITION, context)
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", b"changed")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        ada.ADAReader(asset, retain).acquire_scorecard(ada.EDITION, context)
    assert retained == [asset]
