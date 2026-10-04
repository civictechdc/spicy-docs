"""Explicit AWI profile scopes preserve actions, native blanks, and literal source name conflicts."""

import json
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import awi, awi_profile
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures/scorecards"


def source(name, family="awi_profile"):
    return (FIXTURES / family / (name + ".html")).read_bytes()


def run(*, chamber="House", change=None, policy="hash_only", status=200, listing=False):
    calls = []
    counts = {}

    def fetch(url):
        calls.append(url)
        counts[url] = counts.get(url, 0) + 1
        if url == awi.INDEX:
            body = source("catalog", "awi")
        elif "/membercompassionindex?" in url:
            body = source(chamber.lower(), "awi")
        elif "/votes/detail/id/" in url:
            body = source("vote-701")
        else:
            identifier = url.split("/mbr_id/")[1].split("?")[0]
            body = source("member-" + identifier)
        if change:
            body = change(url, counts[url], body)
        return CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, evidence_policy=policy)
    reader = awi_profile.AWIProfileReader()
    if listing:
        return reader.list_scorecards(context), calls
    edition = awi_profile._choices(type("Document", (), {"body": source("catalog", "awi")})())[
        0 if chamber == "House" else 1
    ]
    return reader.acquire_scorecard(edition, context), calls


def test_profiles_preserve_native_current_and_historical_values_and_action_types():
    result, calls = run()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 11
    assert result.scorecard_id == "animal_welfare_institute:119-House-profiles"
    assert result.tables["scorecards"][0]["timespan_text"] == "119th Congress (2025 - 2026)"
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["94%", "82%", "-5%"]
    assert [m["period_text"] for m in result.tables["scorecard_metrics"]] == ["119th Congress", "118th Congress"]
    assert [m["is_primary"] for m in result.tables["scorecard_metrics"]] == ["true", "false"]
    assert [m["chamber_text"] for m in result.tables["scorecard_metrics"]] == ["House", None]
    items = result.tables["scorecard_items"]
    assert len(items) == 3 and all(i["title"] != "Unrelated biographical bill" for i in items)
    vote = next(i for i in items if i["item_kind_text"] == "Votes")
    assert (vote["roll_number_text"], vote["session_text"], vote["bill_citation_text"]) == ("93", "2", "H R 113")
    assert vote["publisher_position_text"] == "Vote Result Opposed Our Position"
    monitored = next(i for i in items if i["publisher_item_id"] == "602")
    assert monitored["publisher_position_text"] == "We are monitoring this bill"
    assert all(
        i["counts_toward_metric"] is None and i["weight_number"] is None
        for i in result.tables["scorecard_metric_items"]
    )
    results = result.tables["scorecard_member_item_results"]
    assert len(results) == 5
    assert {r["action_text"] for r in results} >= {
        "Legislator sponsored this bill",
        "Legislator cosponsored this bill",
        "Legislator voted Nay",
    }
    assert next(r for r in results if r["item_id"] == "vote:701")["result_text"] == "Voted With Us"
    member = result.tables["scorecard_members"][1]
    assert json.loads(member["notes_text"])["disclosed_vote_count"] == 0
    assert json.loads(member["notes_text"])["comments"] == ["A source-stated non-voting member comment."]


def test_senate_empty_vote_module_and_source_name_encoding_conflict_are_preserved():
    result, calls = run(chamber="Senate")
    assert len(calls) == 7
    member = result.tables["scorecard_members"][0]
    assert member["member_name"] == "Sen. Example Luján;"
    assert json.loads(member["notes_text"])["aggregate_member_name"] == "Sen. Example Luj&aacute;n"
    assert json.loads(member["notes_text"])["disclosed_vote_count"] == 0
    assert member["identifiers_json"] == "[]"


