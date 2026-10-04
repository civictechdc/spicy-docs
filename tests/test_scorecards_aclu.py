"""Synthetic source fixtures exercise ACLU fidelity, completeness and refusal boundaries."""

import base64
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.sources.scorecards import aclu
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

FIXTURE = Path(__file__).parent / "fixtures/scorecards/aclu/synthetic.json"
SCRIPT = "https://www.aclu.org/wp-content/plugins/aclu-scorecards/dist/assets/js/main.js?ver=synthetic"


def html(data):
    encoded = base64.b64encode(json.dumps(data).encode()).decode()
    return (
        '<html><body><h1>Congressional Scorecards</h1><div id="aclu-scorecards-app" data-legislators="'
        + encoded
        + '"></div><script src="'
        + SCRIPT
        + '"></script></body></html>'
    ).encode()


def context(*, mutate=None, repeat=None, status=200, script=None):
    source = json.loads(FIXTURE.read_text())
    if mutate:
        mutate(source)
    index = {field: source[field] for field in ("legislators", "bills")}
    bodies = {aclu.INDEX: [html(index), html(index)], SCRIPT: [script or "\n".join(aclu.DISPLAY_RULES).encode()] * 2}
    for detail in source["details"]:
        data = {"legislators": [detail], "bills": source["bills"]}
        again = deepcopy(data)
        if repeat:
            repeat(again)
        bodies[aclu.INDEX + "?legislator=" + detail["id"]] = [html(data), html(again)]
    sequence = []

    def fetch(url):
        sequence.append(url)
        return CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00Z", bodies[url].pop(0))

    captures = []

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "synthetic-" + str(len(captures))}

    return ScorecardContext(fetch, capture), sequence


def acquire(**kwargs):
    ctx, sequence = context(**kwargs)
    return aclu.acquire_scorecard(aclu.EDITION, ctx), sequence


def test_complete_source_preserves_percentage_counts_compound_citations_and_ungraded_delegate():
    result, requests = acquire()
    tables = result.tables
    assert len(requests) == 10
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_items"]) == 9
    assert len(tables["scorecard_member_item_results"]) == 9
    assert len(tables["scorecard_member_ratings"]) == 8
    percents = [row for row in tables["scorecard_member_ratings"] if row["metric_id"] == "alignment-percent"]
    assert [(row["value_text"], row["value_number"]) for row in percents] == [("12%", "12"), ("0%", "0")]
    house = tables["scorecard_members"][1]
    assert house["district"] == "23"
    assert json.loads(house["notes_text"])["detail_context"]["district"] == "1257"
    assert json.loads(house["identifiers_json"]) == [{"scheme": "quorum", "value": "2002"}]
    delegate = tables["scorecard_members"][2]
    assert json.loads(delegate["notes_text"])["index"]["total_votes"] is None
    assert json.loads(delegate["notes_text"])["detail_context"]["total_votes"] == 0
    compound = tables["scorecard_items"][-1]
    assert compound["amendment_citation_text"] is None
    assert [row["citation_text"] for row in json.loads(compound["references_json"])] == [
        "S.Amdt. 2814",
        "H.R. 1",
        "S.Amdt. 2360",
    ]
    assert compound["roll_number_text"] is None
    assert compound["chamber_text"] is None
    assert compound["item_date_text"] == "2026-05-21"
    assert tables["scorecards"][0]["year_text"] is None
    assert tables["scorecards"][0]["publisher_edition_key"] is None


def test_missing_catalog_grid_is_retained_without_fabricating_member_rows():
    def mutate(source):
        source["details"][0]["votes"].pop()
        source["details"][0]["total_votes"] = 7
        source["legislators"][0]["total_votes"] = "7"

    result, _ = acquire(mutate=mutate)
    assert len(result.tables["scorecard_items"]) == 9
    assert len(result.tables["scorecard_member_item_results"]) == 8
    counts = json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"])
    assert counts["items_without_disclosed_results"] == ["8"]


