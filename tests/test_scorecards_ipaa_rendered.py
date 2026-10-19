"""Tiny complete rendered captures; no browser, source acquisition or formula."""

import json
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from typing import Any
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import get_adapter
from spicy_docs.sources.scorecards import ipaa_momentum as native
from spicy_docs.sources.scorecards import ipaa_rendered as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def page(number, identity, name, score):
    row = f'<tr data-key="{identity}"><td><a href="/my-government/my-officials/results/{identity}">{name}</a></td><td>Party</td><td>CA</td><td>Yea</td><td>Did Not Vote</td><td>{score}</td></tr>'
    headings = [
        "Name Preferred Position:",
        "Party",
        "State",
        "Position HR1 ? Yea",
        "Position HJRes35 ? Yea",
        "Session Score",
    ]
    html = "<main><h1>Voting Records</h1><span>Total 2 legislators</span><table><thead><tr>"
    html += "".join(f"<th>{h}</th>" for h in headings) + "</tr></thead><tbody>" + row + "</tbody></table><nav>"
    html += f'<li aria-label="pagination item {number} active">{number}</li>'
    html += '<li aria-label="previous page button"' + (' aria-disabled="true"' if number == 1 else "") + "></li>"
    html += (
        '<li aria-label="next page button"' + (' aria-disabled="true"' if number == 2 else "") + "></li></nav></main>"
    )
    return {
        "observed_at": "2026-10-19T00:13:00Z",
        "url": reader.INDEX,
        "html": html,
        "selected": [
            {"value": "119th Congress Key Votes -  FH", "text": "119th Congress Key Votes - FH"},
            {"value": "100", "text": "100"},
        ],
        "filters": [{"placeholder": "Search by legistator...", "value": ""}],
        "rows": [{"key": str(identity), "text": name, "html": row}],
        "navigation": [],
    }


@pytest.fixture
def source(monkeypatch):
    bills = []
    for bi, citation in enumerate(["HR1", "HJRes35"], 1):
        bill: dict[str, Any] = {k: "" for k in native.BILL_TEXT}
        bill.update({k: None for k in native.BILL_NULLABLE})
        bill.update({k: 0 for k in native.BILL_INTS})
        bill.update(id=bi, BillID=bi, site_id=1144, StateCode="US", StateBillID=citation, Session="119th Congress")
        vote: dict[str, Any] = {k: "" for k in native.VOTE_TEXT}
        vote.update({k: 0 for k in native.VOTE_INTS})
        vote.update(
            id=bi + 19,
            VoteID=bi + 119,
            bill_id=bi,
            Chamber="FH",
            disabled="0",
            mbr_position="Yea",
            mvr_summary=None,
            OtherVotes=None,
        )
        vote["legislators"] = [
            {
                "LegislatorID": i + 100,
                "KnowWhoPersonID": i,
                "vote_id": bi + 19,
                "Name": n + (" variant" if bi == 2 else ""),
                "Party": "Party",
                "District": "CA01",
                "Vote": "Yea",
            }
            for i, n in [(0, "Alice"), (2, "Bob")]
        ]
        bill["vote_records"] = [vote]
        bills.append(bill)
    pages = {"page_1": page(1, 0, "Alice", "-1%"), "page_2": page(2, 2, "Bob", "0%")}
    request = encoded({"legislator_ids": [0, 2]})
    bodies = {
        reader.INDEX: b"<html>IPAA</html>",
        reader.CLIENT: b"Lifetime Score",
        native.CATALOG: encoded(bills),
        reader.LIFETIME: b'{"0":6.06,"2":0}',
    }
    state: dict[str, Any] = {
        "pages": pages,
        "request": request,
        "bodies": bodies,
        "calls": [],
        "retained": [],
        "statuses": {},
        "capture_id": None,
    }

    def pin():
        monkeypatch.setattr(
            reader, "PINS", {u: sha256(b).hexdigest() for u, b in bodies.items() if u != reader.LIFETIME}
        )
        monkeypatch.setattr(
            reader,
            "SCOPES",
            {
                "FH": {
                    "rows": (1, 1),
                    "votes": {20: 2, 21: 2},
                    "pages": tuple(sha256(encoded(pages[k])).hexdigest() for k in ["page_1", "page_2"]),
                    "request": sha256(state["request"]).hexdigest(),
                    "lifetime": sha256(bodies[reader.LIFETIME]).hexdigest(),
                }
            },
        )

    def fetch(url, *, method="GET", content=None):
        state["calls"].append((url, method, content))
        return CapturedBodyResponse(
            url,
            url,
            state["statuses"].get(url, 200),
            "text/html" if url == reader.INDEX else "text/javascript" if url == reader.CLIENT else "application/json",
            "2026-10-19T00:12:10Z",
            bodies[url],
            method=method,
            request_body=content,
        )

    def capture(response, *, stage):
        return {"capture_id": str(uuid4())}

    def retain(document, body, *, stage):
        state["retained"].append((document.url, body, stage))
        return {"observation_id": state["capture_id"] or str(uuid4())}

    def run(*, repin=True, **options):
        if repin:
            pin()
        context = ScorecardContext(fetch, capture, fetch_request=fetch, **options)
        adapter = reader.IpaaRenderedReader({k: encoded(v) for k, v in pages.items()}, state["request"], retain)
        return adapter.acquire_scorecard(reader.EDITIONS[0], context)

    state.update(run=run, pin=pin)
    pin()
    return state


