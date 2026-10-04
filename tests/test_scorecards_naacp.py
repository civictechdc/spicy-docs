"""Named rendition completeness, independent grades and scanned-source limitations."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import naacp
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in naacp.PAGE_MEMBERS.items():
        for i in range(count):
            vp = page == 15 and i == count - 1
            members.append(
                {
                    "record": {
                        "member_name_text": "VICE PRESIDENT MIKE PENCE" if vp else f"Synthetic {page}-{i}",
                        "state_text": None if vp else "Source state",
                        "district_text": None if page < 16 else "01",
                        "party_text": None,
                        "score_text": None if vp else "94%",
                        "grade_text": None if vp else "A",
                        "notes_text": "*" if vp else "",
                    },
                    "evidence": {"physical_page": page},
                }
            )
    members[0]["record"].update(score_text="I", grade_text="I", notes_text="source partial tenure")
    members[1]["record"].update(score_text="S", grade_text="S")
    for entry in members[-2:]:
        entry["record"].update(score_text=None, grade_text="I", district_text=None)
    items = []
    for chamber, rolls in naacp.ROLLS.items():
        for i, roll in enumerate(rolls):
            items.append(
                {
                    "chamber": chamber,
                    "record": {
                        "publisher_item_key_text": str(i + 1),
                        "title_text": f"Synthetic {chamber} item {i + 1}",
                        "item_kind_text": "procedural action",
                        "item_date_text": f"February 7, {2017 if i < 18 else 2018}",
                        "roll_number_text": roll,
                        "bill_citation_text": "H.R. 3345",
                        "amendment_citation_text": None,
                        "references": [{"kind": "bill", "citation_text": "H.R. 3345"}],
                        "publisher_position_text": 'THE NAACP OPPOSED THE AMENDMENT AND URGED A "NO" VOTE.',
                        "methodology_text": "Synthetic source narrative",
                        "source_pages": [naacp.ITEM_PAGES[chamber][i]],
                    },
                    "evidence": {"physical_page": naacp.ITEM_PAGES[chamber][i]},
                }
            )
    return {
        "format_version": "naacp-qualified-ratings-items/1",
        "source_sha256": naacp.SOURCE_SHA256,
        "source_page_count": 34,
        "rendition": "published-ratings-and-narrative-items",
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {"methodology_text": "Synthetic grading scale and exclusions", "legend": []},
                "evidence": {"physical_page": 3},
            }
        ],
        "unsupported_shapes": [
            {"shape": "member-level action grid", "status": "pending qualification", "reason": "ambiguous glyphs"}
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF-1.7 synthetic scanned NAACP\n%%EOF"
    monkeypatch.setattr(naacp, "SOURCE_SHA256", sha256(source).hexdigest())
    data["source_sha256"] = naacp.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(naacp, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )
    return naacp.NAACPReader(asset, retain).acquire_scorecard(naacp.EDITION, context), context, retained, asset, retain


def test_complete_named_rendition_omits_unqualified_grid(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 556
    assert len(result.tables["scorecard_member_ratings"]) == 1108
    assert len(result.tables["scorecard_items"]) == 64
    assert len(result.tables["scorecard_metrics"]) == 4
    assert result.tables["scorecard_member_item_results"] == []
    assert all(r["scorecard_id"] == "naacp:115-final-ratings-items" for r in result.tables["scorecard_items"])
    assert all(r["session_text"] is None for r in result.tables["scorecard_items"])
    # The source repeats Senate roll54 across two years; publisher ordinal keeps both distinct.
    rolls = [
        r for r in result.tables["scorecard_items"] if r["chamber_text"] == "Senate" and r["roll_number_text"] == "54"
    ]
    assert {r["item_id"] for r in rolls} == {"Senate:1", "Senate:20"}
    assert {r["item_date_text"] for r in rolls} == {"February 7, 2017", "February 7, 2018"}


def test_incomplete_speaker_vp_and_blank_percent_remain_literal(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    ratings = result.tables["scorecard_member_ratings"]
    assert all(r["value_number"] is None for r in ratings if r["value_text"] in {"I", "S", "A"})
    assert all(r["value_number"] is None for r in ratings if r["metric_id"].endswith(":grade"))
    vp = next(r for r in result.tables["scorecard_members"] if r["member_name"] == "VICE PRESIDENT MIKE PENCE")
    assert vp["state"] is None and vp["notes_text"] == "*"
    assert not any(r["publisher_member_key"] == vp["publisher_member_key"] for r in ratings)
    blanks = [r for r in result.tables["scorecard_members"] if r["district"] is None and r["chamber_text"] == "House"]
    assert len(blanks) == 2
    assert all(
        [r["value_text"] for r in ratings if r["publisher_member_key"] == m["publisher_member_key"]] == ["I"]
        for m in blanks
    )
    assert all(r["party"] is None for r in result.tables["scorecard_members"])


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_member",
        "duplicate_member",
        "missing_item",
        "duplicate_item",
        "wrong_roll",
        "invented_grid",
        "wrong_grade",
        "lost_rating",
        "missing_vp",
        "missing_pending",
        "wrong_page",
    ],
)
def test_incomplete_or_invented_rendition_refuses(mutation):
    data = facts()
    if mutation == "missing_member":
        data["members"].pop()
    elif mutation == "duplicate_member":
        data["members"][2] = deepcopy(data["members"][0])
    elif mutation == "missing_item":
        data["items"].pop()
    elif mutation == "duplicate_item":
        data["items"][1] = deepcopy(data["items"][0])
    elif mutation == "wrong_roll":
        data["items"][0]["record"]["roll_number_text"] = "1"
    elif mutation == "invented_grid":
        data["members"][0]["record"]["actions"] = ["▲"] * 32
    elif mutation == "wrong_grade":
        data["members"][0]["record"]["grade_text"] = "94"
    elif mutation == "lost_rating":
        data["members"][2]["record"]["score_text"] = None
    elif mutation == "missing_vp":
        data["members"][105]["record"]["member_name_text"] = "Mike Pence"
    elif mutation == "missing_pending":
        data["unsupported_shapes"][0]["status"] = "supported"
    else:
        data["items"][0]["record"]["source_pages"] = [5]
    with pytest.raises(ScorecardSourceError, match="qualified ratings/items rendition shape"):
        naacp._facts(data)


def test_changed_source_or_asset_refuses_before_retention(monkeypatch):
    _, context, retained, asset, retain = acquire(monkeypatch, facts())
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        naacp.NAACPReader(asset + b" ", retain).acquire_scorecard(naacp.EDITION, context)
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "application/pdf", "2026-10-04T00:00:00Z", b"changed")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        naacp.NAACPReader(asset, retain).acquire_scorecard(naacp.EDITION, context)
    with pytest.raises(ScorecardSourceError, match="requalification required"):
        naacp.list_scorecards(context)
    assert retained == [asset]
