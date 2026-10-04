"""Native detail arrays retain sponsorship, placeholder dates and neutral actions without score inference."""

import json
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import national_parks_action_api as native
from spicy_docs.sources.scorecards import national_parks_action_api_details as parks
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
    bill = {
        "billID": 1639453,
        "stateCode": "US",
        "stateBillID": "HR4821",
        "billName": "Literal API bill",
        "voteRating": 0,
        "sponsorRating": 0,
        "cosponsorRating": 0,
        "comments": "Original bill text",
    }
    vote = {
        "billID": 1639453,
        "stateBillID": "HR4821",
        "billName": "Literal API bill",
        "motion": "On Agreeing to the Amendment",
        "voteDate": "01/01/1900",
        "voteRating": 0,
        "vote": "Yea",
        "comment": "Amd #73 would impede recovery efforts.",
        "referenceUrl": "",
        "referenceUrlText": "",
    }
    sponsor = {
        "billID": 1639453,
        "stateBillID": "HR4821",
        "billName": "Literal API bill",
        "billSummary": "Publisher bill summary",
        "sponsorType": "cosponsor",
        "primarySponsor": False,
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
                },
                "bills": [bill],
            }
        ]
    }
    detail = {"statusCode": 200, "message": "Success", "billVotes": [vote], "sponsoredBills": [sponsor]}
    return {
        "legislators/": json.dumps([member]).encode(),
        "bills/": json.dumps(catalog).encode(),
        "styles/": json.dumps(
            {"score_type_to_display": "voteindex", "header_subtxt": "Source scope", "info": "Source lifetime rule"}
        ).encode(),
        "legislators/detail/?legislatorId=948&scorecardId=3260": json.dumps(detail).encode(),
    }


def context(data, *, failed=None, changed=None):
    calls, receipts, seen = [], [], {}

    def fetch(url):
        route = url.removeprefix(native.BASE)
        calls.append(route)
        seen[route] = seen.get(route, 0) + 1
        status, ct, body = 200, "application/json", data[route]
        if route == failed:
            status, ct, body = 500, "text/html", b"Original WordPress critical error"
        if route == changed and seen[route] == 2:
            body += b" "
        return CapturedBodyResponse(url, url, status, ct, "2026-10-04T00:00:00Z", body)

    def retain(response, **kwargs):
        receipts.append(response)
        return {"capture_id": str(uuid4())}

    return ScorecardContext(fetch, retain), calls, receipts


def acquire(data, **kwargs):
    listing, _, _ = context(data)
    selected = parks.list_scorecards(listing)[0]
    ctx, calls, receipts = context(data, **kwargs)
    return parks.acquire_scorecard(selected, ctx), calls, receipts


def test_native_sponsorship_neutral_action_and_placeholder_date_remain_metric_free():
    result, calls, _ = acquire(sources())
    validate_scorecard_bundle(result.tables)
    assert result.scorecard_id == "national_parks_action:api-details%3A3260"
    assert calls == [
        "legislators/",
        "bills/",
        "styles/",
        "legislators/detail/?legislatorId=948&scorecardId=3260",
        "legislators/",
        "bills/",
        "styles/",
    ]
    assert result.tables["scorecard_members"][0]["chamber_text"] == "Senate"
    assert result.tables["scorecard_member_ratings"][0]["value_text"] == "-1"
    items = result.tables["scorecard_items"]
    vote = next(i for i in items if i["item_kind_text"] == "publisher_vote")
    assert vote["item_date_text"] == "01/01/1900"
    assert vote["chamber_text"] is None and vote["session_text"] is None and vote["roll_number_text"] is None
    assert len(result.tables["scorecard_member_item_results"]) == 2
    assert result.tables["scorecard_metric_items"] == []
    for row in result.tables["scorecard_member_item_results"]:
        assert row["metric_id"] is None and row["participation_id"] is None and row["counts_toward_metric"] is None
    sponsor = next(r for r in result.tables["scorecard_member_item_results"] if r["action_text"] == "cosponsor")
    assert sponsor["reason_text"] == '{"primarySponsor":false}'
    assert any('"voteRating":"0"' in m["methodology_text"] for m in result.tables["scorecard_methodologies"])


def test_multiple_actions_on_one_bill_stay_distinct_and_ids_ignore_capture_uuid():
    data = sources()
    route = "legislators/detail/?legislatorId=948&scorecardId=3260"
    detail = json.loads(data[route])
    detail["billVotes"].append(
        {**detail["billVotes"][0], "comment": "Amd #67 has a separate source meaning.", "vote": "Nay"}
    )
    data[route] = json.dumps(detail).encode()
    first, _, _ = acquire(data)
    second, _, _ = acquire(data)
    items = [i for i in first.tables["scorecard_items"] if i["item_kind_text"] == "publisher_vote"]
    assert len(items) == 2 and len({i["item_id"] for i in items}) == 2
    assert {i["item_id"] for i in first.tables["scorecard_items"]} == {
        i["item_id"] for i in second.tables["scorecard_items"]
    }
    assert first.snapshot_id != second.snapshot_id


