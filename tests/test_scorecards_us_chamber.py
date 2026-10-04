"""Explicit publisher unavailability and restored-source drift always preserve prior rows."""

from dataclasses import replace

import pytest

from spicy_docs.sources.scorecards import us_chamber as reader
from spicy_docs.sources.scorecards.common import ScorecardContext, ScorecardSourceError
from spicy_docs.transport.captured import CapturedBodyResponse

HTML = b"<html><body><main><h1>How They Voted - The U.S. Chamber's Annual Scorecard</h1><p>The scorecard for the 116th Congress (Jan. 3, 2019 - Jan. 3, 2021) is temporarily unavailable.</p><p>We are currently working on bringing the complete scorecard back online.</p></main></body></html>"


def context(body=HTML, status=200):
    captures = []

    def fetch(url):
        return CapturedBodyResponse(url, url, status, "text/html", "2026-10-04T00:00:00Z", body)

    def capture(response, *, stage):
        captures.append((response, stage))
        return {"capture_id": "chamber-" + str(len(captures))}

    return ScorecardContext(fetch, capture), captures


def test_original_notice_never_becomes_zero_editions_or_a_complete_empty_snapshot():
    ctx, captures = context()
    with pytest.raises(reader.USChamberUnavailable, match="temporarily unavailable"):
        reader.list_scorecards(ctx)
    with pytest.raises(reader.USChamberUnavailable, match="preserve prior"):
        reader.acquire_scorecard(reader.EDITION, ctx)
    assert len(captures) == 2


@pytest.mark.parametrize(
    "body",
    [
        b"",
        HTML.replace(b"temporarily unavailable", b"now available"),
        HTML.replace(b"116th", b"119th"),
        HTML.replace(b"<main>", b"<div>").replace(b"</main>", b"</div>"),
    ],
)
def test_empty_restored_or_changed_source_requires_requalification(body):
    ctx, _ = context(body)
    with pytest.raises(ScorecardSourceError):
        reader.list_scorecards(ctx)


def test_http_errors_preserve_source_scope():
    ctx, _ = context(status=404)
    with pytest.raises(ScorecardSourceError, match="HTTP 404"):
        reader.list_scorecards(ctx)


def test_unknown_edition_is_not_auto_supported():
    ctx, captures = context()
    with pytest.raises(ScorecardSourceError, match="no qualified"):
        reader.acquire_scorecard(replace(reader.EDITION, edition_id="119"), ctx)
    assert not captures
