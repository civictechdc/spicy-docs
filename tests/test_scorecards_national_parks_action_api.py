"""Native API periods and numbers, current directory identity and scoped catalogue completeness."""

import json
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import national_parks_action_api as parks
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def sources():
    score = {
        "id": 3260,
        "sessionid": 822,
        "niceTitle": "118th",
        "score": -1,
        "possible_score": "0",
        "vote_index": -1,
        "presence_score": "0.9790",
        "adjustment": [],
    }
    member = {
        "id": 948,
        "first_name": "Native",
        "last_name": "Senator",
        "chamber": "Senate",
        "state": "CA",
        "sub_district": "",
        "party": "D",
        "legislatorKey": "CAS1NS",
        "legislatorKeySimple": "CAS1",
        "districtCode": "CAS1",
        "score_sets": [score],
    }
    other = {**member, "id": 949, "last_name": "House", "chamber": "House", "sub_district": "03", "score_sets": []}
    bill = {
        "billID": 1639453,
        "stateCode": "US",
        "stateBillID": "HR4821",
        "billName": "Literal API bill",
        "voteRating": 0,
        "sponsorRating": 0,
        "cosponsorRating": 0,
        "comments": "Original API bill text",
    }
    catalog = {
        "scorecards": [
            {
                "scorecard": {
                    "scorecardID": 3260,
                    "stateCode": "US",
                    "scorecardName": "National Parks Action Fund 118th Congress",
                    "ratedBills": 1,
                    "createDate": "02/16/2023",
                    "updateDate": "03/04/2024",
                    "publicFlag": False,
                },
                "bills": [bill],
            }
        ]
    }
    return {
        "legislators/": json.dumps([member, other]).encode(),
        "bills/": json.dumps(catalog).encode(),
        "styles/": json.dumps(
            {
                "score_type_to_display": "voteindex",
                "header_subtxt": "Source House-only scope",
                "info": "Source lifetime methodology",
                "rangeLettergrades": ["NA", "F", "D", "C", "B", "A"],
            }
        ).encode(),
    }


def context(data, *, change=None):
    calls = []
    seen = {}

    def fetch(url):
        route = url.removeprefix(parks.BASE)
        calls.append(route)
        seen[route] = seen.get(route, 0) + 1
        if route.startswith("legislators/detail/"):
            return CapturedBodyResponse(
                url, url, 500, "text/html", "2026-10-04T00:00:00Z", b"Original WordPress critical error"
            )
        body = data[route]
        if change == route and seen[route] == 2:
            body += b" "
        return CapturedBodyResponse(url, url, 200, "application/json", "2026-10-04T00:00:00Z", body)

    return ScorecardContext(fetch, lambda r, **kwargs: {"capture_id": str(uuid4())}), calls


def test_named_catalogue_preserves_current_identity_native_period_and_negative_score():
    data = sources()
    ctx, calls = context(data)
    catalogue = parks.NationalParksActionAPICatalogueReader()
    listing_ctx, _ = context(data)
    edition = catalogue.list_scorecards(listing_ctx)[0]
    result = catalogue.acquire_scorecard(edition, ctx)
    validate_scorecard_bundle(result.tables)
    assert edition.edition_id == "api-catalogue:3260"
    assert len(result.tables["scorecard_members"]) == 2
    assert len(result.tables["scorecard_member_ratings"]) == 4
    assert result.tables["scorecard_members"][0]["chamber_text"] == "Senate"
    assert result.tables["scorecard_members"][1]["district"] == "03"
    ratings = {r["metric_id"]: r for r in result.tables["scorecard_member_ratings"]}
    assert ratings["vote_index"]["value_text"] == "-1" and ratings["vote_index"]["value_number"] == "-1"
    assert ratings["presence_score"]["value_text"] == "0.9790"
    assert '"sessionid":"822"' in ratings["score"]["notes_text"]
    assert result.tables["scorecards"][0]["session_text"] is None
    assert result.tables["scorecard_items"][0]["bill_citation_text"] == "HR4821"
    assert result.tables["scorecard_member_item_results"] == []
    assert result.tables["scorecard_metric_items"] == []
    assert calls == ["legislators/", "bills/", "styles/"] * 2
    assert "Member action details are outside this rendition" in result.completeness_rule


def test_exact_native_json_decimal_token_does_not_round_trip_through_float():
    data = sources()
    data["legislators/"] = (
        data["legislators/"]
        .replace(b'"score": -1', b'"score": 92.8571428571428571428')
        .replace(b'"vote_index": -1', b'"vote_index": 92.8571428571428571428')
    )
    ctx, _ = context(data)
    listing_ctx, _ = context(data)
    reader = parks.NationalParksActionAPICatalogueReader()
    result = reader.acquire_scorecard(reader.list_scorecards(listing_ctx)[0], ctx)
    assert (
        next(r for r in result.tables["scorecard_member_ratings"] if r["metric_id"] == "score")["value_text"]
        == "92.8571428571428571428"
    )


@pytest.mark.parametrize("route", ["legislators/", "bills/", "styles/"])
def test_changed_array_or_methodology_reread_refuses_whole_scope(route):
    data = sources()
    ctx, _ = context(data, change=route)
    listing_ctx, _ = context(data)
    reader = parks.NationalParksActionAPICatalogueReader()
    with pytest.raises(ScorecardSourceError, match="changed during complete enumeration"):
        reader.acquire_scorecard(reader.list_scorecards(listing_ctx)[0], ctx)


def test_full_action_rendition_refuses_source_500_instead_of_empty_actions():
    data = sources()
    ctx, _ = context(data)
    listing_ctx, _ = context(data)
    full = parks.list_scorecards(listing_ctx)[0]
    assert full.edition_id == "api:3260"
    with pytest.raises(ScorecardSourceError, match="HTTP 500"):
        parks.acquire_scorecard(full, ctx)


def test_catalogue_bill_count_and_missing_score_fields_refuse():
    data = sources()
    changed = json.loads(data["bills/"])
    changed["scorecards"][0]["scorecard"]["ratedBills"] = 2
    data["bills/"] = json.dumps(changed).encode()
    ctx, _ = context(data)
    with pytest.raises(ScorecardSourceError, match="complete unique federal"):
        parks.list_scorecards(ctx)
    data = sources()
    changed = json.loads(data["legislators/"])
    del changed[0]["score_sets"][0]["presence_score"]
    data["legislators/"] = json.dumps(changed).encode()
    ctx, _ = context(data)
    listing_ctx, _ = context(data)
    with pytest.raises(ScorecardSourceError, match="source-native score fields"):
        parks.NationalParksActionAPICatalogueReader().acquire_scorecard(
            parks.NationalParksActionAPICatalogueReader().list_scorecards(listing_ctx)[0], ctx
        )


def test_nomination_catalogue_reference_is_not_a_bill():
    data = sources()
    data["bills/"] = data["bills/"].replace(b'"HR4821"', b'"PN78-11"')
    ctx, _ = context(data)
    listing_ctx, _ = context(data)
    reader = parks.NationalParksActionAPICatalogueReader()
    result = reader.acquire_scorecard(reader.list_scorecards(listing_ctx)[0], ctx)
    item = result.tables["scorecard_items"][0]
    assert item["bill_citation_text"] is None and item["item_kind_text"] == "nomination"
    assert json.loads(item["references_json"])[0]["kind"] == "nomination"
    assert item["source_path"] == "/scorecards/0/bills/0"