def test_explicit_reader_preserves_display_native_variants_and_separate_lifetime(source):
    assert get_adapter("ipaa_rendered") is reader
    result = source["run"]()
    members = result.tables["scorecard_members"]
    assert len(members) == 2 and members[0]["publisher_member_id"] == "0"
    assert [x["value"]["Name"] for x in json.loads(members[0]["notes_text"])["native_member_occurrences"]] == [
        "Alice",
        "Alice variant",
    ]
    ratings = result.tables["scorecard_member_ratings"]
    assert [(r["metric_id"], r["value_text"], r["value_number"]) for r in ratings] == [
        ("session", "-1%", "-1"),
        ("session", "0%", "0"),
        ("lifetime", "6.06", "6.06"),
        ("lifetime", "0", "0"),
    ]
    assert ratings[0]["value_status_text"] is None
    assert "Reviewer interpretation" in ratings[0]["notes_text"] and "meaning unknown" in ratings[0]["notes_text"]
    metrics = {m["metric_id"]: m for m in result.tables["scorecard_metrics"]}
    assert metrics["session"]["period_text"] == "119th Congress"
    assert metrics["lifetime"]["period_text"] == "Lifetime" and metrics["lifetime"]["value_unit_text"] is None
    assert [r["result_text"] for r in result.tables["scorecard_member_item_results"]] == [
        "Yea",
        "Did Not Vote",
        "Yea",
        "Did Not Vote",
    ]
    assert len(source["retained"]) == 2 and all("/observation[" in m["source_path"] for m in members)
    assert source["calls"][-1] == (reader.LIFETIME, "POST", source["request"])
    assert all(not e.is_current for e in reader.EDITIONS)


@pytest.mark.parametrize(
    "fault",
    [
        "missing_page",
        "wrong_period",
        "filter",
        "header",
        "total",
        "terminal",
        "active",
        "truncated",
        "row_html",
        "overlap",
        "profile",
        "native_member",
        "native_vote",
        "request_member",
        "lifetime_member",
        "lifetime_boolean",
        "repeated_observation",
    ],
)
def test_semantic_drift_refuses_even_when_fixture_pins_are_updated(source, fault):
    pages = source["pages"]
    if fault == "missing_page":
        del pages["page_2"]
        with pytest.raises(ScorecardSourceError):
            source["run"](repin=False)
        return
    if fault == "wrong_period":
        pages["page_1"]["selected"][0]["value"] = "118th Congress Key Votes -  FH"
    elif fault == "filter":
        pages["page_1"]["filters"][0]["value"] = "Alice"
    elif fault in {"header", "total", "terminal", "active", "truncated", "profile"}:
        old, new = {
            "header": ("Session Score", "Other score"),
            "total": ("Total 2", "Total 3"),
            "terminal": ('aria-label="next page button" aria-disabled="true"', 'aria-label="next page button"'),
            "active": ("pagination item 2 active", "pagination item 5 active"),
            "truncated": ("</main>", ""),
            "profile": ("results/2", "results/3"),
        }[fault]
        pages["page_2"]["html"] = pages["page_2"]["html"].replace(old, new)
    elif fault == "row_html":
        pages["page_1"]["rows"][0]["html"] = "<tr>different</tr>"
    elif fault == "overlap":
        original = deepcopy(pages["page_1"]["rows"][0])
        pages["page_2"]["html"] = pages["page_2"]["html"].replace(pages["page_2"]["rows"][0]["html"], original["html"])
        pages["page_2"]["rows"] = [original]
    elif fault in {"native_member", "native_vote"}:
        bills = json.loads(source["bodies"][native.CATALOG])
        if fault == "native_member":
            for bill in bills:
                bill["vote_records"][0]["legislators"][0]["KnowWhoPersonID"] = 9
        else:
            bills[0]["vote_records"][0]["disabled"] = "1"
        source["bodies"][native.CATALOG] = encoded(bills)
    elif fault == "request_member":
        source["request"] = encoded({"legislator_ids": [0, 0]})
    elif fault in {"lifetime_member", "lifetime_boolean"}:
        source["bodies"][reader.LIFETIME] = b'{"0":6.06}' if fault == "lifetime_member" else b'{"0":true,"2":0}'
    else:
        source["capture_id"] = str(uuid4())
    with pytest.raises(ScorecardSourceError):
        source["run"]()


@pytest.mark.parametrize("target", [reader.INDEX, reader.CLIENT, native.CATALOG, reader.LIFETIME, "page"])
def test_exact_source_and_observation_byte_drift_refuses(source, target):
    if target == "page":
        source["pages"]["page_1"]["observed_at"] = "2026-10-20T00:00:00Z"
    else:
        source["bodies"][target] += b" "
    with pytest.raises(ScorecardSourceError):
        source["run"](repin=False)


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_lifetime_failure_never_becomes_missing_scores(source, status):
    source["statuses"][reader.LIFETIME] = status
    with pytest.raises(ScorecardSourceError, match="HTTP"):
        source["run"]()


def test_missing_private_inputs_unknown_edition_and_bounds_refuse(source):
    with pytest.raises(ScorecardSourceError, match="private"):
        reader.acquire_scorecard(reader.EDITIONS[0], None)
    with pytest.raises(ScorecardSourceError, match="named"):
        reader.acquire_scorecard(replace(reader.EDITIONS[0], edition_id="other"), None)
    with pytest.raises(ScorecardSourceError, match="budget"):
        source["run"](max_requests=3)
    with pytest.raises(ScorecardSourceError, match="bounded"):
        source["run"](max_bytes=1)