def test_explicit_did_not_vote_retains_null_outcome():
    def change(url, count, body):
        return body.replace(b"Legislator voted Nay", b"Legislator did not vote").replace(
            b'<div class="congressweb-vote-footer-content-item-second">Voted With Us</div>', b""
        )

    result, _ = run(change=change)
    vote = next(r for r in result.tables["scorecard_member_item_results"] if r["item_id"] == "vote:701")
    assert vote["action_text"] == "Legislator did not vote" and vote["result_text"] is None
    assert vote["eligibility_text"] is None and vote["reason_text"] is None


def test_profiles_catalog_is_explicitly_current_cohort_only():
    editions, _ = run(listing=True)
    assert [e.edition_id for e in editions] == ["119-House-profiles", "119-Senate-profiles"]


@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_source_http_errors_refuse_whole_snapshot(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        run(status=status)


@pytest.mark.parametrize(
    "failure",
    [
        "identity",
        "current_rating",
        "missing_module",
        "wrong_period",
        "unknown_bill_action",
        "unknown_bill_position",
        "duplicate_item",
        "duplicate_history",
        "unknown_vote_action",
        "missing_vote_result",
        "wrong_roll_congress",
        "changed_profile",
        "changed_vote",
        "shared_item_conflict",
        "truncated",
        "shared_period_conflict",
    ],
)
def test_missing_conflicting_or_changed_originals_refuse(failure):
    def change(url, count, body):
        if "/mbr_id/501?" in url:
            if failure == "identity":
                return body.replace(b"(R-AL-01)", b"(R-TX-01)")
            if failure == "current_rating":
                return body.replace(b"94%", b"93%")
            if failure == "missing_module":
                return body.replace(b"Votes for the", b"Other module for the")
            if failure == "wrong_period":
                return body.replace(b"Votes for the 119th", b"Votes for the 118th")
            if failure == "unknown_bill_action":
                return body.replace(b"Legislator cosponsored this bill", b"unknown action")
            if failure == "unknown_bill_position":
                return body.replace(b"We are monitoring this bill", b"unknown position")
            if failure == "duplicate_item":
                return body.replace(b"/bills/detail/id/602", b"/bills/detail/id/601")
            if failure == "duplicate_history":
                return body.replace(b"118", b"119")
            if failure == "unknown_vote_action":
                return body.replace(b"Legislator voted Nay", b"unknown action")
            if failure == "missing_vote_result":
                return body.replace(
                    b'<div class="congressweb-vote-footer-content-item-second">Voted With Us</div>', b""
                )
            if failure == "changed_profile" and count == 2:
                return body.replace(b"82%", b"83%")
            if failure == "truncated":
                return body.replace(b"</html>", b"")
        if "/votes/detail/id/" in url:
            if failure == "wrong_roll_congress":
                return body.replace(b"119th", b"118th")
            if failure == "changed_vote" and count == 2:
                return body.replace(b"On Passage", b"Other Question")
        if "/mbr_id/502?" in url and failure == "shared_item_conflict":
            return body.replace(b"We support this bill", b"We oppose this bill")
        if "/mbr_id/502?" in url and failure == "shared_period_conflict":
            return body.replace(b"2025 - 2026", b"2027 - 2028")
        return body

    with pytest.raises(ScorecardSourceError):
        run(change=change)


@pytest.mark.parametrize("listing", [False, True])
def test_full_public_bytes_require_established_rights(listing):
    with pytest.raises(ScorecardSourceError, match="redistribution rights"):
        run(policy="full", listing=listing)


def test_historical_aggregate_is_not_claimed_as_current_profile_population():
    edition = awi_profile._choices(type("Document", (), {"body": source("catalog", "awi")})())[0]
    context = ScorecardContext(lambda url: None, lambda response, *, stage: {})
    with pytest.raises(ScorecardSourceError, match="exact publisher query"):
        awi_profile.acquire_scorecard(replace(edition, congress="118"), context)


def test_member_and_item_identifiers_stay_stable_between_snapshots():
    first, _ = run()
    second, _ = run()
    for table, field in [("scorecard_members", "publisher_member_key"), ("scorecard_items", "item_id")]:
        assert [r[field] for r in first.tables[table]] == [r[field] for r in second.tables[table]]
