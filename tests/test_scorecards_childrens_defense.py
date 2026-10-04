"""Synthetic source HTML covers complete scope, misleading IDs and repeated actions."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import childrens_defense as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURES = Path(__file__).parent / "fixtures/scorecards/childrens_defense"


def acquire(*, change=None, status=None, request_budget=2000, listing=False):
    calls, occurrences = [], Counter()
    people = json.loads((FIXTURES / "members.json").read_text())

    def fetch(url):
        calls.append(url)
        occurrences[url] += 1
        path = urlsplit(url).path
        if path == "/legislative-report-card/":
            stem = "page-2" if urlsplit(url).query else "page-1"
        elif url == reader.METHOD:
            stem = "methodology"
        elif url == reader.BILLS:
            stem = "bills"
        else:
            selected = next(p for p in people if path == "/member_profile/" + p["slug"] + "/")
            stem = "member-" + selected["post"]
        body = (FIXTURES / (stem + ".html")).read_bytes()
        if change:
            body = change(stem, occurrences[url], body)
        code = status(stem) if status else 200
        return CapturedBodyResponse(url, url, code, "text/html", "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(
        fetch, lambda response, *, stage: {"capture_id": uuid4().hex}, max_requests=request_budget
    )
    result = reader.list_scorecards(context) if listing else reader.acquire_scorecard(reader.EDITION, context)
    return result, calls


def test_complete_snapshot_preserves_native_grades_components_and_source_period_conflict():
    result, calls = acquire()
    validate_scorecard_bundle(result.tables)
    assert len(calls) == 14
    assert result.scorecard_id == "childrens_defense:117"
    edition = result.tables["scorecards"][0]
    assert edition["congress_text"] == "117" and edition["timespan_text"] == "During the 117th Congress"
    assert [p["congress_text"] for p in json.loads(edition["periods_json"])] == ["118", "117"]
    members = result.tables["scorecard_members"]
    assert [m["member_name"] for m in members] == ["Q. Avery", "R. Blake", "S. Casey"]
    assert members[-1]["district"] == "At-Large" and members[1]["district"] is None
    assert all(json.loads(m["identifiers_json"])[0]["scheme"] == "cdf_wp_post_id" for m in members)
    ratings = result.tables["scorecard_member_ratings"]
    assert len(ratings) == 18
    grades = [r for r in ratings if r["metric_id"] == "grade"]
    assert [r["value_text"] for r in grades] == ["A", "L", "F"]
    assert all(r["value_number"] is None for r in grades)
    assert (
        json.loads(next(r for r in ratings if r["metric_id"] == "combined")["notes_text"])["source_label_text"]
        == "Bill Sponsored or Cosponsored"
    )
    assert result.tables["scorecard_snapshots"][0]["evidence_policy"] == "hash_only"


def test_repeated_combined_actions_and_misleading_html_bill_ids_remain_literal():
    result, _ = acquire()
    actions = result.tables["scorecard_member_item_results"]
    assert len(actions) == 9 and len({r["result_id"] for r in actions}) == 9
    assert actions[0]["action_text"] == "voted for and co-sponsored"
    assert actions[1]["result_text"] == actions[2]["result_text"]
    assert all(r["contribution_number"] is None and r["counts_toward_metric"] is None for r in actions)
    items = result.tables["scorecard_items"]
    legacy = next(r for r in items if r["publisher_item_id"] == "hr5")
    assert legacy["bill_citation_text"] == "H.R.4974"
    reference = json.loads(legacy["references_json"])[0]
    assert reference["citation_text"].endswith("/house-bill/4974") and reference["bill_citation_text"] == "H.R.4974"
    assert all(i["roll_number_text"] is None for i in items)
    assert (
        next(i for i in items if i["item_id"] == "catalog:H.R.5")["publisher_position_text"]
        == "publicly endorsed by CDF"
    )
    assert next(i for i in items if i["item_id"] == "catalog:H.R.1")["publisher_position_text"] is None


def test_named_listing_checks_source_scope():
    editions, calls = acquire(listing=True)
    assert editions == (reader.EDITION,) and len(calls) == 1


@pytest.mark.parametrize("code", [403, 404, 429, 500])
def test_source_failure_preserves_prior_scope(code):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=lambda stem: code if stem == "member-2" else 200)


@pytest.mark.parametrize("kind", ["directory", "profile", "catalog", "methodology"])
def test_full_semantic_reread_detects_source_changes(kind):
    def change(stem, occurrence, body):
        if occurrence != 2:
            return body
        if kind == "directory" and stem == "page-1":
            return body.replace(b"2023 Q1", b"2023 Q2")
        if kind == "profile" and stem == "member-2":
            return body.replace(b"Synthetic other bill", b"Changed other bill")
        if kind == "catalog" and stem == "bills":
            return body.replace(b"Synthetic second bill", b"Changed bill")
        if kind == "methodology" and stem == "methodology":
            return body.replace(b"Committee actions", b"Other activity")
        return body

    with pytest.raises(ScorecardSourceError, match="changed during"):
        acquire(change=change)


@pytest.mark.parametrize(
    "kind",
    [
        "wrong_page",
        "missing_next",
        "duplicate_member",
        "facet_disagreement",
        "wrong_congress",
        "profile_identity",
        "summary_disagreement",
        "missing_actions_container",
        "unknown_action",
        "wrong_bill_congress",
        "missing_bill_label",
        "challenge_page",
    ],
)
def test_incomplete_or_changed_source_shapes_refuse(kind):
    def change(stem, occurrence, body):
        if stem == "page-1":
            if kind == "missing_next":
                return body.replace(b'class="next page-numbers"', b'class="lost"')
            if kind == "facet_disagreement":
                return body.replace(b'data-sf-count="2"', b'data-sf-count="3"', 1)
            if kind == "challenge_page":
                return b"<html><body>Public-site challenge</body></html>"
        if stem == "page-2":
            if kind == "wrong_page":
                return body.replace(b">2</span>", b">1</span>")
            if kind == "duplicate_member":
                return body.replace(b"cl-layout__item--id-3", b"cl-layout__item--id-1")
        if stem == "member-1":
            if kind == "wrong_congress":
                return body.replace(b"During the 117th", b"During the 118th")
            if kind == "profile_identity":
                return body.replace(b"post-1", b"post-999")
            if kind == "summary_disagreement":
                return body.replace(b"cosponsored 1 bill", b"cosponsored 2 bills")
            if kind == "missing_actions_container":
                return body.replace(b'class="cdfendorse"', b'class="lost"')
            if kind == "unknown_action":
                return body.replace(b"bill co-sponsored", b"bill committee-vote")
            if kind == "wrong_bill_congress":
                return body.replace(b"117th-congress/house-bill", b"118th-congress/house-bill")
        if stem == "bills" and kind == "missing_bill_label":
            return body.replace(b"H.R.5", b"Unknown")
        return body

    with pytest.raises(ScorecardSourceError):
        acquire(change=change)


def test_request_budget_and_wrong_edition_refuse():
    with pytest.raises(ScorecardSourceError, match="budget"):
        acquire(request_budget=5)
    with pytest.raises(ScorecardSourceError, match="explicit reviewed"):
        reader.acquire_scorecard(replace(reader.EDITION, congress="118"), None)
