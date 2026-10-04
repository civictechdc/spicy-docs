"""Synthetic legacy HTML checks; no publisher bytes or printed-grid reconstruction."""

import json
from dataclasses import replace
from html import escape
from string import ascii_lowercase
from uuid import uuid4

import pytest

from spicy_docs.sources.scorecards import radical_middle as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse


def page(report, *, rows=None, omit=None, malformed=False):
    rows = rows or (
        ["Sen. Ada Example (D-VT), 6 votes<br>Sen. Ben Sample (R-ME), 3"]
        if not report.items
        else ["Rep. Ada Example (pt metro. Example City), 75%", "Sen. Ben Sample (ME), 75"]
    )
    parts = [
        f"<p>{escape(report.issue)}</p>",
        f"<p>{escape(report.title)}</p>",
        f"<p>{escape(report.period)}</p>",
        f"<p>{escape(report.rating_start)}</p>",
    ]
    parts.extend(f"<p>{row}</p>" for row in rows)
    parts.append(f"<p>{escape(report.rating_end)}</p>")
    if report.items:
        parts.append(
            "<p>Keeping score</p><p>Scores were obtained by giving five points for co-sponsorship and10 points for principal sponsorship.</p>"
        )
        for letter in ascii_lowercase[:20]:
            if letter == omit:
                continue
            parts.append(
                f"<p><b>{letter}. Native issue {letter}</b>. Original action S.123 and H.R. 123; distinct amendment S.Amdt.330.</p>"
            )
        parts.append(
            "<p>ACCESS TO THE SCORECARD</p><p>535 Senators and Representatives cannot be reproduced on this web page.</p>"
        )
    else:
        parts.append("<p>Our 21 judges cast 105 votes;71 members of Congress received one or more votes.</p>")
    parts.append("<p>ABOUT THE RADICAL MIDDLE CONCEPT</p>")
    nav = "".join(f'<a href="{r.filename}">Native report</a>' for r in reader.REPORTS)
    return (
        (
            '<meta http-equiv="Content-Type" content="text/html; charset=windows-1252"><title>Radical Middle source</title>'
            + nav
            + "".join(parts)
        )
        .replace("75%", "unrecognized" if malformed else "75%")
        .encode("windows-1252")
    )


def acquire(monkeypatch, *, report=None, body=None, end=None, status=200):
    report = report or replace(reader.REPORTS[0], count=2)
    monkeypatch.setattr(reader, "REPORTS", (report,))
    body = body if body is not None else page(report)
    count = 0

    def fetch(url):
        nonlocal count
        count += 1
        return CapturedBodyResponse(
            url, url, status, "text/html", "2026-10-04T00:00:00Z", end if end is not None and count == 2 else body
        )

    context = ScorecardContext(fetch, lambda response, stage: {"capture_id": str(uuid4())})
    return reader.acquire_scorecard(report.edition, context)


def test_source_units_and_missing_identity_context_remain_literal(monkeypatch):
    result = acquire(monkeypatch)
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["75%", "75"]
    assert [r["value_number"] for r in result.tables["scorecard_member_ratings"]] == ["75", "75"]
    member = result.tables["scorecard_members"][0]
    assert member["state"] is member["party"] is member["district"] is member["publisher_member_id"] is None
    assert json.loads(member["notes_text"])["native_context"] == "pt metro. Example City"
    assert result.tables["scorecard_member_item_results"] == []
    assert result.tables["scorecard_items"][0]["title"] == "a. Native issue a"
    references = json.loads(result.tables["scorecard_items"][0]["references_json"])
    assert [r["citation_text"] for r in references] == ["S.123", "H.R. 123", "S.Amdt.330"]
    assert references[-1]["amendment_citation_text"] == "S.Amdt.330"
    assert result.tables["scorecard_items"][0]["roll_number_text"] is None


def test_poll_nomination_votes_are_not_legislative_roll_calls(monkeypatch):
    report = replace(reader.REPORTS[-1], count=2)
    result = acquire(monkeypatch, report=report)
    assert [r["value_text"] for r in result.tables["scorecard_member_ratings"]] == ["6 votes", "3"]
    assert result.tables["scorecard_metrics"][0]["metric_id"] == "nomination-votes"
    assert result.tables["scorecard_items"] == []
    assert result.tables["scorecard_member_item_results"] == []
    assert result.tables["scorecards"][0]["congress_text"] is None
    assert json.loads(result.tables["scorecards"][0]["periods_json"])[0]["kind"] == "relative"


