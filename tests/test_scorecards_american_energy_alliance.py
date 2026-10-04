"""Publisher-selected POST pagination, literal observations and refusal behavior."""

import json
from copy import deepcopy
from dataclasses import replace
from urllib.parse import parse_qs

import pytest

from spicy_docs.sources.scorecards import american_energy_alliance as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError, key
from spicy_docs.transport.captured import CapturedBodyResponse

HTML = (
    '<html><body><select id="session"><option value="119">2025 - 2026</option></select>'
    '<script>var ajax_object={"ajax_url":"' + reader.API + '","action":"aea_datatable_action"};</script>'
    "<table><thead><tr><th>6 YEAR SCORE <span>sort</span></th></tr></thead></table></body></html>"
).encode()
METHOD = (
    b'<html><body><div class="default-content"><p>The American Energy Scorecard includes two different components, '
    b"which are weighted differently. Each co-sponsorship is worth three percentage points.</p>"
    b"<p>Literal unknown adjustment.</p></div></body></html>"
)


def fixture():
    house = [
        {"state": "CA", "district": "", "name": "Rep. A Example", "party": "D", "score": "94.0", "congID": "E000001"},
        {"state": "CA", "district": "2", "name": "Rep. B Example", "party": "R", "score": "0", "congID": "E000002"},
    ]
    senate = [
        {
            "state": "CA",
            "senate_class": "I",
            "name": "Sen. C Example",
            "party": "I",
            "score": "72",
            "full_term_score": 81,
            "congID": "E000003",
        }
    ]
    votes = {
        "house": [
            {
                "roll_call": "h111-2025",
                "vote_title": "H.J.Res. 35",
                "description": "Literal procedural action",
                "position": "Yes",
                "id": "vote1",
            }
        ],
        "senate": [
            {
                "roll_call": "Roll Call s162-2025",
                "vote_title": "Literal amendment",
                "description": "Native text",
                "position": "No",
                "id": "vote2",
            }
        ],
    }
    bills = {
        "house": [
            {
                "billNumber": "H.R. 1",
                "short_title": "Literal bill",
                "description": "Native co-sponsorship",
                "position": "Yes",
                "id": "bill1",
            }
        ],
        "senate": [],
    }
    actions = {}
    for chamber, members in (("house", house), ("senate", senate)):
        for member in members:
            actions[member["congID"], "member-votes"] = [dict(votes[chamber][0], repPosition="Not Voting")]
            actions[member["congID"], "member-votes"][0]["roll_call"] = votes[chamber][0]["roll_call"].upper()
            actions[member["congID"], "member-co-sponsorship"] = [dict(row, repPosition="No") for row in bills[chamber]]
    # The publisher does not disclose an action for this member; do not make one.
    actions["E000002", "member-votes"] = []
    return {"house": house, "senate": senate}, votes, bills, actions


def context(*, mutation=None, status=200):
    members, votes, bills, actions = fixture()
    captures, request_counts = [], {}

    def response(url, body, method="GET", content=None):
        return CapturedBodyResponse(
            url,
            url,
            status,
            "application/json" if method == "POST" else "text/html",
            "2026-10-04T00:00:00Z",
            body,
            method=method,
            request_body=content,
        )

    def fetch(url):
        body = METHOD if url == reader.ABOUT else HTML
        return response(url, body)

    def request(url, *, method, content, request_headers):
        assert url == reader.API and method == "POST"
        assert request_headers == {"Content-Type": "application/x-www-form-urlencoded"}
        query = {k: values[0] for k, values in parse_qs(content.decode(), keep_blank_values=True).items()}
        assert query["action"] == "aea_datatable_action" and query["congress"] == "119"
        table, chamber, member = query["table"], query.get("chamber"), query.get("congID")
        rows = (
            members[table]
            if table in reader.CHAMBERS
            else votes[chamber]
            if table == "chamber-votes"
            else bills[chamber]
            if table == "chamber-bills"
            else actions[member, table]
        )
        start, length = int(query["start"]), int(query["length"])
        data = {
            "draw": 1,
            "recordsTotal": str(len(rows)),
            "recordsFiltered": str(len(rows)),
            "data": deepcopy(rows[start : start + length]),
        }
        request_counts[content] = request_counts.get(content, 0) + 1
        if mutation:
            mutation(data, query, request_counts[content])
        return response(url, json.dumps(data).encode(), method, content)

    def capture(result, *, stage):
        captures.append((result, stage))
        return {"capture_id": "aea-" + str(len(captures))}

    return ScorecardContext(fetch, capture, fetch_request=request), captures


