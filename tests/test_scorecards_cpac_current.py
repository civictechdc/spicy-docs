"""Synthetic public CMS responses; publisher bytes and visitor tokens stay private."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import cpac_current as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

EDITION = reader.edition_for_year(2025)


def fixture():
    return json.loads((Path(__file__).parent / "fixtures/scorecards/cpac_current/synthetic.json").read_text())


def context(payload=None, *, change=None, status=200, policy="hash_only"):
    payload = deepcopy(payload or fixture())
    calls, captures, counts = [], [], {}

    def request(url, *, method, content, request_headers=None):
        kind = "index" if url == reader.INDEX else "bootstrap" if url == reader.BOOTSTRAP else "unknown"
        media = "text/html" if kind == "index" else "application/json"
        if url == reader.API:
            query = json.loads(content)
            kind = query["dataCollectionId"]
            source = payload["members" if kind == "PeopleDatabase" else "items"]
            offset, limit = query["query"]["paging"]["offset"], query["query"]["paging"]["limit"]
            rows = source[offset : offset + limit]
            result = {
                "dataItems": [{"id": row["_id"], "dataCollectionId": kind, "data": deepcopy(row)} for row in rows],
                "pagingMetadata": {
                    "count": len(rows),
                    "total": len(source),
                    "offset": offset,
                    "hasNext": offset + len(rows) < len(source),
                    "tooManyToCount": False,
                },
            }
        elif kind == "bootstrap":
            result = {"apps": {reader.APP_ID: {"accessToken": payload["token"]}}}
        elif kind == "index":
            result = {
                "appsWarmupData": {
                    "dataBinding": {
                        "dataStore": {
                            "recordsByCollectionId": {
                                "StateDatabase": {
                                    "us": {
                                        "stateId": "us",
                                        "stateName": "Congress",
                                        "currentRatingYear": payload["year"],
                                    }
                                }
                            }
                        }
                    }
                }
            }
        else:
            pytest.fail("Unexpected publisher endpoint")
        counts[kind] = counts.get(kind, 0) + 1
        if change:
            result = change(kind, counts[kind], result)
        body = result if isinstance(result, bytes) else json.dumps(result).encode()
        if kind == "index" and not isinstance(result, bytes):
            body = b'<script id="wix-warmup-data" type="application/json">' + body + b"</script>"
        calls.append((url, method, content, request_headers))
        return CapturedBodyResponse(
            url, url, status, media, "2026-10-04T00:00:00Z", body, method=method, request_body=content
        )

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": uuid4().hex}

    ctx = ScorecardContext(
        lambda url: request(url, method="GET", content=None), capture, fetch_request=request, evidence_policy=policy
    )
    return ctx, calls, captures


def acquire(payload=None, **kwargs):
    ctx, calls, captures = context(payload, **kwargs)
    return reader.acquire_scorecard(EDITION, ctx), calls, captures


def test_complete_current_scope_literals_absences_and_separate_actions():
    result, calls, captures = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == len(captures) == 7
    assert len(result.tables["scorecard_members"]) == 3
    assert len(result.tables["scorecard_member_ratings"]) == 6
    ratings = {(r["publisher_member_key"], r["metric_id"]): r for r in result.tables["scorecard_member_ratings"]}
    assert ratings["X000001", "annual:rating"]["value_text"] == "72.1250"
    assert ratings["X000002", "annual:rating"]["value_text"] == "0"
    assert ratings["X000003", "annual:rating"]["value_text"] is None
    assert ratings["X000002", "lifetime:rating"]["value_text"] is None
    assert not any(r["publisher_member_key"] == "X000004" for r in result.tables["scorecard_members"])
    ids = json.loads(result.tables["scorecard_members"][0]["identifiers_json"])
    assert ids == [
        {"scheme": "cpac", "value": "X000001"},
        {"scheme": "cpac_profile", "value": "SpeakerExample"},
        {"scheme": "wix_people", "value": "person-a"},
    ]
    items = result.tables["scorecard_items"]
    assert {r["roll_number_text"] for r in items} == {"17", "18"}
    assert {r["bill_citation_text"] for r in items} == {"H.R. 7"}
    assert len(result.tables["scorecard_metric_items"]) == 2
    assert all(
        r["weight_number"] is None and r["counts_toward_metric"] is None
        for r in result.tables["scorecard_metric_items"]
    )
    assert result.tables["scorecard_member_item_results"] == []
    counts = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["member_year_partitions"] == {"2024": 1, "2025": 3}
    assert counts["annual_values_absent"] == 1
    assert "synthetic-public-visitor-token" not in json.dumps(result.tables)


def test_source_selected_current_edition_only():
    ctx, _, _ = context()
    assert reader.list_scorecards(ctx) == (EDITION,)
    ctx, _, _ = context()
    with pytest.raises(ScorecardSourceError, match="current federal edition"):
        reader.acquire_scorecard(replace(EDITION, is_current=False), ctx)


def test_exact_publisher_header_scoping_and_read_only_bodies():
    _, calls, _ = acquire()
    for url, method, body, headers in calls:
        if url == reader.API:
            assert method == "POST"
            assert headers == {"Authorization": "synthetic-public-visitor-token", "Content-Type": "application/json"}
            query = json.loads(body)
            assert query["returnTotalCount"] is True
            assert query["query"]["filter"] in [
                {"peopleState": {"$eq": "Congress"}},
                {"billState": {"$eq": "Congress"}},
            ]
        else:
            assert method == "GET" and body is None and headers is None


def test_pagination_and_capture_attribution(monkeypatch):
    monkeypatch.setattr(reader, "PAGE_SIZE", 2)
    result, calls, _ = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 11
    roles = json.loads(result.tables["scorecard_snapshots"][0]["capture_roles_json"])
    assert any("members:page:1" in r["field_groups"] for r in roles)


@pytest.mark.parametrize("kind", ["index", "PeopleDatabase", "BillDatabase"])
def test_every_catalog_value_and_selected_edition_reread_is_required(kind):
    def change(target, number, data):
        if target == kind and number == 2:
            if target == "index":
                data["appsWarmupData"]["dataBinding"]["dataStore"]["recordsByCollectionId"]["StateDatabase"]["us"][
                    "currentRatingYear"
                ] = 2026
            else:
                data["dataItems"][0]["data"]["extra"] = "source changed"
        return data

    with pytest.raises(ScorecardSourceError, match="changed during"):
        acquire(change=change)


@pytest.mark.parametrize(
    "fault",
    [
        "count",
        "total",
        "next",
        "too_many",
        "wrong_collection",
        "wrong_scope",
        "duplicate",
        "wrong_id",
        "empty",
        "error",
        "bad_json",
    ],
)
def test_pagination_and_source_layout_refusals(fault):
    def change(kind, _, data):
        if kind != "PeopleDatabase":
            return data
        if fault == "count":
            data["pagingMetadata"]["count"] += 1
        if fault == "total":
            data["pagingMetadata"]["total"] += 1
        if fault == "next":
            data["pagingMetadata"]["hasNext"] = True
        if fault == "too_many":
            data["pagingMetadata"]["tooManyToCount"] = True
        if fault == "wrong_collection":
            data["dataItems"][0]["dataCollectionId"] = "BillDatabase"
        if fault == "wrong_scope":
            data["dataItems"][0]["data"]["peopleState"] = "Maine"
        if fault == "duplicate":
            data["dataItems"][1] = deepcopy(data["dataItems"][0])
        if fault == "wrong_id":
            data["dataItems"][0]["id"] = "unknown"
        if fault == "empty":
            return {}
        if fault == "error":
            return {"error": "refused"}
        if fault == "bad_json":
            return b'{"dataItems":[],"dataItems":[]}'
        return data

    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


@pytest.mark.parametrize(
    "fault",
    [
        "identity",
        "name",
        "title",
        "year",
        "future_year",
        "rating",
        "item_title",
        "item_year",
        "item_citation",
        "item_id",
        "item_target",
    ],
)
def test_semantic_drift_refuses_whole_scope(fault):
    data = fixture()
    if fault == "identity":
        data["members"][1]["ratingsMyCpacId"] = "X000001"
    if fault == "name":
        data["members"][0]["name"] = ""
    if fault == "title":
        data["members"][0]["title1"] = "Member"
    if fault == "year":
        data["members"][0]["currentRatingYear"] = 2025.5
    if fault == "future_year":
        data["members"][0]["currentRatingYear"] = 2026
    if fault == "rating":
        data["members"][0]["currentRating"] = "A+"
    if fault == "item_title":
        data["items"][0]["billSubTitle"] = "State legislature"
    if fault == "item_year":
        data["items"][0]["billYear"] = 2024
    if fault == "item_citation":
        data["items"][0]["billNumber"] = ""
    if fault == "item_id":
        data["items"][1]["billId"] = data["items"][0]["billId"]
    if fault == "item_target":
        data["items"][0]["conservativePosition"] = None
    with pytest.raises(ScorecardSourceError):
        acquire(data)


@pytest.mark.parametrize("status", [404, 403, 500])
def test_http_failure_never_becomes_zero_scorecards(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


def test_missing_public_token_is_preserved_as_refusal():
    with pytest.raises(ScorecardSourceError, match="token is unavailable"):
        acquire(change=lambda kind, _, data: {} if kind == "bootstrap" else data)


def test_full_public_byte_policy_refuses_bootstrap_before_network():
    ctx, calls, _ = context(policy="full")
    with pytest.raises(ScorecardSourceError, match="bootstrap requires"):
        reader.acquire_scorecard(EDITION, ctx)
    assert calls == []


def test_metadata_only_opaque_snapshot():
    result, _, _ = acquire(policy="metadata_only")
    validate_scorecard_bundle(result.tables)
    assert result.tables["scorecard_snapshots"][0]["methodology_digest"] is None
