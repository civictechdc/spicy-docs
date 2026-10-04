"""Native Congress filters, declared completeness, unknown labels and source score periods."""

import json
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import new_american as reports
from spicy_docs.sources.scorecards import new_american_roster as roster
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, validate_scorecard_bundle
from spicy_docs.transport.captured import CapturedBodyResponse


def page(session="14", *, missing_score=False):
    selected = "119th Congress" if session == "14" else "118th Congress"
    fs, fg = ("", "NA") if missing_score else ("99", "A")
    options = "".join(
        f'<option value="{sid}" data-session-id="{sid}" {"selected" if sid == session else ""}>{label}</option>'
        for sid, label in [("14", "119th Congress"), ("13", "118th Congress")]
    )
    html = f'<html><select name="session">{options}</select><select name="state"><option value="ky">Kentucky</option></select>'
    html += f'<div id="fi-legislators-grid" data-total="1" data-session-name="{selected}"><div class="fi-legislator-card-wrapper" data-index="0"><a class="lc" data-lid="1414" href="https://freedomindex.us/legislator/1414/" data-fs="{fs}" data-fg="{fg}" data-ss="100" data-sg="A">'
    html += '<div class="lc-name">Native Member</div><div class="lc-office">House</div><div class="lc-district">Kentucky 4th District</div><div class="lc-district">Republican</div></a></div></div>'
    html += '<script type="application/json" id="fi-list-tag-names">{"1":"Abortion"}</script><script type="application/json" id="fi-legislators-score-issues">{"1414":{"1":{"s":100,"g":"A"},"11":{"s":7,"g":"F"}}}</script>'
    return (html + "<script>var defaultSessionId = '14';</script></html>").encode()


def run(*, session="14", missing_score=False, change=None):
    sources = {
        roster.INDEX: page(),
        reports.ABOUT: b"<html><div><h3>The Scoring</h3><p>constitutional votes; five votes; lifetime; did not vote.</p></div></html>",
        roster.INDEX + "session/" + session + "/": page(session, missing_score=missing_score),
    }
    seen, calls = {}, []

    def fetch(url):
        seen[url] = seen.get(url, 0) + 1
        calls.append(url)
        body = sources[url]
        if change:
            body = change(url, seen[url], body)
        return CapturedBodyResponse(url, url, 200, "text/html", "2026-10-04T00:00:00Z", body)

    context = ScorecardContext(fetch, lambda *a, **k: {"capture_id": str(uuid4())})
    editions = roster.list_scorecards(context)
    edition = next(e for e in editions if e.edition_id.endswith(":" + session))
    return roster.acquire_scorecard(edition, context), calls


def test_native_scores_and_unlabeled_issue_ids_survive_without_grade_conversion():
    result, calls = run()
    validate_scorecard_bundle(result.tables)
    metrics = {m["metric_id"]: m for m in result.tables["scorecard_metrics"]}
    assert metrics["fs"]["period_text"] == "lifetime"
    assert metrics["ss"]["period_text"] == "119th Congress"
    assert metrics["issue:11:s"]["name"] is None
    assert metrics["issue:11:s"]["period_text"] is None
    ratings = {r["metric_id"]: r for r in result.tables["scorecard_member_ratings"]}
    assert ratings["fs"]["value_text"] == "99" and ratings["fs"]["value_number"] == "99"
    assert ratings["fg"]["value_text"] == "A" and ratings["fg"]["value_number"] is None
    assert ratings["issue:11:s"]["value_text"] == "7"
    assert result.tables["scorecard_members"][0]["district"] == "4th District"
    assert not result.tables["scorecard_items"] and not result.tables["scorecard_member_item_results"]
    assert len(calls) == 7


def test_historical_roster_context_does_not_turn_current_cumulative_score_into_historical_score():
    result, _ = run(session="13")
    assert result.tables["scorecards"][0]["congress_text"] == "118"
    assert result.tables["scorecards"][0]["session_text"] is None
    metric = next(m for m in result.tables["scorecard_metrics"] if m["metric_id"] == "fs")
    assert metric["period_text"] == "lifetime" and metric["cohort_text"] == "118th Congress"


def test_filtered_native_page_can_set_its_reset_default_to_the_selected_historical_filter():
    def source_reset_default(url, count, body):
        return (
            body.replace(b"var defaultSessionId = '14'", b"var defaultSessionId = '13'")
            if "/session/13/" in url
            else body
        )

    result, _ = run(session="13", change=source_reset_default)
    assert result.tables["scorecards"][0]["congress_text"] == "118"


def test_native_na_is_normalized_without_numeric_grade_or_omitted_member():
    result, _ = run(missing_score=True)
    values = {r["metric_id"]: r for r in result.tables["scorecard_member_ratings"]}
    assert values["fs"]["value_text"] is None and values["fs"]["value_number"] is None
    assert values["fg"]["value_text"] == "N/A"
    assert values["fg"]["notes_text"] == '{"native_attribute_value":"NA"}'
    assert len(result.tables["scorecard_members"]) == 1


@pytest.mark.parametrize(
    "before,after",
    [
        (b'data-total="1"', b'data-total="2"'),
        (b'data-index="0"', b'data-index="1"'),
        (b'data-lid="1414"', b'data-lid="1415"'),
        (b'"1414":{"1"', b'"1415":{"1"'),
        (b'"s":7', b'"s":false'),
    ],
)
def test_native_member_count_identity_json_and_numeric_drift_refuse(before, after):
    def altered(url, count, body):
        return body.replace(before, after) if "/session/" in url else body

    with pytest.raises(ScorecardSourceError):
        run(change=altered)


def test_http_200_wrong_filter_is_not_a_historical_snapshot():
    def ignored(url, count, body):
        return page() if "/session/13/" in url else body

    with pytest.raises(ScorecardSourceError, match="requested native Congress"):
        run(session="13", change=ignored)


def test_changed_final_issue_score_refuses_whole_roster():
    def changed(url, count, body):
        return body.replace(b'"s":7', b'"s":8') if "/session/" in url and count == 2 else body

    with pytest.raises(ScorecardSourceError, match="changed during acquisition"):
        run(change=changed)


def test_source_lifetime_and_session_scores_can_differ_without_reproduction():
    result, _ = run()
    ratings = {r["metric_id"]: r for r in result.tables["scorecard_member_ratings"]}
    assert ratings["fs"]["value_text"] != ratings["ss"]["value_text"]
    assert all(r["value_number"] is None for k, r in ratings.items() if k.endswith("g"))
    assert json.loads(result.tables["scorecard_snapshots"][0]["source_declared_counts_json"]) == {"members": 1}
