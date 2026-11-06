"""Explicit report URLs, bounded PDF byte evidence and shared acquisition failures."""

import hashlib

import httpx
import pytest

from spicy_docs.sources.disbursements_reports import (
    DisbursementsReportAcquirer,
    DisbursementsReportBudget,
    DisbursementsReportSourceError,
    DisbursementsReportUnavailableError,
    disbursements_report_locator,
    parse_disbursements_report,
)
from spicy_docs.transport.captured import attached_capture
from spicy_docs.transport.credentials import CredentialRefusedError

HOUSE = "https://www.house.gov/sites/default/files/2026-08/books/2026q2_singlevolume_signed.pdf"
SENATE = "https://www.govinfo.gov/content/pkg/GPO-CDOC-119sdoc6/pdf/GPO-CDOC-119sdoc6.pdf"
LIBRARY = "https://archive.org/download/statementofdisbu20081unit/statementofdisbu20081unit.pdf"
GOOGLE_BOOKS = (
    "https://books.google.com/books/download/Report_of_the_Secretary_of_the_Senate_fr.pdf?id=bjhOAQAAMAAJ&output=pdf"
)
# Synthetic byte structure for transport and completeness witnesses, not an
# original report or evidence that report content has been extracted.
PDF = b"%PDF-1.4\nxref\n0 1\n0000000000 65535 f\ntrailer\n<< /Size 1 >>\nstartxref\n9\n%%EOF\n"
BUDGET = DisbursementsReportBudget(max_requests=1, min_request_interval_seconds=0)


@pytest.mark.parametrize(
    ("url", "chamber", "package"),
    [
        (HOUSE, "house", None),
        (SENATE, "senate", "GPO-CDOC-119sdoc6"),
        (SENATE.replace("GPO-CDOC-119sdoc6", "CDOC-111hdoc10"), "house", "CDOC-111hdoc10"),
        (SENATE.replace("GPO-CDOC-119sdoc6.pdf", "GPO-CDOC-119sdoc6-1.pdf"), "senate", "GPO-CDOC-119sdoc6"),
        (LIBRARY, None, None),
        (GOOGLE_BOOKS, None, None),
        (GOOGLE_BOOKS.replace("id=bjhOAQAAMAAJ&output=pdf", "output=pdf&id=bjhOAQAAMAAJ"), None, None),
        (GOOGLE_BOOKS.replace("bjhOAQAAMAAJ", "_NNAoh1lnukC"), None, None),
    ],
)
def test_selected_urls_keep_source_identity_without_full_part_inference(url, chamber, package):
    facts = parse_disbursements_report(PDF, url=url)
    assert facts.locator.url == url and facts.locator.chamber == chamber and facts.locator.package_id == package
    assert facts.source_sha256 == "sha256:" + hashlib.sha256(PDF).hexdigest()
    assert facts.byte_size == len(PDF) and facts.pdf_version == "1.4" and facts.terminal_xref_offset == 9
    assert facts.linearized_byte_size is None


@pytest.mark.parametrize(
    "url",
    [
        "http://www.house.gov/sites/default/files/report.pdf",
        HOUSE + "?key=x",
        HOUSE + "#fragment",
        HOUSE.replace("www.house.gov", "www.house.gov.evil.example"),
        HOUSE.replace("/books/", "/%2e%2e/"),
        HOUSE.replace("/books/", "/%00/"),
        HOUSE.replace(".pdf", ".csv"),
        HOUSE.replace("/books/", "/unencoded file/"),
        SENATE.replace("/pdf/GPO-CDOC-119sdoc6", "/pdf/GPO-CDOC-119sdoc5"),
        SENATE.replace("GPO-CDOC-119sdoc6", "BILLS-119hr1ih"),
        "https://archive.org/details/statementofdisbu20081unit.pdf",
    ],
)
def test_source_locator_refuses_unselected_paths_and_nonreport_routes(url):
    with pytest.raises(DisbursementsReportSourceError):
        disbursements_report_locator(url)


