"""Synthetic plugin responses; live publisher bodies remain in the private corpus."""

import json
from copy import deepcopy
from dataclasses import replace
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import afp
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def fixture(adapter=afp):
    p = adapter.PUBLISHER
    bill = {
        "billID": 1,
        "stateCode": "US",
        "stateBillID": "HR7",
        "billName": "Synthetic measure",
        "voteRating": -2,
        "sponsorRating": 3,
        "cosponsorRating": 0,
        "comments": "Literal source comment",
    }
    score = {
        "id": p.native_id,
        "sessionid": 959,
        "niceTitle": "119th",
        "score": 72.125,
        "vote_index": 72.125,
        "presence_score": "0.9910",
        "possible_score": "0",
        "adjustment": [],
    }
    member = {
        "id": 10,
        "first_name": "Synthetic",
        "last_name": "Member",
        "score_sets": [score],
        "chamber": "House",
        "state": "XY",
        "sub_district": "01",
        "party": "X",
        "legislatorKey": "XYH1SM",
        "legislatorKeySimple": "XYH1",
    }
    vote = {
        "billID": 1,
        "stateBillID": "HR7",
        "billName": "Synthetic measure",
        "motion": "On Passage RC# 17",
        "voteDate": "01/08/2026",
        "voteRating": -2,
        "vote": "Nay",
        "comment": "Literal source comment",
        "referenceUrl": "https://publisher.invalid/key-vote",
        "referenceUrlText": "Synthetic key vote alert",
    }
    detail = {
        "statusCode": 200,
        "message": "Success",
        "billVotes": [vote, {**vote, "motion": "On Agreeing to Amendment RC# 18"}],
        "sponsoredBills": [
            {
                "billID": 1,
                "stateBillID": "HR7",
                "billName": "Synthetic measure",
                "sponsorType": "cosponsor",
                "primarySponsor": False,
            }
        ],
    }
    styles = {
        "loggedIn": "0",
        "hiddenLegislatorIds": [],
        "score_type_to_display": "voteindex",
        "hideMostRecentScorecardScores": False,
        "displayLifetimeScoreAsPrimaryScore": False,
        "dispayRangeLettergrades": p.range_grade_configuration,
        "rangeConfigurations": [
            {
                "scorecardId": None,
                "rangeSplits": [-1, 1],
                "lettergrades": ["F", "C", "A"],
                "dispayRangeLettergrades": True,
            }
        ],
        "info": "<p>Synthetic publisher method.</p>",
    }
    app = f"https://{p.host}/app.js"
    common = f"https://{p.host}/common.js"
    payloads = {
        p.index: f'<div id="scorecard-app" data-loggedIn="false"></div><script id="rds-bt50-scorecard-app-js" src="{app}"></script><script id="rds-bt50-scorecard-common-js" src="{common}"></script>',
        app: "scorecards.slice(0,1);e.slice(0,this.state.page*this.state.pageSize);billVotes;sponsoredBills",
        common: 'baseURL:"/wp-json/rds-bt50-scorecard/v1/";i.get("legislators");i.get("bills");i.get("styles");legislators/detail/?legislatorId=',
        p.api + "bills": {
            "scorecards": [
                {
                    "scorecard": {
                        "scorecardID": p.native_id,
                        "stateCode": "US",
                        "scorecardName": p.title,
                        "ratedBills": 1,
                        "publicFlag": False,
                    },
                    "bills": [bill],
                }
            ]
        },
        p.api + "legislators": [member, {**member, "id": 11, "score_sets": []}],
        p.api + "styles": styles,
        p.api + f"legislators/detail/?legislatorId=10&scorecardId={p.native_id}": detail,
        p.api + f"legislators/detail/?legislatorId=11&scorecardId={p.native_id}": {
            "statusCode": 200,
            "message": "Success",
            "billVotes": [],
            "sponsoredBills": [],
        },
    }
    return payloads


def context(payloads, *, change=None, status=None, policy="hash_only", content_types=None):
    calls = []

    def fetch(url):
        calls.append(url)
        value = deepcopy(payloads[url])
        if change:
            value = change(url, calls.count(url), value)
        body = (
            value
            if isinstance(value, bytes)
            else value.encode()
            if isinstance(value, str)
            else json.dumps(value).encode()
        )
        return CapturedBodyResponse(
            url,
            url,
            (status or {}).get(url, 200),
            (content_types or {}).get(url, "application/json"),
            "2026-10-03T20:00:00Z",
            body,
        )

    return ScorecardContext(
        fetch, lambda response, **kwargs: {"capture_id": uuid4().hex}, evidence_policy=policy
    ), calls


