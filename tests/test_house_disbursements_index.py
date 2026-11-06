"""House listing replay keeps exact advertised CSVs and rejects changed or ambiguous page shapes."""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.house_disbursements import (
    ARCHIVE_URL,
    SOURCE_URL,
    HouseDisbursementsSourceError,
    HouseDisbursementsUnavailableError,
)
from spicy_docs.sources.house_disbursements_index import (
    MAX_INDEX_BYTES,
    HouseDisbursementsIndexAcquirer,
    HouseDisbursementsIndexBudget,
    parse_house_disbursements_index,
)
from spicy_docs.transport.captured import attached_capture
from spicy_docs.transport.credentials import CredentialRefusedError
from spicy_docs.transport.http import RetryableHTTPStatusError

FIXTURES = Path(__file__).parent / "fixtures" / "house_disbursements_index"
CURRENT = (FIXTURES / "current.html").read_bytes()
ARCHIVE = (FIXTURES / "archive.html").read_bytes()
CURRENT_DETAIL = b"/sites/default/files/2026-08/grids/APRIL-JUNE%202026%20SOD%20DETAIL%20GRID-FINAL.csv"
CURRENT_SUMMARY = b"/sites/default/files/2026-08/grids/APRIL-JUNE%202026%20SOD%20SUMM%20GRID-FINAL.csv"
BUDGET = HouseDisbursementsIndexBudget(max_requests=1, min_request_interval_seconds=0)
NOW = datetime(2026, 11, 6, tzinfo=UTC)


def parse(body=CURRENT, *, selection="current", **kwargs):
    return parse_house_disbursements_index(body, selection=selection, **kwargs)


def replace_once(body, before, after):
    assert before in body
    return body.replace(before, after, 1)


@pytest.mark.parametrize(
    ("selection", "body", "count", "digest"),
    [
        ("current", CURRENT, 2, "b1185c43eb79d447efe700e0ff33ba44a3faecf2fc8513365a9780e9e43b7654"),
        ("archive", ARCHIVE, 82, "208faca9f0fc9880b06ff444e1322d1a14e7cd8a2834091be1d1993aace06232"),
    ],
    ids=["current", "archive"],
)
def test_exact_official_originals_bind_every_csv_link_to_their_capture(selection, body, count, digest):
    receipt = json.loads((FIXTURES / "provenance.json").read_text())[selection]
    index = parse(body, selection=selection)
    assert index.source_sha256 == receipt["sha256"] == "sha256:" + digest
    assert hashlib.sha256(body).hexdigest() == digest
    assert index.byte_size == receipt["byte_size"] == len(body)
    assert index.index_url == receipt["resolved_url"]
    assert len(index.links) == count
    # A direct scan of these originals checks that no CSV URL was omitted,
    # fabricated from a filename convention, reordered or silently deduplicated.
    raw_links = re.findall(rb'<a href="([^"]+\.csv)"', body, flags=re.IGNORECASE)
    assert [link.href for link in index.links] == [href.decode() for href in raw_links]
    for number, link in enumerate(index.links, 1):
        assert link.link_number == number and link.duplicate_of is None
        assert link.url == "https://www.house.gov" + link.href
        assert link.byte_end is not None
        assert body[link.byte_start : link.byte_end].startswith(b'<a href="' + link.href.encode() + b'">')
        assert body[link.byte_start : link.byte_end].endswith(b"</a>")
        assert link.source_path.endswith("/a[1]")


def test_current_page_preserves_encoded_urls_and_reporting_context():
    detail, summary = parse().links
    assert [detail.kind, summary.kind] == ["detail", "summary"]
    assert detail.href == CURRENT_DETAIL.decode() and summary.href == CURRENT_SUMMARY.decode()
    assert detail.label == "SOD DETAIL TRANSACTIONS"
    assert detail.listing_text == "SOD DETAIL TRANSACTIONS (26.2MB CSV)"
    # <br> separates these text nodes in the original; no whitespace or typed
    # period is invented by the shared markup reader.
    assert detail.report_label == "Current Statement of Disbursements of the House(April 1, 2026 to June 30, 2026)"
    assert detail.report_context == summary.report_label == detail.report_label
    assert detail.report_url is None