@pytest.mark.parametrize(
    "url",
    [
        GOOGLE_BOOKS.replace("https:", "http:"),
        GOOGLE_BOOKS.replace("https:", "file:"),
        GOOGLE_BOOKS.replace("books.google.com", "books.googleusercontent.com"),
        GOOGLE_BOOKS.replace("books.google.com", "books.google.com.example.com"),
        GOOGLE_BOOKS.replace("books.google.com", "www.books.google.com"),
        GOOGLE_BOOKS.replace("books.google.com", "user:password@books.google.com"),
        GOOGLE_BOOKS.replace("books.google.com", "books.google.com:443"),
        GOOGLE_BOOKS.replace("/download/", "/about/"),
        GOOGLE_BOOKS.replace("/download/", "/download/extra/"),
        GOOGLE_BOOKS.replace("/download/", "/download/%2e%2e/"),
        GOOGLE_BOOKS.replace("/download/", "/download/%2f"),
        GOOGLE_BOOKS.replace(".pdf?", ".html?"),
        GOOGLE_BOOKS + "#page=4",
        GOOGLE_BOOKS + "#",
        GOOGLE_BOOKS.split("?")[0],
        GOOGLE_BOOKS.replace("id=bjhOAQAAMAAJ&", ""),
        GOOGLE_BOOKS.replace("&output=pdf", ""),
        GOOGLE_BOOKS.replace("bjhOAQAAMAAJ", ""),
        GOOGLE_BOOKS.replace("bjhOAQAAMAAJ", "short"),
        GOOGLE_BOOKS.replace("bjhOAQAAMAAJ", "bjhOAQAAMAAJx"),
        GOOGLE_BOOKS.replace("bjhOAQAAMAAJ", "bjhOAQAAMAA%2f"),
        GOOGLE_BOOKS.replace("bjhOAQAAMAAJ", "bjhOAQAAMAA%00"),
        GOOGLE_BOOKS.replace("bjhOAQAAMAAJ", "bjhOAQAAMAAé"),
        GOOGLE_BOOKS.replace("output=pdf", "output=html"),
        GOOGLE_BOOKS.replace("id=", "ID="),
        GOOGLE_BOOKS + "&id=bjhOAQAAMAAJ",
        GOOGLE_BOOKS + "&output=pdf",
        GOOGLE_BOOKS + "&sig=ephemeral",
        GOOGLE_BOOKS + "&api_key=credential",
        GOOGLE_BOOKS + "&unknown=value",
        GOOGLE_BOOKS + "&",
        GOOGLE_BOOKS.replace("&output=pdf", "&output"),
    ],
)
def test_google_books_locator_rejects_unreviewed_routes_and_query_material(url):
    with pytest.raises(DisbursementsReportSourceError):
        disbursements_report_locator(url)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"", "empty"),
        (b"<html>challenge</html>", "magic"),
        (PDF[:-6], "trailer"),
        (PDF.replace(b"startxref\n9", b"startxref\n0"), "cross-reference"),
        (PDF.replace(b"startxref\n9", b"startxref\n9999"), "cross-reference"),
        (PDF.replace(b"xref\n0", b"junk\n0"), "cross-reference"),
        (b"%PDF-1.4\n1 0 obj <</Linearized 1 /L 9999>>\nendobj\n%%EOF\n", "linearized byte length"),
    ],
)
def test_incomplete_or_nonpdf_bytes_refuse(body, message):
    with pytest.raises(DisbursementsReportSourceError, match=message):
        parse_disbursements_report(body, url=HOUSE)


def test_equal_pdf_bytes_do_not_merge_source_file_roles():
    full = parse_disbursements_report(PDF, url=SENATE)
    part = parse_disbursements_report(PDF, url=SENATE.replace("119sdoc6.pdf", "119sdoc6-1.pdf"))
    assert full.source_sha256 == part.source_sha256 and full.locator.url != part.locator.url


def test_original_linearized_length_can_precede_an_appended_revision():
    original = b"%PDF-1.4\n1 0 obj <</Linearized 1 /L 00000000>>\nendobj\n"
    original += b"xref\n0 1\ntrailer\n<< /Size 1 >>\nstartxref\n" + str(len(original)).encode() + b"\n%%EOF\n"
    original = original.replace(b"00000000", f"{len(original):08d}".encode())
    update = b"xref\n0 1\ntrailer\n<< /Size 1 >>\nstartxref\n" + str(len(original)).encode() + b"\n%%EOF\n"
    facts = parse_disbursements_report(original + update, url=HOUSE)
    assert facts.linearized_byte_size == len(original)
    assert facts.bytes_after_linearized_revision == len(update)
    with pytest.raises(DisbursementsReportSourceError, match="unproved append"):
        parse_disbursements_report(original.replace(b"%%EOF", b"junk!") + update, url=HOUSE)


def test_shared_acquirer_preserves_exact_pdf_and_downloads_one_selected_url():
    calls = []

    def serve(request):
        calls.append(str(request.url))
        return httpx.Response(200, stream=httpx.ByteStream(PDF), headers={"Content-Type": "application/octet-stream"})

    with DisbursementsReportAcquirer(budget=BUDGET, transport=httpx.MockTransport(serve)) as client:
        facts, capture = client.acquire_report(HOUSE)
    assert calls == [HOUSE] and facts.source_sha256 == capture.sha256 and capture.body == PDF


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, CredentialRefusedError),
        (403, CredentialRefusedError),
        (404, DisbursementsReportUnavailableError),
        (410, DisbursementsReportUnavailableError),
    ],
)
def test_refusal_and_unavailable_are_distinct(status, error):
    with (
        DisbursementsReportAcquirer(
            budget=BUDGET,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(status, stream=httpx.ByteStream(b"unavailable")),
            ),
        ) as client,
        pytest.raises(error),
    ):
        client.acquire_report(HOUSE)


def test_malformed_success_preserves_capture_for_the_callers_outcome():
    with (
        DisbursementsReportAcquirer(
            budget=BUDGET,
            transport=httpx.MockTransport(
                lambda _: httpx.Response(
                    200, stream=httpx.ByteStream(PDF[:-6]), headers={"Content-Type": "application/pdf"}
                ),
            ),
        ) as client,
        pytest.raises(DisbursementsReportSourceError) as raised,
    ):
        client.acquire_report(HOUSE)
    assert attached_capture(raised.value).body == PDF[:-6]


@pytest.mark.parametrize(
    ("url", "redirect_url"),
    [(HOUSE, "https://example.com/a.pdf"), (GOOGLE_BOOKS, "https://books.googleusercontent.com/a.pdf")],
)
def test_redirect_is_not_followed_or_mistaken_for_a_report(url, redirect_url):
    calls = []

    def redirect(request):
        calls.append(str(request.url))
        return httpx.Response(302, stream=httpx.ByteStream(b""), headers={"Location": redirect_url})

    with (
        DisbursementsReportAcquirer(budget=BUDGET, transport=httpx.MockTransport(redirect)) as client,
        pytest.raises(ValueError),
    ):
        client.acquire_report(url)
    assert calls == [url]


@pytest.mark.parametrize("url", [HOUSE, GOOGLE_BOOKS])
def test_byte_bound_precedes_pdf_reading(url):
    with pytest.raises(DisbursementsReportSourceError, match="byte bound"):
        parse_disbursements_report(PDF, url=url, max_bytes=len(PDF) - 1)