def acquire(payloads, adapter=afp, **kwargs):
    ctx, calls = context(payloads, **kwargs)
    return adapter.acquire_scorecard(adapter.EDITION, ctx), calls


def test_api_literals_multiple_actions_and_sponsorship_are_preserved():
    payloads = fixture()
    original = deepcopy(payloads)
    result, calls = acquire(payloads)
    validate_scorecard_bundle(result.tables)
    assert payloads == original
    ratings = {r["metric_id"]: r for r in result.tables["scorecard_member_ratings"]}
    assert ratings["vote_index"]["value_text"] == "72.125"
    assert ratings["presence_score"]["value_text"] == "0.9910"
    assert ratings["possible_score"]["value_text"] == "0"
    assert len(result.tables["scorecard_members"]) == 2
    assert {r["publisher_member_key"] for r in result.tables["scorecard_member_ratings"]} == {"10"}
    assert result.tables["scorecard_members"][0]["district"] == "01"
    items = result.tables["scorecard_items"]
    assert {r["roll_number_text"] for r in items if r["item_kind_text"] == "roll_call"} == {"17", "18"}
    sponsor = next(r for r in items if r["item_kind_text"] == "cosponsorship")
    assert sponsor["roll_number_text"] is None and sponsor["publisher_position_text"] is None
    weight = next(r for r in result.tables["scorecard_metric_items"] if r["item_id"] == sponsor["item_id"])
    assert weight["weight_text"] == "0"
    assert weight["source_path"].endswith(".cosponsorRating")
    assert {r["result_text"] for r in result.tables["scorecard_member_item_results"]} == {"Nay", "cosponsor"}
    detail = afp.PUBLISHER.api + "legislators/detail/?legislatorId=10&scorecardId=3933"
    assert calls.count(detail) == 2
    assert len(result.tables["scorecard_metric_items"]) == 6


def test_current_listing_does_not_promote_api_publicflag_to_access_rule():
    ctx, _ = context(fixture())
    assert afp.list_scorecards(ctx) == (afp.EDITION,)
    with pytest.raises(ScorecardSourceError, match="current federal"):
        afp.acquire_scorecard(replace(afp.EDITION, edition_id="3189"), ctx)


