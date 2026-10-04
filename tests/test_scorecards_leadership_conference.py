"""Published scores and roll descriptions do not imply a public member-vote ledger."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import leadership_conference as lc
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in lc.PAGE_MEMBERS.items():
        for i in range(count):
            members.append(
                {
                    "record": {
                        "first_name_text": "First",
                        "last_name_text": f"Last{page}-{i}*",
                        "state_text": "TEXAS",
                        "party_text": "R",
                        "district_text": "26" if page < 45 else "2",
                        "score_text": "0%",
                    },
                    "evidence": {"physical_page": page},
                }
            )
    items = []
    for page, count in lc.PAGE_ITEMS.items():
        for i in range(count):
            items.append(
                {
                    "chamber": "House" if page < 14 else "Senate",
                    "record": {
                        "publisher_item_key_text": None,
                        "title_text": f"Synthetic item {page}-{i}",
                        "item_kind_text": "procedural",
                        "item_date_text": "February 9, 2023",
                        "roll_number_text": str(page * 10 + i),
                        "bill_citation_text": "H.R. 1",
                        "amendment_citation_text": None,
                        "publisher_position_text": "NO IS THE PRO-CIVIL RIGHTS VOTE.",
                        "source_pages": [page],
                    },
                    "evidence": {"physical_page": page},
                }
            )
    return {
        "format_version": "leadership_conference-qualified-source-facts/1",
        "source_sha256": lc.SOURCE_SHA256,
        "source_page_count": 51,
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {
                    "methodology_text": "Supplementary charts are available upon request; present and missed votes excluded.",
                    "legend": [{"value_text": "*", "meaning_text": "Former member"}],
                },
                "evidence": {"physical_page": 3},
            }
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF-1.7 synthetic Leadership Conference\n%%EOF"
    monkeypatch.setattr(lc, "SOURCE_SHA256", sha256(source).hexdigest())
    data["source_sha256"] = lc.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(lc, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    result = lc.LeadershipConferenceReader(asset, retain).acquire_scorecard(lc.EDITION, context)
    return result, context, retained, asset, retain


def test_published_report_preserves_source_district_labels_and_separate_rolls(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 545
    assert len(result.tables["scorecard_member_ratings"]) == 545
    assert len(result.tables["scorecard_items"]) == 60
    assert result.tables["scorecard_member_item_results"] == []
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"0%"}
    assert all(r["district"] == "26" for r in result.tables["scorecard_members"] if r["chamber_text"] == "House")
    assert all(r["district"] == "2" for r in result.tables["scorecard_members"] if r["chamber_text"] == "Senate")
    assert all(r["member_name"].endswith("*") for r in result.tables["scorecard_members"])
    assert all(r["session_text"] is None for r in result.tables["scorecard_items"])
    assert len({r["item_id"] for r in result.tables["scorecard_items"]}) == 60
    assert "available upon request" in result.tables["scorecard_methodologies"][0]["methodology_text"]


def test_item_id_survives_source_observation_order(monkeypatch):
    data = facts()
    original, *_ = acquire(monkeypatch, deepcopy(data))
    data["items"].reverse()
    reordered, *_ = acquire(monkeypatch, data)
    assert {r["item_id"] for r in original.tables["scorecard_items"]} == {
        r["item_id"] for r in reordered.tables["scorecard_items"]
    }


@pytest.mark.parametrize(
    "mutation",
    ["missing", "duplicate", "wrong_page", "missing_item", "duplicate_roll", "roll", "score", "no_disclosure"],
)
def test_changed_or_incomplete_report_refuses(mutation):
    data = facts()
    if mutation == "missing":
        data["members"].pop()
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "wrong_page":
        data["members"][0]["evidence"]["physical_page"] = 46
    elif mutation == "missing_item":
        data["items"].pop()
    elif mutation == "duplicate_roll":
        data["items"][1] = deepcopy(data["items"][0])
    elif mutation == "roll":
        data["items"][0]["record"]["roll_number_text"] = None
    elif mutation == "score":
        data["members"][0]["record"]["score_text"] = "101%"
    else:
        data["methodology"][0]["record"]["methodology_text"] = "No disclosed ledger access."
    with pytest.raises(ScorecardSourceError, match="complete qualified edition shape"):
        lc._facts(data)


def test_changed_source_or_asset_refuses_before_retention(monkeypatch):
    _, context, retained, asset, retain = acquire(monkeypatch, facts())
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        lc.LeadershipConferenceReader(asset + b" ", retain).acquire_scorecard(lc.EDITION, context)
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", b"changed")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        lc.LeadershipConferenceReader(asset, retain).acquire_scorecard(lc.EDITION, context)
    with pytest.raises(ScorecardSourceError, match="requalification"):
        lc.list_scorecards(context)
    assert retained == [asset]
