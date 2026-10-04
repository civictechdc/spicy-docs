"""Historical source roster, distinct eligibility colors, source double weights and original nominations."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import national_parks_action_pdf_2020 as parks
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in parks.PAGE_MEMBERS.items():
        chamber = "Senate" if page < 11 else "House"
        for i in range(count):
            members.append(
                {
                    "chamber": chamber,
                    "record": {
                        "member_name_text": f"Synthetic {page}-{i}",
                        "state_text": "ALABAMA" if chamber == "Senate" else "NMI",
                        "district_text": None if chamber == "Senate" else "All",
                        "party_text": "Republican",
                        "score_text": "50%",
                        "grade_text": "D",
                        "notes_text": "",
                        "results": dict.fromkeys(
                            (str(j) for j in range(1, 7 if chamber == "Senate" else 13)), "Pro-Parks Vote"
                        ),
                    },
                    "evidence": {"source_label": "pdf-2020-content", "physical_page": page, "source_ordinal": i},
                }
            )
    items = []
    for chamber, rows in parks.ITEM_IDENTITIES.items():
        for i, (roll, bill, amendment, date, page) in enumerate(rows, 1):
            items.append(
                {
                    "chamber": chamber,
                    "record": {
                        "publisher_item_key_text": str(i),
                        "title_text": f"Synthetic {chamber} {i}",
                        "item_kind_text": "roll_call",
                        "publisher_position_text": "A vote in favor is the pro-parks vote.",
                        "position_basis": "explicit",
                        "methodology_text": "Synthetic original explanation",
                        "roll_number_text": roll,
                        "bill_citation_text": bill,
                        "amendment_citation_text": amendment,
                        "item_date_text": date,
                        "source_pages": [page],
                        "weight_text": "This vote was double weighted." if i in {1, len(rows)} else None,
                        "references": [] if bill is None else [{"kind": "bill", "citation_text": bill}],
                    },
                    "evidence": {"source_label": "pdf-2020-content", "physical_page": page, "chart_ordinal": i},
                }
            )
    return {
        "format_version": "national_parks_action-2020-qualified-source-facts/1",
        "sources": {"pdf-2020-content": {"sha256": parks.SOURCE_SHA256, "page_count": 34}},
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {"methodology_text": "Synthetic original source methodology and exclusions"},
                "evidence": {"physical_page": 3},
            }
            for _ in range(20)
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF synthetic original Parks 2020"
    monkeypatch.setattr(parks, "SOURCE_SHA256", sha256(source).hexdigest())
    data["sources"]["pdf-2020-content"]["sha256"] = parks.SOURCE_SHA256
    asset = json.dumps(data).encode()
    monkeypatch.setattr(parks, "QUALIFIED_SHA256", sha256(asset).hexdigest())
    retained = []

    def retain(document, body, **kwargs):
        retained.append(body)
        return {"observation_id": str(uuid4())}

    context = ScorecardContext(
        lambda u: CapturedBodyResponse(u, u, 200, "application/octet-stream", "2026-10-04T00:00:00Z", source),
        lambda r, **kwargs: {"capture_id": str(uuid4())},
    )
    reader = parks.NationalParksAction2020Reader(asset, retain)
    return reader.acquire_scorecard(parks.EDITION, context), reader, context, retained


def test_complete_two_chamber_source_roster_independent_ratings_and_distinct_color_categories(monkeypatch):
    data = facts()
    data["members"][0]["record"].update(score_text="N/A", grade_text="N/A")
    data["members"][0]["record"]["results"].update(
        {
            "1": "Member Absent or Did Not Vote",
            "2": "Not Applicable: N/A",
            "3": "Ineligible to Vote",
            "4": "Anti-Parks Vote",
        }
    )
    data["members"][1]["record"].update(score_text="49%", grade_text="D")
    result, *_ = acquire(monkeypatch, data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 546
    assert len(result.tables["scorecard_member_ratings"]) == 1092
    assert len(result.tables["scorecard_member_item_results"]) == 5946
    assert {r["chamber_text"] for r in result.tables["scorecard_members"]} == {"Senate", "House"}
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == parks.TOKENS
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])
    assert all(
        r["value_number"] is None for r in result.tables["scorecard_member_ratings"] if r["value_text"] in {"D", "N/A"}
    )
    assert any(r["value_text"] == "49%" for r in result.tables["scorecard_member_ratings"])
    assert result.tables["scorecards"][0]["session_text"] is None
    assert all(r["session_text"] is None for r in result.tables["scorecard_items"])


def test_source_double_weighting_and_confirmation_items_do_not_invent_other_weights_or_nomination_ids(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    items = result.tables["scorecard_items"]
    assert len(items) == 18 and len({r["item_id"] for r in items}) == 18
    confirmations = [r for r in items if r["chamber_text"] == "Senate" and r["roll_number_text"] in {"33", "77"}]
    assert len(confirmations) == 2 and all(r["bill_citation_text"] is None for r in confirmations)
    metric_items = result.tables["scorecard_metric_items"]
    assert sum(r["weight_text"] == "This vote was double weighted." for r in metric_items) == 8
    assert all(r["weight_number"] is None for r in metric_items)
    assert all(r["weight_text"] in {None, "This vote was double weighted."} for r in metric_items)
    assert {r["item_date_text"][-4:] for r in items} == {"2019", "2020"}


@pytest.mark.parametrize(
    "change",
    [
        "missing_member",
        "duplicate_member",
        "wrong_chamber",
        "collapsed_eligibility",
        "missing_method",
        "changed_weight",
        "changed_roll",
    ],
)
def test_incomplete_or_changed_qualified_shape_refuses(change):
    data = facts()
    if change == "missing_member":
        data["members"].pop()
    elif change == "duplicate_member":
        data["members"][1] = deepcopy(data["members"][0])
    elif change == "wrong_chamber":
        data["members"][0]["chamber"] = "House"
    elif change == "collapsed_eligibility":
        data["members"][0]["record"]["results"]["1"] = "Not Applicable (N/A) or Ineligible to Vote"
    elif change == "missing_method":
        data["methodology"].pop()
    elif change == "changed_weight":
        data["items"][0]["record"]["weight_text"] = None
    else:
        data["items"][0]["record"]["roll_number_text"] = "999"
    with pytest.raises(ScorecardSourceError, match="complete qualified 2020 PDF shape"):
        parks._facts(data)


def test_changed_pdf_or_unlinked_archive_refuses_and_retains_prior_observation(monkeypatch):
    _, reader, context, retained = acquire(monkeypatch, facts())
    context.fetch = lambda u: CapturedBodyResponse(
        u, u, 200, "text/html", "2026-10-04T00:00:00Z", b"Source replaced by login HTML"
    )
    with pytest.raises(ScorecardSourceError, match="no longer links"):
        reader.list_scorecards(context)
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        reader.acquire_scorecard(parks.EDITION, context)
    assert len(retained) == 1