@pytest.mark.parametrize(
    "suffix", ["bills", "legislators", "styles", "legislators/detail/?legislatorId=10&scorecardId=3933"]
)
@pytest.mark.parametrize("status", [404, 500])
def test_http_failure_never_becomes_empty_scope(suffix, status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(fixture(), status={afp.PUBLISHER.api + suffix: status})


@pytest.mark.parametrize(
    "suffix", ["bills", "legislators", "styles", "legislators/detail/?legislatorId=10&scorecardId=3933"]
)
def test_second_read_changes_refuse(suffix):
    url = afp.PUBLISHER.api + suffix

    def change(target, count, value):
        if target == url and count == 2:
            if isinstance(value, list):
                value[0]["first_name"] = "Changed"
            else:
                value["changed"] = True
        return value

    with pytest.raises(ScorecardSourceError, match="changed during"):
        acquire(fixture(), change=change)


@pytest.mark.parametrize(
    "fault",
    [
        "count",
        "member_duplicate",
        "score_duplicate",
        "adjustment",
        "foreign_bill",
        "wrong_edition",
        "hidden",
        "login",
        "primary_lifetime",
        "detail_array",
        "detail_status",
        "unknown_bill",
        "duplicate_action",
        "sponsorship_type",
        "app_drift",
        "invalid_numeric",
        "non_object_member",
        "null_catalog",
        "malformed_json",
    ],
)
def test_source_shape_drift_refuses(fault):
    values = fixture()
    p = afp.PUBLISHER
    catalog = values[p.api + "bills"]
    members = values[p.api + "legislators"]
    settings = values[p.api + "styles"]
    detail = values[p.api + "legislators/detail/?legislatorId=10&scorecardId=3933"]
    if fault == "count":
        catalog["scorecards"][0]["scorecard"]["ratedBills"] = 2
    elif fault == "member_duplicate":
        members.append(deepcopy(members[0]))
    elif fault == "score_duplicate":
        members[0]["score_sets"] *= 2
    elif fault == "adjustment":
        members[0]["score_sets"][0]["adjustment"] = {"amount": 5}
    elif fault == "foreign_bill":
        catalog["scorecards"][0]["bills"][0]["stateCode"] = "CA"
    elif fault == "wrong_edition":
        catalog["scorecards"][0]["scorecard"]["scorecardID"] = 3189
    elif fault == "hidden":
        settings["hiddenLegislatorIds"] = [10]
    elif fault == "login":
        settings["loggedIn"] = "1"
    elif fault == "primary_lifetime":
        settings["displayLifetimeScoreAsPrimaryScore"] = True
    elif fault == "detail_array":
        detail["billVotes"] = None
    elif fault == "detail_status":
        detail["statusCode"] = 500
    elif fault == "unknown_bill":
        detail["billVotes"][0]["billID"] = 999
    elif fault == "duplicate_action":
        detail["billVotes"].append(deepcopy(detail["billVotes"][0]))
    elif fault == "sponsorship_type":
        detail["sponsoredBills"][0]["primarySponsor"] = True
    elif fault == "app_drift":
        values[f"https://{p.host}/app.js"] = "changed application"
    elif fault == "invalid_numeric":
        members[0]["score_sets"][0]["score"] = True
    elif fault == "non_object_member":
        members[0] = "not object"
    elif fault == "null_catalog":
        values[p.api + "bills"] = b"null"
    elif fault == "malformed_json":
        values[p.api + "bills"] = b"{cut"
    with pytest.raises(ScorecardSourceError):
        acquire(values)


def test_stable_keys_ignore_member_and_action_array_order():
    original = fixture()
    result, _ = acquire(original)
    changed = deepcopy(original)
    p = afp.PUBLISHER
    changed[p.api + "legislators"].reverse()
    changed[p.api + "legislators/detail/?legislatorId=10&scorecardId=3933"]["billVotes"].reverse()
    other, _ = acquire(changed)
    for name, field in [
        ("scorecard_items", "item_id"),
        ("scorecard_members", "publisher_member_key"),
        ("scorecard_member_item_results", "result_id"),
    ]:
        assert {r[field] for r in result.tables[name]} == {r[field] for r in other.tables[name]}


def test_null_measurement_and_empty_literal_remain_distinct():
    values = fixture()
    member = values[afp.PUBLISHER.api + "legislators"][0]
    member["score_sets"][0]["presence_score"] = None
    member["sub_district"] = ""
    result, _ = acquire(values, policy="metadata_only")
    assert (
        next(r for r in result.tables["scorecard_member_ratings"] if r["metric_id"] == "presence_score")["value_text"]
        is None
    )
    assert result.tables["scorecard_members"][0]["district"] == ""
    assert "sha256:" not in json.dumps(result.tables)


def test_same_item_cannot_silently_change_coefficient_for_another_member():
    values = fixture()
    p = afp.PUBLISHER
    detail = deepcopy(values[p.api + "legislators/detail/?legislatorId=10&scorecardId=3933"])
    detail["billVotes"][0]["voteRating"] = 9
    values[p.api + "legislators/detail/?legislatorId=11&scorecardId=3933"] = detail
    with pytest.raises(ScorecardSourceError, match="disagrees on shared item"):
        acquire(values)


def test_ungraded_public_roster_member_and_its_literal_state_are_retained():
    values = fixture()
    p = afp.PUBLISHER
    values[p.api + "legislators"][1]["state"] = "usa"
    result, calls = acquire(values)
    member = next(r for r in result.tables["scorecard_members"] if r["publisher_member_key"] == "11")
    assert member["state"] == "usa"
    assert not any(r["publisher_member_key"] == "11" for r in result.tables["scorecard_member_ratings"])
    assert calls.count(p.api + "legislators/detail/?legislatorId=11&scorecardId=3933") == 2


def test_vote_reference_literals_survive_without_target_inference():
    result, _ = acquire(fixture())
    item = next(r for r in result.tables["scorecard_items"] if r["item_kind_text"] == "roll_call")
    references = json.loads(item["references_json"])
    assert [(r["kind"], r["citation_text"]) for r in references] == [
        ("url", "https://publisher.invalid/key-vote"),
        ("title", "Synthetic key vote alert"),
    ]
    assert item["publisher_position_text"] is None
    assert references[0]["source_path"].endswith(".referenceUrl")


@pytest.mark.parametrize("score_sets", [[], [{"id": 3189}]])
def test_roster_without_any_current_ratings_refuses_replacement(score_sets):
    values = fixture()
    for member in values[afp.PUBLISHER.api + "legislators"]:
        member["score_sets"] = score_sets
    with pytest.raises(ScorecardSourceError, match="No members have the selected"):
        acquire(values)