def test_complete_source_preserves_literally_and_does_not_fabricate_omitted_actions():
    ctx, captures = context()
    assert reader.list_scorecards(ctx) == (reader.EDITION,)
    result = reader.acquire_scorecard(reader.EDITION, ctx)
    tables = result.tables
    assert len(tables["scorecard_members"]) == 3
    assert len(tables["scorecard_member_ratings"]) == 4
    assert len(tables["scorecard_items"]) == 3
    assert len(tables["scorecard_member_item_results"]) == 4
    assert [row["value_text"] for row in tables["scorecard_member_ratings"]] == ["94.0", "0", "72", "81"]
    assert tables["scorecard_members"][0]["district"] == ""
    assert json.loads(tables["scorecard_members"][0]["identifiers_json"])[0]["value"] == "E000001"
    assert {row["result_text"] for row in tables["scorecard_member_item_results"]} == {"Not Voting", "No"}
    assert all(row["contribution_number"] is None for row in tables["scorecard_member_item_results"])
    assert all(row["weight_number"] is None for row in tables["scorecard_metric_items"])
    assert len(tables["scorecard_metric_components"]) == 4
    assert all(row["weight_number"] is None for row in tables["scorecard_metric_components"])
    six_year = next(row for row in tables["scorecard_metrics"] if row["metric_id"] == "senate:six_year")
    assert json.loads(six_year["periods_json"])[0]["period_text"] == "6 YEAR SCORE"
    assert not any(row["metric_id"] == "senate:six_year" for row in tables["scorecard_metric_items"])
    assert not any("average" in row["metric_id"] for row in tables["scorecard_member_ratings"])
    assert tables["scorecards"][0]["congress_text"] == "119"
    house_vote = next(row for row in tables["scorecard_items"] if row["publisher_item_id"] == "vote1")
    assert any(ref["citation_text"] == "H.J.Res. 35" for ref in json.loads(house_vote["references_json"]))
    snapshot = tables["scorecard_snapshots"][0]
    assert json.loads(snapshot["source_declared_counts_json"])[key("house", "E000002", "member-votes")] == 0
    assert any(result.method == "POST" for result, _ in captures)


def test_complete_pagination_uses_disjoint_primary_capture_groups(monkeypatch):
    monkeypatch.setattr(reader, "PAGE_SIZE", 1)
    ctx, _ = context()
    result = reader.acquire_scorecard(reader.EDITION, ctx)
    assert len(result.tables["scorecard_members"]) == 3
    groups = json.loads(result.tables["scorecard_snapshots"][0]["capture_roles_json"])
    primary = [group for role in groups if role["role"] == "primary" for group in role["field_groups"]]
    assert len(primary) == len(set(primary))


@pytest.mark.parametrize(
    "problem",
    [
        "empty-chamber",
        "filtered",
        "truncated",
        "duplicate",
        "unknown-field",
        "non-text",
        "boolean-count",
        "draw",
        "negative-six-year",
        "unknown-item",
        "target-mismatch",
        "roll-mismatch",
        "reread-change",
        "partial-page",
    ],
)
def test_incomplete_ambiguous_or_changed_inputs_refuse(problem, monkeypatch):
    if problem == "partial-page":
        monkeypatch.setattr(reader, "PAGE_SIZE", 1)

    def mutation(data, query, repeat):
        table = query["table"]
        if table == "house":
            if problem == "empty-chamber":
                data.update(recordsTotal="0", recordsFiltered="0", data=[])
            elif problem == "filtered":
                data["recordsFiltered"] = "1"
            elif problem == "truncated":
                data["data"].pop()
            elif problem == "duplicate":
                data["data"][1] = deepcopy(data["data"][0])
            elif problem == "unknown-field":
                data["data"][0]["other"] = "new field"
            elif problem == "non-text":
                data["data"][0]["score"] = 94
            elif problem == "boolean-count":
                data["recordsTotal"] = True
            elif problem == "draw":
                data["draw"] = 2
            elif problem == "reread-change" and repeat > 1:
                data["data"][0]["score"] = "93"
            elif problem == "partial-page" and query["start"] == "1":
                data["recordsTotal"] = data["recordsFiltered"] = "3"
        elif table == "senate" and problem == "negative-six-year":
            data["data"][0]["full_term_score"] = -1
        elif table == "member-votes" and query["congID"] == "E000001":
            if problem == "unknown-item":
                data["data"][0]["id"] = "missing"
            elif problem == "target-mismatch":
                data["data"][0]["position"] = "No"
            elif problem == "roll-mismatch":
                data["data"][0]["roll_call"] = "H112-2025"

    ctx, _ = context(mutation=mutation)
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(reader.EDITION, ctx)


@pytest.mark.parametrize("status", [404, 500])
def test_http_failure_never_becomes_an_empty_edition(status):
    ctx, _ = context(status=status)
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        reader.list_scorecards(ctx)


def test_unreviewed_congress_refuses():
    ctx, _ = context()
    with pytest.raises(ScorecardSourceError, match="explicit 119th"):
        reader.acquire_scorecard(replace(reader.EDITION, congress="118"), ctx)


def test_publisher_trailing_cache_comment_is_valid_complete_html():
    ctx, _ = context()
    original = ctx.fetch
    ctx.fetch = lambda url: replace(original(url), body=original(url).body + b"\n<!-- publisher cache statistics -->\n")
    assert reader.list_scorecards(ctx) == (reader.EDITION,)
    assert reader.acquire_scorecard(reader.EDITION, ctx).tables["scorecard_members"]


def test_truncated_html_refuses_before_any_api_reads():
    ctx, captures = context()
    original = ctx.fetch
    ctx.fetch = lambda url: replace(original(url), body=HTML.removesuffix(b"</html>"))
    with pytest.raises(ScorecardSourceError, match="incomplete HTML"):
        reader.list_scorecards(ctx)
    assert len(captures) == 1
