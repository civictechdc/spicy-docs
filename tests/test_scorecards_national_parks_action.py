"""Historical PDF roster, independent percent/grade and literal publisher color semantics."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import national_parks_action as parks
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in parks.PAGE_MEMBERS.items():
        for i in range(count):
            members.append(
                {
                    "chamber": "House",
                    "record": {
                        "member_name_text": f"Synthetic {page}-{i}",
                        "state_text": "NMI",
                        "district_text": "All",
                        "party_text": "Democrat",
                        "score_text": "94%",
                        "grade_text": "A",
                        "notes_text": "",
                        "results": dict.fromkeys((str(j) for j in range(1, 8)), "Pro-Parks Vote"),
                    },
                    "evidence": {"source_label": "pdf-2024-content", "physical_page": page, "source_ordinal": i},
                }
            )
    items = []
    for i, (roll, bill, amendment, date, page) in enumerate(parks.ITEM_IDENTITIES, 1):
        target = (
            "A vote in favor of the amendment is the pro-parks vote."
            if i == 1
            else "A vote against the bill is the pro-parks vote."
            if i == 7
            else "A vote against the amendment is the pro-parks vote."
        )
        items.append(
            {
                "chamber": "House",
                "record": {
                    "publisher_item_key_text": str(i),
                    "title_text": f"Synthetic {i}",
                    "item_kind_text": "roll_call",
                    "publisher_position_text": target,
                    "position_basis": "explicit",
                    "methodology_text": "Synthetic source explanation",
                    "roll_number_text": roll,
                    "bill_citation_text": bill,
                    "amendment_citation_text": amendment,
                    "item_date_text": date,
                    "source_pages": [page],
                    "references": [{"kind": "bill", "citation_text": bill}],
                },
                "evidence": {"physical_page": page, "chart_ordinal": i},
            }
        )
    return {
        "format_version": "national_parks_action-qualified-source-facts/1",
        "sources": {"pdf-2024-content": {"sha256": parks.SOURCE_SHA256, "page_count": 28}},
        "members": members,
        "items": items,
        "methodology": [
            {
                "record": {"methodology_text": "Synthetic source methodology/exclusions"},
                "evidence": {"physical_page": page},
            }
            for page in (3, 4, 8, 11)
        ],
    }


def acquire(monkeypatch, data):
    source = b"%PDF synthetic Parks 2024"
    monkeypatch.setattr(parks, "SOURCE_SHA256", sha256(source).hexdigest())
    data["sources"]["pdf-2024-content"]["sha256"] = parks.SOURCE_SHA256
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
    reader = parks.NationalParksActionReader(asset, retain)
    return reader.acquire_scorecard(parks.EDITION, context), reader, context, retained


def test_separate_reported_grade_percent_na_and_color_observations(monkeypatch):
    data = facts()
    data["members"][0]["record"].update(
        score_text="N/A", grade_text="N/A", notes_text="* Member Resigned or was Expelled"
    )
    data["members"][0]["record"]["results"].update(
        {
            "1": "Member Absent or Did Not Vote",
            "2": "Not Applicable (N/A) or Ineligible to Vote",
            "3": "Anti-Parks Vote",
        }
    )
    result, *_ = acquire(monkeypatch, data)
    validate_scorecard_bundle(result.tables)
    assert len(result.tables["scorecard_members"]) == 441
    assert len(result.tables["scorecard_member_ratings"]) == 882
    assert len(result.tables["scorecard_member_item_results"]) == 3087
    assert {r["chamber_text"] for r in result.tables["scorecard_members"]} == {"House"}
    assert {r["district"] for r in result.tables["scorecard_members"]} == {"All"}
    assert {r["state"] for r in result.tables["scorecard_members"]} == {"NMI"}
    assert {r["value_text"] for r in result.tables["scorecard_member_ratings"]} == {"N/A", "94%", "A"}
    assert all(
        r["value_number"] is None for r in result.tables["scorecard_member_ratings"] if r["value_text"] in {"N/A", "A"}
    )
    assert all(r["action_text"] is None for r in result.tables["scorecard_member_item_results"])
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == parks.TOKENS
    assert (
        result.tables["scorecards"][0]["year_text"] == "2024" and result.tables["scorecards"][0]["session_text"] == "1"
    )


def test_pdf_bill_typo_stays_literal_and_multiple_actions_remain_distinct(monkeypatch):
    result, *_ = acquire(monkeypatch, facts())
    items = result.tables["scorecard_items"]
    assert [r["bill_citation_text"] for r in items][2:] == ["H.R. 4832"] * 5
    assert len({r["item_id"] for r in items}) == 7
    assert {r["roll_number_text"] for r in items} == {"63", "344", "575", "580", "588", "592", "597"}
    assert all(r["item_date_text"].endswith("2023") for r in items)


@pytest.mark.parametrize(
    "mutation",
    ["missing", "duplicate", "senate", "api_repair", "invented_grade", "unexplained_color", "missing_method"],
)
def test_incomplete_or_repaired_rendition_refuses(mutation):
    data = facts()
    if mutation == "missing":
        data["members"].pop()
    elif mutation == "duplicate":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "senate":
        data["members"][0]["chamber"] = "Senate"
    elif mutation == "api_repair":
        data["items"][2]["record"]["bill_citation_text"] = "H.R. 4821"
    elif mutation == "invented_grade":
        data["members"][0]["record"]["grade_text"] = "N/A"
    elif mutation == "unexplained_color":
        data["members"][0]["record"]["results"]["1"] = "Yea"
    else:
        data["methodology"].pop()
    with pytest.raises(ScorecardSourceError, match="complete qualified 2024 PDF shape"):
        parks._facts(data)


def test_unlinked_publisher_pdf_and_changed_source_refuse(monkeypatch):
    _, reader, context, retained = acquire(monkeypatch, facts())
    context.fetch = lambda u: CapturedBodyResponse(u, u, 200, "text/html", "2026-10-04T00:00:00Z", b"different source")
    with pytest.raises(ScorecardSourceError, match="no longer links"):
        reader.list_scorecards(context)
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        reader.acquire_scorecard(parks.EDITION, context)
    assert len(retained) == 1