def test_native_action_ids_survive_json_object_property_reordering():
    data = sources()
    first, _, _ = acquire(data)
    route = "legislators/detail/?legislatorId=948&scorecardId=3260"
    detail = json.loads(data[route])
    detail["billVotes"] = [dict(reversed(list(row.items()))) for row in detail["billVotes"]]
    detail["sponsoredBills"] = [dict(reversed(list(row.items()))) for row in detail["sponsoredBills"]]
    data[route] = json.dumps(detail).encode()
    second, _, _ = acquire(data)
    assert {row["item_id"] for row in first.tables["scorecard_items"]} == {
        row["item_id"] for row in second.tables["scorecard_items"]
    }


def test_shared_native_action_and_bill_sponsorship_keep_separate_member_results():
    data = sources()
    directory = json.loads(data["legislators/"])
    directory.append({**directory[0], "id": 949, "last_name": "House", "chamber": "House", "sub_district": "03"})
    data["legislators/"] = json.dumps(directory).encode()
    detail = json.loads(data["legislators/detail/?legislatorId=948&scorecardId=3260"])
    detail["billVotes"][0]["vote"] = "Nay"
    detail["sponsoredBills"][0].update(sponsorType="primary sponsor", primarySponsor=True)
    data["legislators/detail/?legislatorId=949&scorecardId=3260"] = json.dumps(detail).encode()
    result, _, _ = acquire(data)
    assert len(result.tables["scorecard_items"]) == 3
    assert len(result.tables["scorecard_member_item_results"]) == 4
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {
        "Yea",
        "Nay",
        "cosponsor",
        "primary sponsor",
    }
    assert any(r["reason_text"] == '{"primarySponsor":true}' for r in result.tables["scorecard_member_item_results"])


def test_nomination_detail_has_no_invented_bill_citation():
    data = {k: v.replace(b'"HR4821"', b'"PN78-11"') for k, v in sources().items()}
    result, _, _ = acquire(data)
    assert all(i["bill_citation_text"] is None for i in result.tables["scorecard_items"])
    assert all(json.loads(i["references_json"])[0]["kind"] == "nomination" for i in result.tables["scorecard_items"])


def test_failed_detail_body_is_retained_and_whole_scope_refuses():
    data = sources()
    listing, _, _ = context(data)
    edition = parks.list_scorecards(listing)[0]
    ctx, _, receipts = context(data, failed="legislators/detail/?legislatorId=948&scorecardId=3260")
    with pytest.raises(ScorecardSourceError, match="HTTP 500"):
        parks.acquire_scorecard(edition, ctx)
    assert receipts[-1].status_code == 500 and receipts[-1].body == b"Original WordPress critical error"


@pytest.mark.parametrize("route", ["legislators/", "bills/", "styles/"])
def test_changed_reread_refuses_entire_detail_scope(route):
    with pytest.raises(ScorecardSourceError, match="changed during complete detail enumeration"):
        acquire(sources(), changed=route)


@pytest.mark.parametrize("change", ["missing_bool", "unknown_bill", "failed_json", "new_sponsor_shape"])
def test_unqualified_or_partial_native_details_refuse(change):
    data = sources()
    route = "legislators/detail/?legislatorId=948&scorecardId=3260"
    detail = json.loads(data[route])
    if change == "missing_bool":
        del detail["sponsoredBills"][0]["primarySponsor"]
    elif change == "unknown_bill":
        detail["billVotes"][0]["billID"] = 555
    elif change == "failed_json":
        detail["statusCode"] = 500
    else:
        detail["sponsoredBills"][0]["sponsorType"] = "unreviewed leadership credit"
    data[route] = json.dumps(detail).encode()
    with pytest.raises(ScorecardSourceError, match="incomplete or unreviewed native fields"):
        acquire(data)


def test_empty_successful_arrays_preserve_reported_score_without_invented_actions():
    data = sources()
    data["legislators/detail/?legislatorId=948&scorecardId=3260"] = json.dumps(
        {"statusCode": 200, "message": "Success", "billVotes": [], "sponsoredBills": []}
    ).encode()
    result, _, _ = acquire(data)
    assert len(result.tables["scorecard_member_ratings"]) == 4
    assert result.tables["scorecard_member_item_results"] == []
    assert result.tables["scorecard_metric_items"] == []