@pytest.mark.parametrize(("body", "selection", "count"), [(CURRENT, "current", 4), (ARCHIVE, "archive", 67)])
def test_every_advertised_pdf_survives_including_pre_csv_history(body, selection, count):
    index = parse(body, selection=selection)
    original_links = re.findall(rb'<a href="([^"]+\.pdf)"', body, flags=re.IGNORECASE)
    assert [link.href for link in index.reports] == [href.decode() for href in original_links]
    assert len(index.reports) == count
    for link in index.reports:
        assert link.byte_end is not None
        assert body[link.byte_start : link.byte_end].startswith(b'<a href="' + link.href.encode())
        assert link.duplicate_of is None
    if selection == "archive":
        assert index.reports[-1].period_start == "2009-07-01"
        assert index.reports[-1].period_end == "2009-09-30"
    else:
        assert [(link.kind, link.part_number) for link in index.reports] == [
            ("full", None),
            ("part", 1),
            ("part", 2),
            ("part", 3),
        ]


def test_typed_period_reads_complete_group_context_and_flags_publisher_defects():
    index = parse(ARCHIVE, selection="archive")
    malformed_anchor = next(link for link in index.links if "January 1, 2020" in link.report_label)
    assert malformed_anchor.period_end == "2020-03-31" and malformed_anchor.period_issues == ()
    missing_day = next(link for link in index.links if "to June, 2023" in link.report_label)
    assert (missing_day.period_start, missing_day.period_end, missing_day.period_issues) == (
        "2023-04-01",
        None,
        ("incomplete_period",),
    )
    short_quarter = next(link for link in index.reports if link.period_end == "2013-12-30")
    assert short_quarter.period_issues == ("non_quarter_period",)


def test_pdf_only_history_cannot_silently_hide_an_ungrouped_report():
    altered = replace_once(ARCHIVE, b"</article>", b'<a href="/sites/default/files/extra.pdf">Extra</a></article>')
    # Outside the selected page-body div remains navigation, not report data.
    assert len(parse(altered, selection="archive").reports) == 67
    existing = parse(ARCHIVE, selection="archive").reports[-1].href.encode()
    assert existing in ARCHIVE
    with pytest.raises(HouseDisbursementsSourceError, match="official House PDF"):
        parse(replace_once(ARCHIVE, existing, b"https://example.com/old.pdf"), selection="archive")


def test_archive_keeps_revisions_short_labels_nbsp_and_malformed_period_spelling():
    links = parse(ARCHIVE, selection="archive").links
    by_href = {link.href: link for link in links}
    revised = by_href["/sites/default/files/uploads/documents/JAN-MAR-2016-SOD-DETAIL-GRID_REVISED_9_26_16.csv"]
    assert revised.listing_text == "SOD DETAIL TRANSACTIONS\xa0(17.8MB CSV - revised September 27, 2016.)"
    assert revised.report_label == "Statement of Disbursements of the House, January 1, 2016, through March 31, 2016"
    assert revised.report_url == "https://www.house.gov/sites/default/files/uploads/documents/2016q1_singlevolume.pdf"
    assert any(link.href.endswith("SOD-SUMM-GRID.CSV") for link in links)
    assert any(link.label == "SOD Summary" and link.kind == "summary" for link in links)
    assert any(link.label == "SOD Detail Transactions\xa0" for link in links)
    malformed = by_href["/sites/default/files/uploads/documents/SODs/JAN-MAR-2020-SOD-DETAIL-GRID_FINAL.csv"]
    assert malformed.report_label.endswith("January 1, 2020 to March 31, 202")
    assert malformed.report_context.endswith("March 31, 2020\xa0(11MB PDF)")
    bare_period = by_href["/sites/default/files/uploads/documents/JULY-SEPT-2016-SOD-DETAIL-GRID.csv"]
    assert bare_period.report_label == "July 1, 2016 to September 30, 2016"
    assert {link.group_number for link in links} == set(range(1, 42))


