"""Synthetic anonymous GraphQL responses; publisher bytes remain private."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.schemas.scorecard_tables import SCORECARD_TABLES
from spicy_docs.sources.scorecards import cpac
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

EDITION = cpac.edition_for_year(2022)


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/cpac/synthetic.json").read_text())


def context(payloads, *, change=None, status=200, media_type="application/json", policy="hash_only"):
    calls, captures, counts = [], [], {}

    def request(url, *, method, content, request_headers):
        assert request_headers == cpac.REQUEST_HEADERS
        query = json.loads(content)["query"]
        kind = (
            "years"
            if query == cpac.YEARS_QUERY
            else "counts"
            if "annual:ratings_acuRatings_aggregate" in query
            else query.split(":", 1)[0].removeprefix("{")
        )
        counts[kind] = counts.get(kind, 0) + 1
        result = deepcopy(payloads[kind])
        if change:
            result = change(kind, counts[kind], result)
        body = result if isinstance(result, bytes) else json.dumps({"data": result}).encode()
        calls.append((url, method, content))
        return CapturedBodyResponse(
            url, url, status, media_type, "2026-10-04T00:00:00Z", body, method=method, request_body=content
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": uuid4().hex}

    return (
        ScorecardContext(
            lambda _: pytest.fail("GraphQL must preserve POST"), capture, evidence_policy=policy, fetch_request=request
        ),
        calls,
        captures,
    )


def acquire(payloads=None, **kwargs):
    ctx, calls, captures = context(payloads or fixture(), **kwargs)
    return cpac.acquire_scorecard(EDITION, ctx), calls, captures


def test_complete_api_literals_counts_and_separate_actions():
    payloads = fixture()
    original = deepcopy(payloads)
    result, calls, captures = acquire(payloads)
    validate_scorecard_bundle(result.tables)
    assert payloads == original
    assert len(calls) == len(captures) == 8
    assert all(url == cpac.API and method == "POST" for url, method, _ in calls)
    assert all("mutation" not in json.loads(body)["query"] for _, _, body in calls)
    assert all(response.request_body for response, _ in captures)
    ratings = {
        (row["publisher_member_key"], row["metric_id"]): row for row in result.tables["scorecard_member_ratings"]
    }
    assert ratings["X000001", "annual:rating"]["value_text"] == "72.125"
    assert ratings["X000001", "lifetime:rating"]["value_text"] == "83.2500"
    assert ratings["X000002", "annual:rating"]["value_text"] == "0"
    assert ratings["X000002", "lifetime:rating"]["value_text"] is None
    members = result.tables["scorecard_members"]
    assert members[0]["district"] == "03"
    assert json.loads(members[0]["identifiers_json"]) == [
        {"scheme": "cpac", "value": "X000001"},
        {"scheme": "opensecrets", "value": "N00000001"},
        {"scheme": "votesmart", "value": "123"},
    ]
    items = result.tables["scorecard_items"]
    assert items[0]["roll_number_text"] == "17"
    assert items[0]["amendment_citation_text"] is None
    assert items[1]["roll_number_text"] is None
    assert len({item["item_id"] for item in items}) == 2
    assert {item["bill_citation_text"] for item in items} == {"HR 7"}
    assert result.tables["scorecard_metric_items"][0]["weight_number"] == "-2"
    vote = result.tables["scorecard_member_item_results"][0]
    assert vote["action_text"] == "Nay" and vote["result_text"] == "1"
    assert vote["contribution_number"] == "-2"
    assert json.loads(vote["reason_text"]) == {"value": -1, "withAcu": True, "date": "2022-01-01"}
    snapshot = result.tables["scorecard_snapshots"][0]
    assert json.loads(snapshot["source_declared_counts_json"])["votes"] == 2
    roles = json.loads(snapshot["capture_roles_json"])
    assert len([role for role in roles if role["role"] == "corroboration"]) == 4


def test_source_enumerated_years_are_additive_historical_editions():
    ctx, _, _ = context(fixture())
    editions = cpac.list_scorecards(ctx)
    assert [edition.edition_id for edition in editions] == ["2022", "2021"]
    assert all(not edition.is_current for edition in editions)


@pytest.mark.parametrize("bad_year", [True, "2022", 1800, 2200])
def test_invalid_year(bad_year):
    with pytest.raises(ScorecardSourceError, match="year is invalid"):
        cpac.edition_for_year(bad_year)


def test_wrong_edition_refuses_before_transport():
    ctx, calls, _ = context(fixture())
    with pytest.raises(ScorecardSourceError, match="explicit historical"):
        cpac.acquire_scorecard(replace(EDITION, is_current=True), ctx)
    assert not calls


@pytest.mark.parametrize("kind", ["counts", "members", "items", "votes"])
def test_failed_http_never_produces_zero_scope(kind):
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        acquire(status=404)


@pytest.mark.parametrize(
    "body",
    [b"", b"{}", b'{"errors":[{"message":"denied"}],"data":{}}', b'{"data":{},"data":{}}', b"<html>Challenge</html>"],
)
def test_empty_error_duplicate_and_challenge_responses_refuse(body):
    with pytest.raises(ScorecardSourceError):
        acquire(change=lambda *_: body)


@pytest.mark.parametrize("kind", ["counts", "members", "items", "votes"])
def test_stable_full_value_reread_is_required(kind):
    def change(target, number, value):
        if target == kind and number == 2:
            if target == "counts":
                value["votes"]["aggregate"]["count"] += 1
            else:
                value[target][0]["changed"] = "source drift"
        return value

    with pytest.raises(ScorecardSourceError, match="changed during"):
        acquire(change=change)


@pytest.mark.parametrize("kind", ["members", "items", "votes"])
def test_source_counts_are_not_expected_roster_assumptions(kind):
    data = fixture()
    data[kind][kind].pop()
    with pytest.raises(ScorecardSourceError, match="source count"):
        acquire(data)


@pytest.mark.parametrize(
    "fault",
    [
        "duplicate_member",
        "duplicate_item",
        "duplicate_vote",
        "orphan_member",
        "orphan_item",
        "wrong_year",
        "member_count",
        "overlap",
        "annual_empty",
        "life_count",
        "negative_count",
        "record_limit",
        "missing_field",
        "missing_context_field",
        "roll_disagreement",
    ],
)
def test_semantic_and_layout_drift_refuses_whole_snapshot(fault):
    data = fixture()
    if fault == "duplicate_member":
        data["members"]["members"][1]["id"] = "X000001"
    if fault == "duplicate_item":
        data["items"]["items"][1]["id"] = data["items"]["items"][0]["id"]
    if fault == "duplicate_vote":
        data["votes"]["votes"][1] = deepcopy(data["votes"]["votes"][0])
    if fault == "orphan_member":
        data["votes"]["votes"][0]["peopleId"] = "unknown"
    if fault == "orphan_item":
        data["votes"]["votes"][0]["articleId"] = "unknown"
    if fault == "wrong_year":
        data["items"]["items"][0]["year"] = 2021
    if fault == "member_count":
        data["counts"]["annual_members"].append({"peopleId": "extra"})
    if fault == "overlap":
        data["members"]["members"][0]["history"] *= 2
    if fault == "annual_empty":
        data["members"]["members"][0]["acuRatings"] = []
    if fault == "life_count":
        data["members"]["members"][0]["acuLifetimeRatings"] = []
    if fault == "negative_count":
        data["counts"]["votes"]["aggregate"]["count"] = -1
    if fault == "record_limit":
        data["counts"]["votes"]["aggregate"]["count"] = cpac.MAX_ROWS + 1
    if fault == "missing_field":
        del data["items"]["items"][0]["weight"]
    if fault == "missing_context_field":
        del data["members"]["members"][0]["history"][0]["state"]
    if fault == "roll_disagreement":
        data["items"]["items"][0]["rollCallNumber"] = 18
    with pytest.raises(ScorecardSourceError):
        acquire(data)


def test_source_declared_score_only_edition_can_be_complete():
    data = fixture()
    for kind in ("items", "votes"):
        data["counts"][kind]["aggregate"]["count"] = 0
        data[kind][kind] = []
    for row in data["members"]["members"]:
        row["acuRatings"][0]["votes"] = 0
        row["acuRatings"][0]["total"] = 0
    result, _, _ = acquire(data)
    assert result.tables["scorecard_member_ratings"]
    assert not result.tables["scorecard_items"]


def test_stable_identity_does_not_depend_on_response_order():
    first, _, _ = acquire()
    data = fixture()
    for kind in ("members", "items", "votes"):
        data[kind][kind].reverse()
    second, _, _ = acquire(data)
    for table, schema in SCORECARD_TABLES.items():
        if table != "scorecard_snapshots":
            assert {schema.key(row) for row in first.tables[table]} == {schema.key(row) for row in second.tables[table]}


def test_wrong_media_type_refuses():
    with pytest.raises(ScorecardSourceError, match="not JSON"):
        acquire(media_type="text/html")


def test_metadata_only_preserves_opaque_snapshot_without_byte_payloads():
    result, _, _ = acquire(policy="metadata_only")
    validate_scorecard_bundle(result.tables)
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "metadata_only"


def test_weighted_reported_counts_remain_distinct_from_record_counts():
    data = fixture()
    data["members"]["members"][0]["acuRatings"][0]["votes"] = 2
    data["members"]["members"][0]["acuRatings"][0]["total"] = 2
    data["items"]["items"][0]["weight"] = 2
    result, _, _ = acquire(data)
    ratings = {
        (row["publisher_member_key"], row["metric_id"]): row for row in result.tables["scorecard_member_ratings"]
    }
    assert ratings["X000001", "annual:votes"]["value_text"] == "2"
    assert ratings["X000001", "annual:total"]["value_text"] == "2"
    assert ratings["X000001", "annual:rating"]["value_text"] == "72.125"
    assert len(result.tables["scorecard_member_item_results"]) == 2


def test_chamber_changes_do_not_erase_publisher_item_results():
    data = fixture()
    data["items"]["items"][0]["body"] = "S"
    history = deepcopy(data["members"]["members"][0]["history"][0])
    history["chamber"] = "senate"
    history["district"] = ""
    data["members"]["members"][0]["history"].append(history)
    result, _, _ = acquire(data)
    member = result.tables["scorecard_members"][0]
    assert member["chamber_text"] is None
    assert member["district"] is None
    assert member["state"] == "XY"
    assert len(json.loads(member["notes_text"])["history"]) == 2
    assert len(result.tables["scorecard_member_item_results"]) == 2


def test_rc_citation_is_a_roll_reference_and_named_amendment_stays_literal():
    data = fixture()
    item = data["items"]["items"][0]
    item["billNumber"] = "RC 17"
    item["amendmentNumber"] = ""
    data["items"]["items"][1]["amendmentNumber"] = "Pastore Amd."
    result, _, _ = acquire(data)
    rows = result.tables["scorecard_items"]
    assert rows[0]["roll_number_text"] == "17"
    assert rows[0]["bill_citation_text"] is None
    assert json.loads(rows[0]["references_json"])[0]["citation_text"] == "RC 17"
    assert json.loads(rows[0]["references_json"])[0]["kind"] == "roll_call"
    assert rows[1]["amendment_citation_text"] == "Pastore Amd."
    assert rows[1]["roll_number_text"] is None
