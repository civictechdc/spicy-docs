"""Semantic extraction keeps every source member/action and refuses incomplete facts."""

import json
from copy import deepcopy
from hashlib import sha256
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import humane
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def facts():
    members = []
    for page, count in humane.PAGE_MEMBERS.items():
        chamber = "Senate" if page <= 8 else "House"
        for number in range(count):
            members.append(
                {
                    "chamber": chamber,
                    "record": {
                        "member_name_text": f"Synthetic, Member {page}-{number}",
                        "state_text": "California",
                        "district_text": None if chamber == "Senate" else "At Large",
                        "party_text": "I",
                        "score_text": "100+",
                        "results": {k: "" if k != "leader" else "★" for k in humane.RESULT_KEYS[chamber]},
                    },
                    "evidence": {
                        "physical_page": page,
                        "outcome_sha256": "a" * 64,
                        "observation_sha256": "b" * 64,
                        "json_pointer": f"/members/{number}",
                    },
                }
            )
    methods = {
        5: "A ✓ indicates co-sponsorship of Example (S. 1538).",
        9: "A ✓ indicates co-sponsorship of Example (H.R. 3112).\n\nA ✓ indicates co-sponsorship of Example (H.R. 2253).\n\nA ✓ indicates co-sponsorship of Example (H.R. 1661).",
        10: "A ✓ indicates a vote against a floor amendment (#29) to Example (H.R. 3838).\n\nA ✓ indicates a vote against H.R. 845.",
        11: "Leader extra credit; two letters; Animal Protection Caucus membership.",
    }
    return {
        "format_version": "humane-qualified-final-2025/1",
        "source_sha256": humane.SOURCE_SHA256,
        "source_page_count": 20,
        "members": members,
        "methodology": [
            {"record": methods[page], "evidence": {"physical_page": page, "observation_sha256": "c" * 64}}
            for page in [5, 9, 10, 11]
        ],
    }


def context(source):
    return ScorecardContext(
        lambda url: CapturedBodyResponse(url, url, 200, "application/pdf", "2026-10-04T00:00:00Z", source),
        lambda response, **kwargs: {"capture_id": str(uuid4())},
    )


def test_complete_semantic_records_preserve_printed_bonus_and_blank_results():
    charts = humane._semantic_charts(facts(), str(uuid4()))
    assert len(charts["Senate"][0]) == 100
    assert len(charts["House"][0]) == 444
    assert charts["House"][0][0][2][2] == "At Large"
    assert charts["House"][0][0][3] == [""] * 8 + ["★"]
    assert charts["House"][0][0][4] == "100+"


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_member",
        "duplicate_member",
        "wrong_page",
        "wrong_chamber",
        "blank_state",
        "missing_action",
        "font_code",
        "computed_score",
        "missing_method",
        "bad_evidence",
    ],
)
def test_semantic_shape_refuses_lost_or_changed_facts(mutation):
    data = facts()
    if mutation == "missing_member":
        data["members"].pop()
    elif mutation == "duplicate_member":
        data["members"][1] = deepcopy(data["members"][0])
    elif mutation == "wrong_page":
        data["members"][0]["evidence"]["physical_page"] = 9
    elif mutation == "wrong_chamber":
        data["members"][0]["chamber"] = "House"
    elif mutation == "blank_state":
        data["members"][0]["record"]["state_text"] = ""
    elif mutation == "missing_action":
        data["members"][0]["record"]["results"].pop("awa")
    elif mutation == "font_code":
        data["members"][0]["record"]["results"]["awa"] = "ü"
    elif mutation == "computed_score":
        data["members"][0]["record"]["score_text"] = "100.0"
    elif mutation == "missing_method":
        data["methodology"].pop()
    elif mutation == "bad_evidence":
        data["members"][0]["evidence"]["outcome_sha256"] = "unknown"
    with pytest.raises(ScorecardSourceError):
        humane._semantic_charts(data, str(uuid4()))


def test_reader_requires_exact_pdf_and_asset_before_private_retention(monkeypatch):
    source = b"%PDF-1.7 synthetic\n%%EOF"
    monkeypatch.setattr(humane, "SOURCE_SHA256", sha256(source).hexdigest())
    body = json.dumps(facts()).encode()
    monkeypatch.setattr(humane, "QUALIFIED_SHA256", sha256(body).hexdigest())
    retained = []

    def retain(document, exact, **kwargs):
        retained.append(exact)
        return {"observation_id": str(uuid4())}

    reader = humane.HumaneReader(body, retain)
    ctx = context(source)
    assert reader.list_scorecards(ctx) == (humane.EDITION,)
    result = reader.acquire_scorecard(humane.EDITION, ctx)
    tables = result.tables
    assert len(tables["scorecard_member_ratings"]) == 544
    assert len(tables["scorecard_member_item_results"]) == 4196
    assert len(tables["scorecard_items"]) == 11
    assert tables["scorecard_member_ratings"][0]["value_text"] == "100+"
    assert tables["scorecard_member_ratings"][0]["value_number"] is None
    sponsor = next(r for r in tables["scorecard_items"] if r["title"] == "Puppy mills co-sponsor")
    amendment = next(r for r in tables["scorecard_items"] if r["title"] == "Endangered species vote")
    assert sponsor["item_kind_text"] == "cosponsorship" and sponsor["bill_citation_text"] == "H.R. 2253"
    assert sponsor["roll_number_text"] is None
    assert amendment["amendment_citation_text"] == "floor amendment (#29)"
    assert amendment["roll_number_text"] is None
    assert retained == [body]
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        humane.HumaneReader(body + b" ", retain).acquire_scorecard(humane.EDITION, ctx)
    changed = context(source + b"changed")
    with pytest.raises(ScorecardSourceError, match="qualification pins"):
        reader.acquire_scorecard(humane.EDITION, changed)
    with pytest.raises(ScorecardSourceError, match="requalification"):
        reader.list_scorecards(changed)
    assert retained == [body]


def test_semantic_records_require_explicit_private_retention():
    with pytest.raises(ScorecardSourceError, match="retention callback"):
        humane.acquire_scorecard(humane.EDITION, context(b"source"), qualified_observations=b"{}")