def test_only_the_selected_main_article_contributes_links():
    nav = b'<nav><a href="https://elsewhere.example/nav.csv">SOD DETAIL TRANSACTIONS</a></nav>'
    altered = replace_once(CURRENT, b"<footer", nav + b"<footer")
    index = parse(altered)
    assert [link.href for link in index.links] == [CURRENT_DETAIL.decode(), CURRENT_SUMMARY.decode()]


@pytest.mark.parametrize("prefix", [b"https://www.house.gov", b"//www.house.gov"])
def test_published_absolute_and_protocol_relative_urls_keep_the_original_href(prefix):
    body = replace_once(CURRENT, CURRENT_DETAIL, prefix + CURRENT_DETAIL)
    detail = parse(body).links[0]
    assert detail.href == (prefix + CURRENT_DETAIL).decode()
    assert detail.url == "https://www.house.gov" + CURRENT_DETAIL.decode()


@pytest.mark.parametrize(
    "href",
    [
        b"https://example.com/detail.csv",
        b"https://[broken/detail.csv",
        b"http://www.house.gov/sites/default/files/detail.csv",
        b"/sites/default/files/detail.csv?download=1",
        b"/sites/default/files/detail.csv#fragment",
        b"/sites/default/files/%2e%2e/detail.csv",
        b"/sites/default/files/detail.pdf",
        b"/sites/default/files/unencoded file.csv",
        b"",
    ],
)
def test_csv_labels_cannot_authorize_foreign_or_non_csv_files(href):
    with pytest.raises(HouseDisbursementsSourceError):
        parse(replace_once(CURRENT, CURRENT_DETAIL, href))


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        (b"<title>Statement of Disbursements | house.gov</title>", b"<title>Please wait</title>", "page identity"),
        (b"<span>Statement of Disbursements</span>", b"<span>Something else</span>", "page identity"),
        (b"<html ", b"<html><base href='https://example.com/'></base><x ", "link base"),
        (b"</html>", b"", "incomplete HTML"),
        (b"</section>", b"</div>", "malformed HTML grouping"),
        (b"Searchable Format", b"Other files", "Searchable Format"),
        (b">SOD SUMMARY DATA</a>", b">CSV DOWNLOAD</a>", "unsupported CSV link label"),
        (b">SOD SUMMARY DATA</a>", b">SOD DETAIL TRANSACTIONS</a>", "one detail file and one summary file"),
    ],
)
def test_changed_or_suspicious_pages_refuse_as_a_whole(before, after, message):
    with pytest.raises(HouseDisbursementsSourceError, match=message):
        parse(replace_once(CURRENT, before, after))


def test_current_and_archive_are_explicit_and_check_their_own_identity():
    with pytest.raises(HouseDisbursementsSourceError, match="page identity"):
        parse(CURRENT, selection="archive")
    with pytest.raises(HouseDisbursementsSourceError, match="page identity"):
        parse(ARCHIVE, selection="current")
    with pytest.raises(HouseDisbursementsSourceError, match="selection"):
        parse(selection="all")
    with pytest.raises(HouseDisbursementsSourceError, match="canonical"):
        parse(replace_once(CURRENT, SOURCE_URL.replace("https:", "http:").encode(), ARCHIVE_URL.encode()))


