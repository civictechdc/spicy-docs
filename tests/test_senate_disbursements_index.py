"""Replay actual Senate index bytes and fail when links lose their source grouping."""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources import walled_fetch as walled_fetch_module
from spicy_docs.sources.senate_disbursements_index import (
    SOURCE_URL,
    SenateDisbursementsIndexAcquirer,
    SenateDisbursementsIndexBudget,
    SenateDisbursementsSourceError,
    SenateDisbursementsUnavailableError,
    parse_senate_disbursements_index,
)
from spicy_docs.sources.walled_fetch import Transport, WalledFetchResult
from spicy_docs.transport.credentials import CredentialRefusedError

FIXTURES = Path(__file__).parent / "fixtures" / "senate_disbursements_index"
BODY = (FIXTURES / "index.html").read_bytes()
FIRST = b"https://www.govinfo.gov/content/pkg/GPO-CDOC-119sdoc6/pdf/GPO-CDOC-119sdoc6.pdf"
BUDGET = SenateDisbursementsIndexBudget(max_requests=1, min_request_interval_seconds=0)
NOW = datetime(2026, 11, 6, tzinfo=UTC)


def replace_once(before, after):
    assert before in BODY
    return BODY.replace(before, after, 1)


def test_official_original_retains_every_report_and_part_with_byte_provenance():
    provenance = json.loads((FIXTURES / "provenance.json").read_text())
    index = parse_senate_disbursements_index(BODY)
    assert index.index_url == provenance["source_url"] == SOURCE_URL
    assert index.source_sha256 == provenance["sha256"] == "sha256:" + hashlib.sha256(BODY).hexdigest()
    assert index.byte_size == provenance["byte_size"] == len(BODY)
    # An independent scan compares the full sequence of literal PDF anchors,
    # including full reports and parts, with no generated or deduplicated URLs.
    raw = re.findall(rb'<a href="([^"]+\.pdf)">([^<]+)</a>', BODY)
    assert [(link.href, link.label) for link in index.links] == [(href.decode(), label.decode()) for href, label in raw]
    assert len(index.links) == 90
    assert len({link.group_number for link in index.links}) == 30
    assert index.links[0].period_start == "2025-10-01"
    assert index.links[0].period_end == "2026-03-31"
    assert index.links[-1].period_start == "2011-04-01"
    assert index.links[-1].period_end == "2011-09-30"
    assert index.links[-1].package_id == "GPO-CDOC-112sdoc4"
    for number, link in enumerate(index.links, 1):
        assert link.link_number == number
        assert link.period_issues == () and link.duplicate_of is None
        assert link.byte_end is not None
        assert BODY[link.byte_start : link.byte_end] == f'<a href="{link.href}">{link.label}</a>'.encode()
        assert link.source_path.startswith("/full_story[1]/")
        assert (link.kind, link.part_number) == {
            "Full Report": ("full", None),
            "Part I": ("part", 1),
            "Part II": ("part", 2),
        }[link.label]


def test_full_report_is_not_discarded_or_reclassified_from_its_filename():
    altered = replace_once(FIRST, FIRST.replace(b".pdf", b"-1.pdf"))
    index = parse_senate_disbursements_index(altered)
    full, part = index.links[:2]
    assert full.url == part.url and full.kind == "full" and part.kind == "part"
    assert part.duplicate_of == full.link_number and len(index.links) == 90


def test_identical_repeat_is_an_observation_and_conflicting_report_assignment_refuses():
    anchor = b'<a href="' + FIRST + b'">Full Report</a>'
    result = parse_senate_disbursements_index(replace_once(anchor, anchor + anchor))
    assert len(result.links) == 91 and result.links[1].duplicate_of == 1
    altered = replace_once(
        b"GPO-CDOC-119sdoc6/pdf/GPO-CDOC-119sdoc6.pdf", b"GPO-CDOC-119sdoc5/pdf/GPO-CDOC-119sdoc5.pdf"
    )
    with pytest.raises(SenateDisbursementsSourceError, match="conflicts"):
        parse_senate_disbursements_index(altered)


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        (b"<h1>Report of the Secretary of the Senate</h1>", b"<h1>Please wait</h1>", "page identity"),
        (b"</full_story>", b"", "malformed HTML grouping"),
        (b"<full_story>", b"<full_story><base href='https://example.com/'>", "link base"),
        (b"<full_story>", b"<full_story><script>challenge()</script>", "active report story"),
        (b">Part I</a>", b">Download</a>", "unsupported PDF link label"),
        (FIRST, b"https://elsewhere.example/file.pdf", "official GovInfo link"),
        (FIRST, FIRST + b"?download=1", "official GovInfo link"),
        (b"</full_story>", b'<a href="https://example.com/extra.pdf">Extra</a></full_story>', "ungrouped PDF"),
        (
            b"</full_story>",
            b'<a href="https://example.com/extra.pdf?download=1">Extra</a></full_story>',
            "ungrouped PDF",
        ),
        (b">Part II</a>", b">Part I</a>", "lacks a full report or advertised part"),
        (b"GPO-CDOC-119sdoc6-1/context", b"GPO-CDOC-119sdoc5-1/context", "conflicting package granule"),
    ],
)
def test_changed_or_ambiguous_report_groups_refuse_whole(before, after, message):
    with pytest.raises(SenateDisbursementsSourceError, match=message):
        parse_senate_disbursements_index(replace_once(before, after))