@pytest.mark.parametrize(
    "failure",
    [
        "empty",
        "truncated",
        "malformed",
        "missing-item",
        "missing-article-end",
        "charset",
        "duplicate",
        "missing-print-boundary",
    ],
)
def test_incomplete_rendition_refuses(monkeypatch, failure):
    report = replace(reader.REPORTS[0], count=2)
    body = page(report)
    if failure == "empty":
        body = b""
    elif failure == "truncated":
        body = page(report, rows=["Rep. Ada Example (VT), 75%"])
    elif failure == "malformed":
        body = page(report, malformed=True)
    elif failure == "missing-item":
        body = page(report, omit="t")
    elif failure == "missing-article-end":
        body = body.replace(b"ABOUT THE RADICAL MIDDLE CONCEPT", b"Cut off")
    elif failure == "charset":
        body = body.replace(b"charset=windows-1252", b"charset=utf-8")
    elif failure == "duplicate":
        body = page(report, rows=["Rep. Ada Example (VT), 75%", "Rep. Ada Example (VT), 75%"])
    else:
        body = body.replace(b"cannot be reproduced on this web page", b"full grid elsewhere")
    with pytest.raises(ScorecardSourceError):
        acquire(monkeypatch, report=report, body=body)


def test_stable_reread_and_identifiers(monkeypatch):
    a, b = acquire(monkeypatch), acquire(monkeypatch)
    assert [r["publisher_member_key"] for r in a.tables["scorecard_members"]] == [
        r["publisher_member_key"] for r in b.tables["scorecard_members"]
    ]
    assert a.snapshot_id != b.snapshot_id


def test_frontpage_unclosed_paragraphs_do_not_duplicate_later_text(monkeypatch):
    report = replace(reader.REPORTS[-1], count=2)
    body = page(report).replace(
        b"<p>ABOUT THE RADICAL MIDDLE CONCEPT</p>",
        b"<p>Original context<p>CERTIFICATION<p>Independent source statement<p>ABOUT THE RADICAL MIDDLE CONCEPT</p>",
    )
    result = acquire(monkeypatch, report=report, body=body)
    text = [r["methodology_text"] for r in result.tables["scorecard_methodologies"]]
    assert "Original context" in text
    assert "CERTIFICATION" in text
    assert "Independent source statement" in text
    assert not any("Original context CERTIFICATION" in t for t in text)


def test_explicit_honorable_mention_cohort_stays_literal(monkeypatch):
    report = replace(reader.REPORTS[0], count=2)
    body = page(
        report,
        rows=[
            "In addition, three Republicans did well enough to deserve honorable mention here:",
            "Rep. Ada Example (native district), 75%",
            "Rep. Ben Sample (native district), 75",
        ],
    )
    result = acquire(monkeypatch, report=report, body=body)
    assert [m["party"] for m in result.tables["scorecard_members"]] == ["Republicans", "Republicans"]
    assert json.loads(result.tables["scorecard_members"][0]["notes_text"])["native_cohort"].startswith(
        "In addition, three Republicans"
    )


def test_reread_change_refuses(monkeypatch):
    report = replace(reader.REPORTS[0], count=2)
    with pytest.raises(ScorecardSourceError, match="changed during"):
        acquire(monkeypatch, report=report, end=page(report).replace(b"75%", b"70%"))


@pytest.mark.parametrize("status", [404, 500])
def test_http_failure_refuses_update(monkeypatch, status):
    with pytest.raises(ScorecardSourceError, match=f"HTTP {status}"):
        acquire(monkeypatch, status=status)


def test_unknown_edition_never_acquires():
    context = ScorecardContext(lambda url: pytest.fail("Unknown scope cannot acquire"), lambda response, stage: {})
    with pytest.raises(ScorecardSourceError):
        reader.acquire_scorecard(replace(reader.REPORTS[0].edition, congress="999"), context)