def test_structurally_complete_challenge_and_zero_csv_pages_are_not_empty_success():
    with pytest.raises(HouseDisbursementsSourceError):
        parse(b"<html><head><title>Please wait</title></head><body><p>Checking browser</p></body></html>")
    start = CURRENT.index(b'<ul><li data-list-item-id="e3376e286d36903fa4d2fa5f265067bfd">')
    end = CURRENT.index(b"</ul>", start) + len(b"</ul>")
    with pytest.raises(HouseDisbursementsSourceError, match="one detail file and one summary file"):
        parse(CURRENT[:start] + b"<ul></ul>" + CURRENT[end:])


def test_csv_outside_recognized_group_is_not_silently_dropped():
    stray = b'<a href="/sites/default/files/stray.csv">Unclassified CSV</a>'
    altered = replace_once(CURRENT, b"<h2>Introduction</h2>", b"<h2>Introduction</h2>" + stray)
    with pytest.raises(HouseDisbursementsSourceError, match="ungrouped"):
        parse(altered)


def test_archive_requires_unambiguous_report_and_csv_group_structure():
    first_pdf = b"/sites/default/files/2026-05/books/2026q1_singlevolume_signed.pdf"
    with pytest.raises(HouseDisbursementsSourceError, match="official House PDF"):
        parse(replace_once(ARCHIVE, first_pdf, b"https://example.com/report.pdf"), selection="archive")
    first_anchor = b'<a href="' + first_pdf + b'">'
    extra = b'<a href="/sites/default/files/other.pdf">Another report</a>'
    with pytest.raises(HouseDisbursementsSourceError, match="one archive report link"):
        parse(replace_once(ARCHIVE, first_anchor, extra + first_anchor), selection="archive")


def test_duplicates_remain_ordered_observations_but_distinct_alternatives_refuse():
    match = re.search(rb'<li[^>]*><a href="' + re.escape(CURRENT_DETAIL) + rb'">.*?</li>', CURRENT)
    assert match is not None
    row = match.group()
    duplicated = parse(replace_once(CURRENT, row, row + row))
    assert len(duplicated.links) == 3
    assert duplicated.links[1].duplicate_of == 1
    assert duplicated.links[0].source_path != duplicated.links[1].source_path
    replacement = row.replace(CURRENT_DETAIL, b"/sites/default/files/other-detail.csv")
    with pytest.raises(HouseDisbursementsSourceError, match="one detail file and one summary file"):
        parse(replace_once(CURRENT, row, row + replacement))


def test_byte_bounds_and_utf8_are_enforced_before_parsing():
    with pytest.raises(HouseDisbursementsSourceError, match="max_bytes"):
        parse(max_bytes=len(CURRENT) - 1)
    with pytest.raises(ValueError, match="max_bytes"):
        parse(max_bytes=MAX_INDEX_BYTES + 1)
    with pytest.raises(HouseDisbursementsSourceError, match="UTF-8"):
        parse(CURRENT.replace(b"Introduction", b"Intro\xffduction", 1))


@pytest.mark.parametrize(
    "selection,body,url",
    [("current", CURRENT, SOURCE_URL), ("archive", ARCHIVE, ARCHIVE_URL)],
    ids=["current", "archive"],
)
def test_acquisition_uses_one_shared_bounded_capture_and_never_follows_files(selection, body, url):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, stream=httpx.ByteStream(body), headers={"content-type": "text/html; charset=utf-8"})

    with HouseDisbursementsIndexAcquirer(
        budget=BUDGET, transport=httpx.MockTransport(handle), clock=lambda: NOW
    ) as acquirer:
        index, capture = acquirer.acquire_index(selection=selection)
        assert acquirer.request_count == 1
    assert len(calls) == 1 and str(calls[0].url) == url and calls[0].method == "GET"
    assert capture.body == body and capture.sha256 == index.source_sha256
    assert capture.requested_url == capture.resolved_url == index.index_url == url
    assert capture.observed_at == "2026-11-06T00:00:00Z"


