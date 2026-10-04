"""AAUW's reviewed report requires complete member pages and source scoring shapes."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import aauw
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in aauw.PAGE_MEMBERS.items():
        chamber = "Senate" if page < 15 else "House"
        for i in range(count):
            members.append(
                {
                    "record": {
                        "member_name_text": f"Synthetic {page}-{i}",
                        "state_text": "HAWAI",
                        "party_text": "I",
                        "district_text": None if chamber == "Senate" else "AL",
                        "score_118_text": "100",
                        "score_117_text": "NA",
                        "score_116_text": "100 ¶",
                        "results": dict.fromkeys(aauw.ITEM_KEYS[chamber], "NV"),
                    },
                    "evidence": {"physical_page": page},
                }
            )
    items = []
    for literal, chamber in aauw.ITEM_CHAMBERS.items():
        for k in aauw.ITEM_KEYS[chamber]:
            items.append(
                {
                    "chamber": literal,
                    "record": {
                        "publisher_item_key_text": k,
                        "title_text": f"Synthetic {chamber} {k}",
                        "item_kind_text": "cloture vote" if k in ("D", "E") else "cosponsorship",
                        "item_date_text": None,
                        "roll_number_text": "99" if k in ("D", "E") else None,
                        "bill_citation_text": "H.R. 17",
                        "amendment_citation_text": None,
                        "publisher_position_text": "AAUW endorsed the measure.",
                        "source_pages": [5],
                    },
                    "evidence": {"physical_page": 5},
                }
            )
    return {
        "format_version": "aauw-qualified-source-facts/1",
        "source_sha256": aauw.SOURCE_SHA256,
        "source_page_count": 43,
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {"methodology_text": "Synthetic source method", "legend": []},
                "evidence": {"physical_page": p},
            }
            for p in (2, 8, 19, 42)
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF-1.7 synthetic AAUW\n%%EOF"
    monkeypatch.setattr(aauw, "SOURCE_SHA256", sha256(source).hexdigest())
    data["source_sha256"] = aauw.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(aauw, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    result = aauw.AAUWReader(asset, retain).acquire_scorecard(aauw.EDITION, context)
    return result, context, retained, asset, retain


def test_complete_report_keeps_historical_ratings_and_current_action_ledger(monkeypatch):
    data = facts()
    data["members"][0]["record"]["results"]["A"] = ""
    data["members"][1]["record"]["results"]["A"] = "I"
    result, *_ = acquire(monkeypatch, data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 549
    assert len(result.tables["scorecard_member_ratings"]) == 1647
    assert len(result.tables["scorecard_member_item_results"]) == 4291
    assert len(result.tables["scorecard_metric_items"]) == 15
    assert {r["metric_id"].split(":")[-1] for r in result.tables["scorecard_metric_items"]} == {"118"}
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"100", "N/A", "100 ¶"}
    assert all(r["value_number"] is None for r in result.tables["scorecard_member_ratings"] if r["value_text"] != "100")
    assert {r["state"] for r in result.tables["scorecard_members"]} == {"HAWAI"}
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"", "I", "NV"}
    assert all(
        r["roll_number_text"] is None
        for r in result.tables["scorecard_items"]
        if r["item_kind_text"] == "cosponsorship"
    )


@pytest.mark.parametrize(
    "mutation", ["missing", "duplicate", "wrong_page", "missing_item", "fake_roll", "raw_glyph", "missing_method"]
)
def test_incomplete_or_invented_facts_refuse(mutation):
    data = facts()
    if mutation == "missing":
        data["members"].pop()
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "wrong_page":
        data["members"][0]["evidence"]["physical_page"] = 19
    elif mutation == "missing_item":
        data["items"].pop()
    elif mutation == "fake_roll":
        data["items"][0]["record"]["roll_number_text"] = "7"
    elif mutation == "raw_glyph":
        data["members"][0]["record"]["results"]["A"] = "3"
    else:
        data["methodology"].pop()
    with pytest.raises(ScorecardSourceError, match="complete qualified edition shape"):
        aauw._facts(data)


def test_changed_source_or_asset_refuses_before_observation_retention(monkeypatch):
    _, context, retained, asset, retain = acquire(monkeypatch, facts())
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        aauw.AAUWReader(asset + b" ", retain).acquire_scorecard(aauw.EDITION, context)
    assert retained == [asset]
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", b"changed")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        aauw.AAUWReader(asset, retain).acquire_scorecard(aauw.EDITION, context)
    with pytest.raises(ScorecardSourceError, match="requalification"):
        aauw.list_scorecards(context)
    assert retained == [asset]
