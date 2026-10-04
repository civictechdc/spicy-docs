"""ARA preserves surname identities, source legends, and exact amendment occurrences."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import ara
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in ara.PAGE_MEMBERS.items():
        for i in range(count):
            members.append(
                {
                    "record": {
                        "member_name_text": f"Surname {page}-{i}",
                        "state_text": "Alabama",
                        "party_text": "R",
                        "district_text": None if page < 6 else "AL",
                        "annual_score_text": "89",
                        "lifetime_score_text": "12",
                        "results": dict.fromkeys(ara.ITEM_KEYS, "?"),
                    },
                    "evidence": {"physical_page": page},
                }
            )
    return {
        "format_version": "ara-qualified-source-facts/1",
        "source_sha256": ara.SOURCE_SHA256,
        "source_page_count": 12,
        "members": members,
        "items": [
            {
                "chamber": c,
                "record": {
                    "publisher_item_key_text": k,
                    "title_text": f"Synthetic {c} {k}",
                    "item_kind_text": "Motion to invoke cloture",
                    "item_date_text": "July 1, 2025",
                    "roll_number_text": k,
                    "bill_citation_text": "H.R. 1",
                    "amendment_citation_text": "S. Amdt. 2435 to S. Amdt. 2360",
                    "publisher_position_text": "A YES vote is the pro-retiree vote.",
                    "source_pages": [3, 4],
                },
                "evidence": {"physical_page": 4},
            }
            for c in ("Senate", "House")
            for k in ara.ITEM_KEYS
        ],
        "methodology": [
            {
                "record": {
                    "methodology_text": "Alliance Position N N N N N N N N N N % %",
                    "legend": [{"value_text": "?", "meaning_text": "Did Not Vote"}],
                },
                "evidence": {"physical_page": p},
            }
            for p in (2, 12)
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF-1.7 synthetic ARA\n%%EOF"
    monkeypatch.setattr(ara, "SOURCE_SHA256", sha256(source).hexdigest())
    data["source_sha256"] = ara.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(ara, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    result = ara.ARAReader(asset, retain).acquire_scorecard(ara.EDITION, context)
    return result, context, retained, asset, retain


def test_complete_report_keeps_native_actions_scores_and_conflicting_source_header(monkeypatch):
    data = facts()
    data["members"][0]["record"]["results"]["1"] = "O"
    data["members"][1]["record"]["results"]["1"] = "P"
    data["items"][1]["record"]["bill_citation_text"] = "PN 11-22"
    result, *_ = acquire(monkeypatch, data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 535
    assert len(result.tables["scorecard_member_ratings"]) == 1070
    assert len(result.tables["scorecard_member_item_results"]) == 5350
    assert len(result.tables["scorecard_metric_items"]) == 20
    assert {r["metric_id"].split(":")[-1] for r in result.tables["scorecard_metric_items"]} == {"annual"}
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"?", "O", "P"}
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"89", "12"}
    assert all(r["member_name"].startswith("Surname ") for r in result.tables["scorecard_members"])
    assert "Alliance Position N N" in result.tables["scorecard_methodologies"][-1]["methodology_text"]
    assert all(
        r["publisher_position_text"] == "A YES vote is the pro-retiree vote." for r in result.tables["scorecard_items"]
    )
    references = json.loads(result.tables["scorecard_items"][0]["references_json"])
    assert [r["citation_text"] for r in references] == ["H.R. 1", "S. Amdt. 2435", "S. Amdt. 2360"]
    assert result.tables["scorecard_items"][0]["amendment_citation_text"] == "S. Amdt. 2435 to S. Amdt. 2360"
    assert result.tables["scorecard_items"][1]["bill_citation_text"] is None
    assert json.loads(result.tables["scorecard_items"][1]["references_json"])[0]["kind"] == "nomination"


@pytest.mark.parametrize(
    "mutation",
    ["missing", "duplicate", "wrong_page", "missing_item", "missing_roll", "raw_glyph", "score", "missing_header"],
)
def test_changed_or_incomplete_source_shape_refuses(mutation):
    data = facts()
    if mutation == "missing":
        data["members"].pop()
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "wrong_page":
        data["members"][0]["evidence"]["physical_page"] = 7
    elif mutation == "missing_item":
        data["items"].pop()
    elif mutation == "missing_roll":
        data["items"][0]["record"]["roll_number_text"] = None
    elif mutation == "raw_glyph":
        data["members"][0]["record"]["results"]["1"] = "7"
    elif mutation == "score":
        data["members"][0]["record"]["annual_score_text"] = "101"
    else:
        data["methodology"].pop()
    with pytest.raises(ScorecardSourceError, match="complete qualified edition shape"):
        ara._facts(data)


def test_source_and_asset_pins_precede_private_retention(monkeypatch):
    _, context, retained, asset, retain = acquire(monkeypatch, facts())
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        ara.ARAReader(asset + b" ", retain).acquire_scorecard(ara.EDITION, context)
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", b"changed")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        ara.ARAReader(asset, retain).acquire_scorecard(ara.EDITION, context)
    with pytest.raises(ScorecardSourceError, match="requalification"):
        ara.list_scorecards(context)
    assert retained == [asset]