@pytest.mark.parametrize("status", [401, 403, 404, 410, 502])
def test_http_failures_are_not_records_and_carry_evidence(status):
    expected = (
        CredentialRefusedError
        if status in {401, 403}
        else HouseDisbursementsUnavailableError
        if status in {404, 410}
        else RetryableHTTPStatusError
    )
    response = httpx.Response(
        status, stream=httpx.ByteStream(b"<html>Refused</html>"), headers={"content-type": "text/html"}
    )
    with (
        HouseDisbursementsIndexAcquirer(
            budget=BUDGET, transport=httpx.MockTransport(lambda _: response), clock=lambda: NOW
        ) as acquirer,
        pytest.raises(expected) as caught,
    ):
        acquirer.acquire_index(selection="current")
    assert caught.value.__dict__["house_disbursements_acquisition"]["selection"] == "current"
    assert caught.value.__dict__["house_disbursements_acquisition"]["requestCount"] == 1
    if status != 502:
        assert caught.value.__dict__["refused_response"].response_bytes == b"<html>Refused</html>"
    else:
        assert caught.value.__dict__["refused_response"].response_bytes is None


@pytest.mark.parametrize(
    "content_type,body",
    [("application/pdf", CURRENT), ("text/html", b"<html>Challenge</html>")],
    ids=["wrong-media", "challenge-page"],
)
def test_validation_refusal_keeps_exact_capture_and_wrong_media_is_not_html(content_type, body):
    response = httpx.Response(200, stream=httpx.ByteStream(body), headers={"content-type": content_type})
    with (
        HouseDisbursementsIndexAcquirer(
            budget=BUDGET, transport=httpx.MockTransport(lambda _: response), clock=lambda: NOW
        ) as acquirer,
        pytest.raises(HouseDisbursementsSourceError) as caught,
    ):
        acquirer.acquire_index(selection="current")
    capture = attached_capture(caught.value)
    assert capture is not None and capture.body == body
    assert caught.value.__dict__["refused_response"].response_bytes == body


def test_redirect_is_retained_as_a_refusal_without_following_it():
    calls = []

    def handle(request):
        calls.append(str(request.url))
        return httpx.Response(302, stream=httpx.ByteStream(b"Moved"), headers={"location": ARCHIVE_URL})

    with (
        HouseDisbursementsIndexAcquirer(budget=BUDGET, transport=httpx.MockTransport(handle)) as acquirer,
        pytest.raises(HouseDisbursementsSourceError, match="HTTP 302") as caught,
    ):
        acquirer.acquire_index(selection="current")
    assert calls == [SOURCE_URL]
    capture = attached_capture(caught.value)
    assert capture is not None and capture.body == b"Moved" and capture.status_code == 302


def test_request_budget_includes_retries(monkeypatch):
    from spicy_docs.transport import retry

    monkeypatch.setattr(retry.random, "uniform", lambda *_: 0)
    calls = []

    def handle(request):
        calls.append(str(request.url))
        return httpx.Response(503, stream=httpx.ByteStream(b"Unavailable"))

    budget = HouseDisbursementsIndexBudget(max_requests=2, min_request_interval_seconds=0)
    with (
        HouseDisbursementsIndexAcquirer(budget=budget, transport=httpx.MockTransport(handle)) as acquirer,
        pytest.raises(RetryableHTTPStatusError),
    ):
        acquirer.acquire_index(selection="archive")
    assert calls == [ARCHIVE_URL, ARCHIVE_URL]
    assert acquirer.request_count == 2


def test_live_capture_cannot_exceed_its_byte_budget():
    budget = HouseDisbursementsIndexBudget(max_bytes=100, max_requests=1, min_request_interval_seconds=0)
    response = httpx.Response(200, stream=httpx.ByteStream(CURRENT), headers={"content-type": "text/html"})
    with (
        HouseDisbursementsIndexAcquirer(budget=budget, transport=httpx.MockTransport(lambda _: response)) as acquirer,
        pytest.raises(HouseDisbursementsSourceError, match="exceeds"),
    ):
        acquirer.acquire_index(selection="current")