def test_nonvote_is_literal_and_excluded_without_a_fabricated_zero_vote():
    def mutate(source):
        source["details"][0]["votes"][-1].update(vote="other", aligned="did not vote")
        source["details"][0]["total_votes"] = 7
        source["legislators"][0]["total_votes"] = "7"

    result, _ = acquire(mutate=mutate)
    row = result.tables["scorecard_member_item_results"][7]
    assert row["action_text"] == "other"
    assert row["result_text"] == "did not vote"
    assert row["counts_toward_metric"] == "false"
    assert row["eligibility_text"] == "Not counted in scorecard."
    assert row["contribution_number"] is None


@pytest.mark.parametrize(
    "case",
    [
        "counter",
        "identity",
        "duplicate-item",
        "duplicate-member",
        "unknown-vote",
        "mismatched-vote",
        "duplicate-vote",
        "missing-vote",
        "unknown-field",
        "district-type",
        "counter-type",
    ],
)
def test_changed_or_incomplete_native_source_refuses(case):
    def mutate(source):
        if case == "counter":
            source["details"][0]["total_votes"] = 9
        elif case == "identity":
            source["details"][0]["quorum_id"] = "99999"
        elif case == "duplicate-item":
            source["bills"].append(deepcopy(source["bills"][0]))
        elif case == "duplicate-member":
            source["legislators"].append(deepcopy(source["legislators"][0]))
        elif case == "unknown-vote":
            source["details"][0]["votes"][0]["vote"] = "present"
        elif case == "mismatched-vote":
            source["details"][0]["votes"][0]["title"] = "Changed title"
        elif case == "duplicate-vote":
            source["details"][0]["votes"].append(deepcopy(source["details"][0]["votes"][0]))
        elif case == "missing-vote":
            source["details"][0]["votes"].pop()
        elif case == "unknown-field":
            source["legislators"][0]["undisclosed_metric"] = "new"
        elif case == "district-type":
            source["legislators"][1]["district"] = 1257
        elif case == "counter-type":
            source["details"][0]["total_votes"] = True

    with pytest.raises(ScorecardSourceError):
        acquire(mutate=mutate)


def test_stable_reread_rejects_changed_member_results():
    def repeat(data):
        data["legislators"][0]["total_votes"] += 1

    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        acquire(repeat=repeat)


@pytest.mark.parametrize("status", [404, 429, 500])
def test_http_refusal_is_not_empty_edition(status):
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        acquire(status=status)


def test_source_renderer_drift_refuses_percentage_conversions():
    renderer = "\n".join(aclu.DISPLAY_RULES).replace("Math.floor", "Math.round").encode()
    with pytest.raises(ScorecardSourceError, match="display rule changed"):
        acquire(script=renderer)


def test_truncated_html_and_invalid_bootstrap_refuse():
    ctx, _ = context()
    fetch = ctx.fetch
    ctx.fetch = lambda url: replace(fetch(url), body=b'<html><div id="aclu-scorecards-app" data-legislators="invalid">')
    with pytest.raises(ScorecardSourceError, match="incomplete"):
        aclu.acquire_scorecard(aclu.EDITION, ctx)
    ctx, _ = context()
    fetch = ctx.fetch
    ctx.fetch = lambda url: replace(
        fetch(url), body=b'<html><div id="aclu-scorecards-app" data-legislators="invalid"></div></html>'
    )
    with pytest.raises(ScorecardSourceError, match="base64"):
        aclu.acquire_scorecard(aclu.EDITION, ctx)


def test_discovery_only_admits_reviewed_current_edition():
    ctx, _ = context()
    assert aclu.list_scorecards(ctx) == [aclu.EDITION]
    ctx, _ = context()
    with pytest.raises(ScorecardSourceError, match="119th Congress"):
        aclu.acquire_scorecard(replace(aclu.EDITION, congress="118"), ctx)