def test_bad_period_remains_visible_without_guessing_from_package():
    index = parse_senate_disbursements_index(
        replace_once(b"October 1, 2025 to March 31, 2026", b"October 1, 2025 to March 30, 2026")
    )
    assert index.links[0].period_end == "2026-03-30"
    assert index.links[0].period_issues == ("non_semiannual_period",)


def test_byte_bound_applies_to_complete_original_not_only_selected_story():
    with pytest.raises(SenateDisbursementsSourceError):
        parse_senate_disbursements_index(BODY, max_bytes=len(BODY) - 1)


def test_shared_acquirer_downloads_only_index_and_retains_capture():
    requests = []

    def serve(request):
        requests.append(str(request.url))
        return httpx.Response(200, stream=httpx.ByteStream(BODY), headers={"Content-Type": "text/html"})

    with SenateDisbursementsIndexAcquirer(
        budget=BUDGET, transport=httpx.MockTransport(serve), clock=lambda: NOW
    ) as client:
        result = client.acquire_index()
    assert requests == [SOURCE_URL]
    assert result.capture.body == BODY and result.capture.observed_at == NOW.isoformat().replace("+00:00", "Z")
    assert result.index.source_sha256 == result.capture.sha256 and result.transport == "direct"


@pytest.mark.parametrize("status", [401, 403, 404, 410])
def test_shared_acquirer_keeps_access_refusal_separate_from_unavailable(status):
    error = CredentialRefusedError if status in {401, 403} else SenateDisbursementsUnavailableError
    with (
        SenateDisbursementsIndexAcquirer(
            budget=BUDGET,
            transport=httpx.MockTransport(lambda _: httpx.Response(status, stream=httpx.ByteStream(b"unavailable"))),
        ) as client,
        pytest.raises(error),
    ):
        client.acquire_index()


def test_shared_acquirer_refuses_challenge_success():
    with (
        SenateDisbursementsIndexAcquirer(
            budget=BUDGET,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200, stream=httpx.ByteStream(b"<html>wait</html>"), headers={"Content-Type": "text/html"}
                )
            ),
        ) as client,
        pytest.raises(SenateDisbursementsSourceError),
    ):
        client.acquire_index()


def test_explicit_public_recovery_reuses_shared_ladder_budget_and_provider_provenance(monkeypatch):
    attempts = []

    def direct(request):
        attempts.append(("direct", str(request.url)))
        return httpx.Response(403, stream=httpx.ByteStream(b"Access Denied"), headers={"Content-Type": "text/html"})

    def recovered(url, **kwargs):
        attempts.append(("proxy", url))
        return WalledFetchResult(BODY, 200, "text/html", url, Transport.ZYTE_HTTP, None, "provider-request-1")

    monkeypatch.setattr(
        walled_fetch_module.ProxyFetchers,
        "from_environment",
        classmethod(lambda _: walled_fetch_module.ProxyFetchers(zyte=object(), firecrawl="not configured")),
    )
    monkeypatch.setattr(walled_fetch_module, "_zyte_rung", recovered)
    with SenateDisbursementsIndexAcquirer(
        budget=SenateDisbursementsIndexBudget(max_requests=2, min_request_interval_seconds=0),
        recover_walls=True,
        transport=httpx.MockTransport(direct),
    ) as client:
        result = client.acquire_index()
        assert client.request_count == 2
    assert attempts == [("direct", SOURCE_URL), ("proxy", SOURCE_URL)]
    assert result.transport == Transport.ZYTE_HTTP and result.provider_request_id == "provider-request-1"
    assert result.capture.body == BODY and result.capture.sha256 == result.index.source_sha256
