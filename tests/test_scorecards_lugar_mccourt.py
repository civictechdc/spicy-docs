"""Bounded synthetic native tables; original publisher bytes stay private."""

import json
from dataclasses import replace
from html import escape
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import lugar_mccourt as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def table(rows, *, lifetime=False, header=None):
    columns = header or (
        ["#", "Name", "State", "Party", "Congresses", "Score"]
        if lifetime
        else ["#", "Name", "State", "Party", "Score", "", "#", "Name", "State", "Party", "Score"]
    )
    return (
        "<table><tr>"
        + "".join(f"<td>{escape(c)}</td>" for c in columns)
        + "</tr>"
        + "".join(
            "<tr>" + "".join(f'<td data-sheets-value="{escape(str(c))}">{escape(c)}</td>' for c in row) + "</tr>"
            for row in rows
        )
        + "</table>"
    )


def page(scope, rows=None, *, omit=None, header=None, alternate=None):
    rows = (
        rows
        if rows is not None
        else [
            ["1", "Ada", "Example", "VT", "D", "1.23000", "", "2", "Ben", "Sample", "ME", "R", "-.500"],
            ["2", "Ben", "Sample", "ME", "R", "-0.500", "", "1", "Ada", "Example", "VT", "D", "1.23"],
        ]
    )
    body = '<title>Bipartisan Index: The Lugar Center</title><div id="tabGroups">'
    for n in range(1, 32):
        if n == omit:
            continue
        text = f"<h2>{scope.period}</h2><p>Native exclusion note</p>" if n == scope.tab else ""
        if n == scope.tab:
            text += table(rows, lifetime=n == 12, header=header)
            if n == 12:
                text += table(alternate or rows[::-1], lifetime=True)
        if n == 29:
            text += "<h2>Overview of The Lugar Center-McCourt School Bipartisan Index</h2><p>Native method.</p>"
        if n == 30:
            text += "<h2>The Bipartisan Index - Frequently Asked Questions</h2><p>Native FAQ.</p>"
        body += f'<div id="tab{n}-group">{text}</div>'
    return (body + "</div>").encode()


def acquire(monkeypatch, *, scope=None, body=None, end=None, status=200):
    scope = scope or replace(reader.SCOPES[0], count=2)
    monkeypatch.setattr(reader, "SCOPES", (scope,))
    body = body if body is not None else page(scope)
    calls = []

    def fetch(url):
        calls.append(url)
        return CapturedBodyResponse(
            url, url, status, "text/html", "2026-10-04T00:00:00Z", end if end is not None and len(calls) == 2 else body
        )

    context = ScorecardContext(fetch, lambda response, stage: {"capture_id": str(uuid4())})
    return reader.acquire_scorecard(scope.edition, context)


def test_literal_negative_precision_and_alternate_contradiction(monkeypatch):
    output = acquire(monkeypatch)
    ratings = output.tables["scorecard_member_ratings"]
    assert [(r["value_text"], r["value_number"], r["rank_text"]) for r in ratings] == [
        ("1.23000", "1.23000", "1"),
        ("-0.500", "-0.500", "2"),
    ]
    alternate = next(r for r in output.tables["scorecard_methodologies"] if r["methodology_id"] == "alphabetical-view")
    assert json.loads(alternate["methodology_text"])[0][-1]["text"] == "-.500"
    assert (
        json.loads(output.tables["scorecard_members"][0]["notes_text"])["native_cells"][1]["native_sheet_value"]
        == "Ada"
    )
    assert output.tables["scorecard_items"] == []
    assert output.tables["scorecard_member_item_results"] == []


@pytest.mark.parametrize("change", ["truncated", "empty", "columns", "duplicate", "width", "score", "archive"])
def test_incomplete_or_drifted_source_refuses(monkeypatch, change):
    scope = replace(reader.SCOPES[0], count=2)
    source = page(scope)
    if change == "truncated":
        source = page(
            scope, [["1", "Ada", "Example", "VT", "D", "1.23000", "", "1", "Ada", "Example", "VT", "D", "1.23"]]
        )
    elif change == "empty":
        source = page(scope, [])
    elif change == "columns":
        source = page(
            scope, header=["#", "Name", "State", "Party", "Unknown", "", "#", "Name", "State", "Party", "Score"]
        )
    elif change == "duplicate":
        source = (
            source.replace(b"Ben", b"Ada").replace(b"Sample", b"Example").replace(b"ME", b"VT").replace(b">R<", b">D<")
        )
    elif change == "width":
        source = source.replace(b'<td data-sheets-value="VT">VT</td>', b"")
    elif change == "score":
        source = source.replace(b">1.23000<", b">unknown<")
    else:
        source = page(scope, omit=31)
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, scope=scope, body=source)


def test_reread_native_change_refuses(monkeypatch):
    scope = replace(reader.SCOPES[0], count=2)
    with pytest.raises(ScorecardSourceError, match="changed during"):
        acquire(monkeypatch, scope=scope, end=page(scope).replace(b">1.23<", b">1.24<"))


@pytest.mark.parametrize("status", [404, 500])
def test_http_failure_preserves_prior_scope(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        acquire(monkeypatch, status=status)


def test_lifetime_keeps_literal_party_and_member_congresses(monkeypatch):
    scope = replace(reader.SCOPES[10], count=2)
    rows = [
        ["1", "Ada", "Example", "VT", "D, R", "103-115", "1.000"],
        ["2", "Ben", "Sample", "ME", "R", "111, 113", "-0.10"],
    ]
    result = acquire(monkeypatch, scope=scope, body=page(scope, rows))
    assert result.tables["scorecard_members"][0]["party"] == "D, R"
    assert json.loads(result.tables["scorecard_member_ratings"][1]["notes_text"]) == {"Congresses": "111, 113"}
    assert result.tables["scorecards"][0]["congress_text"] is None


def test_stable_identity_uses_native_member_context(monkeypatch):
    first = acquire(monkeypatch)
    second = acquire(monkeypatch)
    assert [r["publisher_member_key"] for r in first.tables["scorecard_members"]] == [
        r["publisher_member_key"] for r in second.tables["scorecard_members"]
    ]
    assert first.snapshot_id != second.snapshot_id


def test_unreviewed_edition_refuses():
    context = ScorecardContext(
        lambda url: pytest.fail("No acquisition for an unknown scope"), lambda response, stage: {}
    )
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(replace(reader.SCOPES[0].edition, year="2030"), context)
