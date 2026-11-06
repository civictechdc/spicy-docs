"""A CRS report file is one explicit version, proved by its media type, magic and final URL."""

import hashlib
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from spicy_docs.reading.markup import read_html_events
from spicy_docs.reading.refusals import RefusedResponse
from spicy_docs.sources.congress.crs_files import (
    CRS_EXTERNAL_PRODUCTS,
    CrsFileAcquirer,
    CrsFileBudget,
    CrsFileSelection,
    CrsFileSourceError,
    CrsFileUnavailableError,
    CrsHtmlRefusedError,
    CrsHtmlSelection,
    CrsReportSelection,
    crs_file_locator,
    crs_file_selection,
    crs_html_locator,
    crs_html_selection,
    crs_report_selection,
    family_from_report_id,
    read_crs_html,
    read_crs_pdf,
)
from spicy_docs.transport import retry

#: First 2,048 bytes of IF11830.5.pdf: a real header and a real truncated capture.
PREFIX = (Path(__file__).parent / "fixtures" / "crs_files" / "IF11830.5.prefix.pdf").read_bytes()
#: The length IF11830.5.pdf's own signature states, and the length the publisher served.
IF11830_BYTES = 406_818
#: The real header and signature, padded to the length that signature states. Constructed, not served.
COMPLETE = PREFIX + b"\x00" * (IF11830_BYTES - len(PREFIX) - 6) + b"%%EOF\n"
SELECTION = CrsFileSelection("IF", "IF11830", 5)
LOCATOR = f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF11830/IF11830.5.pdf"
BUDGET = CrsFileBudget(3, 8 * 1024 * 1024, 7, 0)
#: Publisher-stated PDF URLs, as the CRS detail rows spell them in ``formats``.
STATED = (
    (f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF11830/IF11830.5.pdf", "IF", "IF11830", 5),
    (f"{CRS_EXTERNAL_PRODUCTS}/LSB/PDF/LSB10059/LSB10059.3.pdf", "LSB", "LSB10059", 3),
    (f"{CRS_EXTERNAL_PRODUCTS}/R/PDF/R49346/R49346.1.pdf", "R", "R49346", 1),
    (f"{CRS_EXTERNAL_PRODUCTS}/RA/PDF/RL31312/RL31312.6.pdf", "RA", "RL31312", 6),
    (f"{CRS_EXTERNAL_PRODUCTS}/RS/PDF/98-807/98-807.12.pdf", "RS", "98-807", 12),
)

#: The complete, unmodified HTML body congress.gov served for IF12853 on 2026-09-19
#: (tests/fixtures/crs_files/README.md). No synthesis: the whole report.
HTML_BODY = (Path(__file__).parent / "fixtures" / "crs_files" / "IF12853.html").read_bytes()
HTML_SELECTION = CrsHtmlSelection("IF", "IF12853")
HTML_LOCATOR = f"{CRS_EXTERNAL_PRODUCTS}/IF/HTML/IF12853.html"
#: The PDF version congress.gov advertised beside this mutable HTML URL.
PDF_SELECTION_FOR_HTML_REPORT = CrsFileSelection("IF", "IF12853", 10)
PDF_LOCATOR_FOR_HTML_REPORT = f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF12853/IF12853.10.pdf"
#: Publisher-stated HTML URLs, as the CRS detail rows spell them in ``formats``: no per-id
#: directory and no version segment, unlike the PDF route.
HTML_STATED = (
    (f"{CRS_EXTERNAL_PRODUCTS}/IF/HTML/IF12853.html", "IF", "IF12853"),
    (f"{CRS_EXTERNAL_PRODUCTS}/LSB/HTML/LSB10059.html", "LSB", "LSB10059"),
    (f"{CRS_EXTERNAL_PRODUCTS}/R/HTML/R49346.html", "R", "R49346"),
    (f"{CRS_EXTERNAL_PRODUCTS}/RA/HTML/RL31312.html", "RA", "RL31312"),
    (f"{CRS_EXTERNAL_PRODUCTS}/RS/HTML/98-807.html", "RS", "98-807"),
)
#: One formats[] array: a numbered PDF and an independently mutable HTML locator.
REPORT_SELECTION = CrsReportSelection(PDF_SELECTION_FOR_HTML_REPORT, HTML_SELECTION)
#: A report whose formats[] stated no HTML entry at all.
REPORT_SELECTION_NO_HTML = CrsReportSelection(SELECTION)
FORMATS_WITH_HTML = [
    {"format": "PDF", "url": PDF_LOCATOR_FOR_HTML_REPORT},
    {"format": "HTML", "url": HTML_LOCATOR},
]
FORMATS_PDF_ONLY = [{"format": "PDF", "url": LOCATOR}]
#: Another report's real shape: its own cover line names IF12852, but its prose cites
#: "(IF12853)" as a cross-reference -- an unscoped substring search would be fooled by this.
ADVERSARIAL_CITATION_BODY = (
    b'<head><meta charset="utf-8"/></head>'
    b'<div class="Title">Federal Contract Set-Asides for Small Businesses</div>'
    b'<div><div class="CoverDate">Updated August 1, 2026\n            (IF12852)\n          </div></div>'
    b'<div class="ReportContent"><p>See also CRS In Focus (IF12853), Sole-Source Contracts.</p></div>'
    b'<div data-prod-type="IF" id="prodType"></div>'
)


def signed_pdf(*, delta: int = 0, pad: int = 64) -> bytes:
    """A constructed PDF whose signature states its own length, or misstates it by ``delta``."""
    body = b"%PDF-1.5\n<</ByteRange [0 142 100 0000000]>>\n" + b"x" * pad + b"%%EOF\n"
    return body.replace(b"0000000", f"{len(body) - 100 + delta:07d}".encode())


def response(body=COMPLETE, status=200, *, content_type="application/pdf"):
    """An HTTPX response over the given bytes."""
    return httpx.Response(status, stream=httpx.ByteStream(body), headers={"content-type": content_type})


class Transport(httpx.MockTransport):
    """A mock transport that records calls and serves queued responses."""

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append(request)
        return next(self.responses)


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    """Remove retry backoff waits."""
    monkeypatch.setattr(retry.random, "uniform", lambda *_: 0)


@pytest.mark.parametrize("url,family,report_id,version", STATED)
def test_stated_url_round_trips_through_the_selection(url, family, report_id, version):
    """A stated URL round-trips to its selection and back, including the file name."""
    selection = crs_file_selection(url)
    assert (selection.family, selection.report_id, selection.version) == (family, report_id, version)
    assert selection.file_name == f"{report_id}.{version}.pdf"
    assert crs_file_locator(selection) == url


def test_family_inference_follows_the_prefix_and_refuses_what_it_cannot_state():
    """Family inference follows the id prefix and refuses a legacy id that states no family."""
    assert family_from_report_id("IF11830") == "IF" and family_from_report_id("LSB10059") == "LSB"
    # RL31312 is filed under RA: the inference is an inference, and answered 404 live.
    assert family_from_report_id("RL31312") == "RL" != crs_file_selection(STATED[3][0]).family
    with pytest.raises(CrsFileSourceError, match="legacy CRS id states no family"):
        family_from_report_id("98-807")


@pytest.mark.parametrize(
    "url,message",
    [
        (f"{CRS_EXTERNAL_PRODUCTS}/if/PDF/IF11830/IF11830.5.pdf", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF11830/IF11830.5.PDF", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/HTML/IF11830/IF11830.5.pdf", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF11830/IF11830.pdf", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF11830/IF11830.5.pdf?download=1", "not a congress.gov"),
        ("http://www.congress.gov/crs_external_products/IF/PDF/IF11830/IF11830.5.pdf", "not a congress.gov"),
        ("https://congress.gov/crs_external_products/IF/PDF/IF11830/IF11830.5.pdf", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF11830/IF11831.5.pdf", "different report ids"),
        (b"bytes", "must be a string"),
    ],
)
def test_stated_url_refusals_name_the_failed_check(url, message):
    """Stated-URL refusals name the failed check."""
    with pytest.raises(CrsFileSourceError, match=message):
        crs_file_selection(url)


@pytest.mark.parametrize(
    "fields,message",
    [
        ({"family": "if"}, "uppercase path segment"),
        ({"family": "IFPDFX"}, "uppercase path segment"),
        ({"family": None}, "uppercase path segment"),
        ({"report_id": "if11830"}, "report_id"),
        ({"report_id": "IF11830.5"}, "report_id"),
        ({"report_id": ""}, "report_id"),
        ({"version": 0}, "version"),
        ({"version": True}, "version"),
        ({"version": "5"}, "version"),
        ({"version": 10_000}, "version"),
    ],
)
def test_selection_refusals_name_the_failed_check(fields, message):
    """Selection refusals name the failed check."""
    with pytest.raises(CrsFileSourceError, match=message):
        CrsFileSelection(**{"family": "IF", "report_id": "IF11830", "version": 5, **fields})


def test_locator_requires_a_selection():
    """The locator requires a CrsFileSelection."""
    with pytest.raises(CrsFileSourceError, match="must be a CrsFileSelection"):
        crs_file_locator(LOCATOR)


def read(body, selection=SELECTION, **kwargs):
    """Read the given PDF bytes as the fixture selection."""
    kwargs.setdefault("final_url", LOCATOR)
    return read_crs_pdf(body, selection, **kwargs)


def test_complete_file_states_its_pdf_version_and_signed_length():
    """A complete file states its PDF version, byte size and the publisher's signed byte range."""
    file = read(COMPLETE)
    assert file.pdf_version == "1.7" and file.byte_size == IF11830_BYTES
    # The publisher's own /ByteRange, read from the retained header bytes.
    assert file.signed_byte_range_total == IF11830_BYTES and file.selection == SELECTION


def test_unsigned_pdf_keeps_its_absent_signature_absent():
    """An unsigned PDF keeps its absent signature as None."""
    file = read(b"%PDF-2.0\n" + b"x" * 32 + b"\n%%EOF\n")
    assert file.signed_byte_range_total is None and file.pdf_version == "2.0"


def test_signature_length_must_agree_with_the_capture():
    """A signature stating a length other than the capture's is refused."""
    assert read(signed_pdf()).signed_byte_range_total == len(signed_pdf())
    with pytest.raises(CrsFileSourceError, match="signature states"):
        read(signed_pdf(delta=1))


@pytest.mark.parametrize(
    "body,message",
    [
        (PREFIX, "incomplete"),
        (b"", "empty"),
        (b"<!DOCTYPE html><html>Congress.gov | Library of Congress</html>", "PDF- magic"),
        (b" %PDF-1.7\n%%EOF\n", "PDF- magic"),
        (b"%PDF1.7\n%%EOF\n", "PDF- magic"),
        (b"%PDF-1.7\n" + b"x" * 2048, "incomplete"),
        (b"%PDF-1.7\n%%EOF\n" + b"x" * 2048, "incomplete"),
        ("%PDF-1.7\n%%EOF\n", "must be bytes"),
    ],
)
def test_body_refusals_name_the_failed_check(body, message):
    """Body refusals name the failed check."""
    with pytest.raises(CrsFileSourceError, match=message):
        read(body)


@pytest.mark.parametrize(
    "final_url",
    [
        LOCATOR.replace("IF11830.5", "IF11830.4"),
        LOCATOR.replace("https://", "http://"),
        LOCATOR + "?download=1",
        LOCATOR.replace("www.congress.gov", "congress.gov.example.invalid"),
    ],
)
def test_a_final_url_other_than_the_locator_is_refused(final_url):
    """A final URL other than the locator is refused."""
    with pytest.raises(CrsFileSourceError, match="final URL"):
        read(COMPLETE, final_url=final_url)


@pytest.mark.parametrize("max_bytes", [0, True, 64 * 1024**2 + 1, "8192"])
def test_read_bounds_are_explicit(max_bytes):
    """Read bounds are explicit and refuse on violation."""
    with pytest.raises(CrsFileSourceError, match="max_bytes"):
        read(COMPLETE, max_bytes=max_bytes)
    with pytest.raises(CrsFileSourceError, match="byte bound"):
        read(COMPLETE, max_bytes=IF11830_BYTES - 1)


def test_acquirer_captures_exact_pdf_bytes_keyless():
    """The acquirer captures exact PDF bytes keyless by GET with no key header or query."""
    transport = Transport(response())
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire_report_pdf(SELECTION)
    assert result.capture.body == COMPLETE and result.capture.requested_url == LOCATOR
    assert result.capture.sha256 == "sha256:" + hashlib.sha256(COMPLETE).hexdigest()
    assert result.file.byte_size == IF11830_BYTES and result.selection == SELECTION
    assert result.request_count == 1 and result.budget == BUDGET
    request = transport.calls[0]
    # Keyless and GET only: HEAD answered 403 on this route.
    assert request.method == "GET" and "x-api-key" not in request.headers
    assert "api_key" not in str(request.url) and request.headers["accept-encoding"] == "identity"
    assert str(request.url) == LOCATOR


def test_narrowed_byte_bound_refuses_a_larger_file_with_its_evidence():
    """A narrowed byte bound refuses a larger file and records the bound and reason."""
    transport = Transport(response())
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(CrsFileSourceError) as raised:
        source.acquire_report_pdf(SELECTION, max_bytes=4096)
    assert raised.value.crs_file_acquisition["budget"]["max_bytes"] == 4096
    assert raised.value.refused_response.unavailable_reason == "response-byte-limit"


@pytest.mark.parametrize(
    "answer,error,message",
    [
        (response(b"<!DOCTYPE html><html>error</html>", content_type="text/html"), CrsFileSourceError, "Content-Type"),
        (response(b"<!DOCTYPE html><html>error</html>"), CrsFileSourceError, "PDF- magic"),
        (response(PREFIX), CrsFileSourceError, "incomplete"),
        (response(b"<!DOCTYPE html>404", 404, content_type="text/html"), CrsFileUnavailableError, "HTTP 404"),
        (response(b"", 410), CrsFileUnavailableError, "HTTP 410"),
    ],
)
def test_wrong_shape_or_missing_file_never_succeeds(answer, error, message):
    """A wrong-shape or missing file fails once with bytes retained and the operation, selection and URL recorded."""
    transport = Transport(answer)
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(error, match=message) as raised:
        source.acquire_report_pdf(SELECTION)
    assert raised.value.refused_response.response_bytes is not None
    assert raised.value.crs_file_acquisition["operation"] == "crs-report-pdf"
    assert raised.value.crs_file_acquisition["selection"] == {"family": "IF", "report_id": "IF11830", "version": 5}
    assert raised.value.crs_file_acquisition["url"] == LOCATOR
    assert len(transport.calls) == 1


def test_budget_and_client_configuration_are_explicit():
    """Invalid budget values raise ValueError and a wrong transport type raises TypeError."""
    for fields in ({"max_requests": 0}, {"max_bytes": 64 * 1024**2 + 1}, {"timeout_seconds": 0}):
        with pytest.raises(ValueError):
            CrsFileBudget(
                **{
                    "max_requests": 3,
                    "max_bytes": 4096,
                    "timeout_seconds": 7,
                    "min_request_interval_seconds": 0,
                    **fields,
                }
            )
    with pytest.raises(TypeError):
        CrsFileAcquirer(budget=(3, 4096, 7, 0), transport=Transport())


# --- HTML: a separate observation, with no numbered version --------------------------------


@pytest.mark.parametrize("url,family,report_id", HTML_STATED)
def test_html_stated_url_round_trips_through_the_selection(url, family, report_id):
    """A stated HTML URL round-trips to its selection and back with an .html file name."""
    selection = crs_html_selection(url)
    assert (selection.family, selection.report_id) == (family, report_id)
    assert selection.file_name == f"{report_id}.html"
    assert crs_html_locator(selection) == url


@pytest.mark.parametrize(
    "url,message",
    [
        (f"{CRS_EXTERNAL_PRODUCTS}/if/HTML/IF12853.html", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/html/IF12853.html", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/PDF/IF12853.html", "not a congress.gov"),
        # The PDF route nests a per-id directory; the HTML route does not.
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/HTML/IF12853/IF12853.html", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/HTML/IF12853.10.html", "not a congress.gov"),
        (f"{CRS_EXTERNAL_PRODUCTS}/IF/HTML/IF12853.html?download=1", "not a congress.gov"),
        ("http://www.congress.gov/crs_external_products/IF/HTML/IF12853.html", "not a congress.gov"),
        (b"bytes", "must be a string"),
    ],
)
def test_html_stated_url_refusals_name_the_failed_check(url, message):
    """HTML stated-URL refusals name the failed check."""
    with pytest.raises(CrsFileSourceError, match=message):
        crs_html_selection(url)


@pytest.mark.parametrize(
    "fields,message",
    [
        ({"family": "if"}, "uppercase path segment"),
        ({"family": "IFHTMLX"}, "uppercase path segment"),
        ({"family": None}, "uppercase path segment"),
        ({"report_id": "if12853"}, "report_id"),
        ({"report_id": "IF12853.10"}, "report_id"),
        ({"report_id": ""}, "report_id"),
    ],
)
def test_html_selection_refusals_name_the_failed_check(fields, message):
    """HTML selection refusals name the failed check."""
    with pytest.raises(CrsFileSourceError, match=message):
        CrsHtmlSelection(**{"family": "IF", "report_id": "IF12853", **fields})


def test_html_locator_requires_a_selection():
    """The HTML locator requires a CrsHtmlSelection."""
    with pytest.raises(CrsFileSourceError, match="must be a CrsHtmlSelection"):
        crs_html_locator(HTML_LOCATOR)


def read_html(body, selection=HTML_SELECTION, **kwargs):
    """Read the given HTML bytes as the fixture selection."""
    kwargs.setdefault("final_url", HTML_LOCATOR)
    return read_crs_html(body, selection, **kwargs)


def test_the_real_html_body_states_its_report_id_twice_independently():
    """The real HTML body states its report id twice independently, in prose and in data-prod-type."""
    html = read_html(HTML_BODY)
    assert html.selection == HTML_SELECTION and html.byte_size == len(HTML_BODY)
    assert b"(IF12853)" in HTML_BODY
    assert b'data-prod-type="IF"' in HTML_BODY


@pytest.mark.parametrize(
    "body,message",
    [
        (b'<div class="CoverDate">no report id here</div>', "does not state the requested report id"),
        # A cover line, but no data-prod-type anywhere in the page.
        (b'<div class="CoverDate">(IF12853)</div>', "does not state the requested report family"),
        # A cover line and a data-prod-type, but for a different family.
        (
            b'<div class="CoverDate">(IF12853)</div><div data-prod-type="RL"></div>',
            "does not state the requested report family",
        ),
        (b"<html><body>no CoverDate element at all</body></html>", "does not state the requested report id"),
        (b"", "does not state the requested report id"),
        (b"\xff\xfe\x00not valid utf-8", "does not parse as markup"),
        ("(IF12853)", "must be bytes"),
    ],
)
def test_html_body_refusals_name_the_failed_check(body, message):
    """HTML body refusals name the failed check."""
    with pytest.raises(CrsFileSourceError, match=message):
        read_html(body)


def test_html_identity_is_scoped_to_the_cover_line_not_any_citation_in_prose():
    """An unscoped ``b"(IF12853)" in body`` search would wrongly accept this: fix it stays fixed."""
    with pytest.raises(CrsFileSourceError, match="does not state the requested report id"):
        read_html(ADVERSARIAL_CITATION_BODY)


@pytest.mark.parametrize(
    "final_url",
    [
        HTML_LOCATOR.replace("IF12853", "IF12852"),
        HTML_LOCATOR.replace("https://", "http://"),
        HTML_LOCATOR + "?download=1",
    ],
)
def test_html_final_url_other_than_the_locator_is_refused(final_url):
    """An HTML final URL other than the locator is refused."""
    with pytest.raises(CrsFileSourceError, match="final URL"):
        read_html(HTML_BODY, final_url=final_url)


def test_html_read_bounds_are_explicit():
    """HTML read bounds are explicit and refuse on violation."""
    with pytest.raises(CrsFileSourceError, match="max_bytes"):
        read_html(HTML_BODY, max_bytes="8192")
    with pytest.raises(CrsFileSourceError, match="byte bound"):
        read_html(HTML_BODY, max_bytes=len(HTML_BODY) - 1)


def test_html_fixture_parses_as_markup_through_the_shared_reader():
    """The route's identity proof and the module's own markup reader agree on the same bytes."""
    result = read_html_events(HTML_BODY)
    assert result.root_name == "head" and result.element_count == 168
    report_id_text = [e.text for e in result.events if e.kind == "text" and e.text and "(IF12853)" in e.text]
    assert report_id_text and "Updated" in report_id_text[0]


def html_response(body=HTML_BODY, status=200, *, content_type="text/html"):
    """An HTTPX response over the given HTML bytes."""
    return httpx.Response(status, stream=httpx.ByteStream(body), headers={"content-type": content_type})


def test_acquirer_captures_exact_html_bytes_keyless():
    """The acquirer captures exact HTML bytes keyless by GET with no key header or query."""
    transport = Transport(html_response())
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire_report_html(HTML_SELECTION)
    assert result.capture.body == HTML_BODY and result.capture.requested_url == HTML_LOCATOR
    assert result.html.byte_size == len(HTML_BODY) and result.selection == HTML_SELECTION
    assert result.request_count == 1 and result.budget == BUDGET
    request = transport.calls[0]
    assert request.method == "GET" and "x-api-key" not in request.headers
    assert "api_key" not in str(request.url) and request.headers["accept-encoding"] == "identity"
    assert str(request.url) == HTML_LOCATOR


def test_html_refusal_is_recast_not_a_bare_credential_refused_error():
    """The keyless HTML route's 401/403 is caught alongside this family's other errors."""
    transport = Transport(html_response(b"<html>Request Rejected</html>", status=403))
    with (
        CrsFileAcquirer(budget=BUDGET, transport=transport) as source,
        pytest.raises(CrsHtmlRefusedError) as raised,
    ):
        source.acquire_report_html(HTML_SELECTION)
    assert raised.value.refused_response.response_bytes == b"<html>Request Rejected</html>"


# --- crs_report_selection: publisher-stated PDF and HTML locators ---------------------------


def test_crs_report_selection_reads_both_entries_from_one_formats_array():
    """A report selection reads both PDF and HTML entries from one formats array."""
    selection = crs_report_selection(FORMATS_WITH_HTML)
    assert selection.pdf == PDF_SELECTION_FOR_HTML_REPORT and selection.html == HTML_SELECTION


def test_crs_report_selection_html_is_optional():
    """A report selection's HTML rendition is optional."""
    selection = crs_report_selection(FORMATS_PDF_ONLY)
    assert selection.pdf == SELECTION and selection.html is None


@pytest.mark.parametrize(
    "formats,message",
    [
        ([], "states no PDF rendition"),
        ([{"format": "HTML", "url": HTML_LOCATOR}], "states no PDF rendition"),
        ([{"format": "PDF"}], "states no PDF rendition"),
        ([{"format": "PDF", "url": None}], "states no PDF rendition"),
        (None, "must be the report's formats"),
        ("not-a-list", "must be the report's formats"),
        (b"not-a-list", "must be the report's formats"),
        ([123], "sequence of mappings"),
    ],
)
def test_crs_report_selection_refusals_name_the_failed_check(formats, message):
    """Report selection refusals name the failed check."""
    with pytest.raises(CrsFileSourceError, match=message):
        crs_report_selection(formats)


def test_report_selection_refuses_mismatched_pdf_and_html():
    """PDF and HTML selections for different reports are refused."""
    with pytest.raises(CrsFileSourceError, match="different reports"):
        CrsReportSelection(PDF_SELECTION_FOR_HTML_REPORT, CrsHtmlSelection("IF", "IF11830"))


@pytest.mark.parametrize("fields", [{"pdf": LOCATOR}, {"html": HTML_LOCATOR}])
def test_report_selection_refuses_the_wrong_types(fields):
    """Wrong selection types are refused."""
    with pytest.raises(CrsFileSourceError, match="must be a Crs"):
        CrsReportSelection(**{"pdf": PDF_SELECTION_FOR_HTML_REPORT, "html": HTML_SELECTION, **fields})


# --- acquire_report: every version-bound request uses its numbered PDF ---------------------


@pytest.mark.parametrize("version", [None, 10, 4])
def test_formats_then_newer_mutable_html_cannot_answer_a_numbered_request(version):
    """Metadata naming N followed by HTML from N+1 must still return the numbered PDF."""
    selection = crs_report_selection(FORMATS_WITH_HTML)
    # Both versions can have the same cover date; its value cannot establish correspondence.
    newer_html = HTML_BODY.replace(b"Sole-Source Contracts", b"Newer report content")
    assert newer_html != HTML_BODY
    calls = []

    def serve(request):
        calls.append(request)
        return html_response(newer_html) if str(request.url) == HTML_LOCATOR else response()

    requested = selection.pdf.version if version is None else version
    transport = httpx.MockTransport(serve)
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire_report(selection, version=version)
    assert result.selection == result.file.selection == CrsFileSelection("IF", "IF12853", requested)
    assert result.capture.body == COMPLETE
    assert result.request_count == 1
    assert [str(call.url) for call in calls] == [crs_file_locator(result.selection)]


def test_acquire_report_with_no_html_in_the_selection_goes_straight_to_pdf():
    """With no HTML in the selection, acquire_report still selects the numbered PDF."""
    transport = Transport(response())
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire_report(REPORT_SELECTION_NO_HTML)
    assert result.file.selection == SELECTION and result.request_count == 1
    assert len(transport.calls) == 1 and str(transport.calls[0].url) == LOCATOR


def test_acquire_report_never_uses_html_for_a_superseded_version():
    """A superseded version never uses HTML."""
    transport = Transport(response())  # exactly one queued: a second (HTML) request would raise KeyError
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire_report(REPORT_SELECTION, version=4)
    assert result.selection == result.file.selection == CrsFileSelection("IF", "IF12853", 4)
    assert len(transport.calls) == 1
    assert str(transport.calls[0].url) == crs_file_locator(CrsFileSelection("IF", "IF12853", 4))


@pytest.mark.parametrize(
    "answer,error,message",
    [
        (response(b"<!DOCTYPE html>404", 404, content_type="text/html"), CrsFileUnavailableError, "HTTP 404"),
        (response(b"", 410), CrsFileUnavailableError, "HTTP 410"),
        (html_response(), CrsFileSourceError, "Content-Type"),
        (response(PREFIX), CrsFileSourceError, "incomplete"),
    ],
)
def test_numbered_report_refusal_retains_evidence_without_using_html(answer, error, message):
    """An unavailable or invalid numbered PDF stays explicit even if HTML is advertised."""
    transport = Transport(answer)
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(error, match=message) as raised:
        source.acquire_report(REPORT_SELECTION)
    assert isinstance(raised.value.refused_response, RefusedResponse)
    assert raised.value.refused_response.response_bytes is not None
    assert raised.value.crs_file_acquisition["selection"]["version"] == 10
    assert [str(call.url) for call in transport.calls] == [PDF_LOCATOR_FOR_HTML_REPORT]


def test_a_separate_html_observation_is_unbound_even_when_numbered_formats_are_available():
    """The HTML observation retains its bytes and time without inheriting the PDF version."""
    observed_at = datetime(2026, 11, 6, 21, 0, tzinfo=UTC)
    transport = Transport(html_response())
    with CrsFileAcquirer(budget=BUDGET, transport=transport, clock=lambda: observed_at) as source:
        result = source.acquire_report_html(REPORT_SELECTION.html)
    assert result.capture.body == HTML_BODY
    assert result.capture.observed_at == "2026-11-06T21:00:00Z"
    assert asdict(result.selection) == {"family": "IF", "report_id": "IF12853"}
    assert asdict(result.html) == {"selection": asdict(result.selection), "byte_size": len(HTML_BODY)}


@pytest.mark.parametrize(
    "answer,message",
    [
        (html_response(b"<html>Request Rejected</html>", status=403), "refused access"),
        (html_response(ADVERSARIAL_CITATION_BODY), "does not state the requested report id"),
        (html_response(content_type="application/octet-stream"), "Content-Type"),
    ],
)
def test_separate_html_refusal_retains_its_bytes_and_selection(answer, message):
    """Direct HTML observations preserve access and content mismatch evidence."""
    transport = Transport(answer)
    with (
        CrsFileAcquirer(budget=BUDGET, transport=transport) as source,
        pytest.raises(CrsFileSourceError, match=message) as raised,
    ):
        source.acquire_report_html(REPORT_SELECTION.html)
    assert raised.value.refused_response.response_bytes is not None
    assert raised.value.crs_file_acquisition["selection"] == {"family": "IF", "report_id": "IF12853"}
    assert [str(call.url) for call in transport.calls] == [HTML_LOCATOR]


def test_report_acquisition_preserves_publisher_stated_family_instead_of_inferring_it():
    """The maintained entry point requests the stated RA path for an RL report."""
    selection = crs_report_selection([{"format": "PDF", "url": STATED[3][0]}])
    transport = Transport(response())
    with CrsFileAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire_report(selection)
    assert result.selection.family == "RA"
    assert [str(call.url) for call in transport.calls] == [STATED[3][0]]


@pytest.mark.parametrize("version", [False, 0, "10", 10_000])
def test_invalid_report_version_refuses_before_any_request(version):
    """Invalid numbered selections never spend a request."""
    transport = Transport()
    with (
        CrsFileAcquirer(budget=BUDGET, transport=transport) as source,
        pytest.raises(CrsFileSourceError, match="version"),
    ):
        source.acquire_report(REPORT_SELECTION, version=version)
    assert transport.calls == []


def test_acquire_report_uses_one_request_even_when_html_is_offered():
    """One request suffices for the numbered version, with no HTML fallback budget."""
    budget_one = CrsFileBudget(1, 8 * 1024 * 1024, 7, 0)
    transport = Transport(response())
    with CrsFileAcquirer(budget=budget_one, transport=transport) as source:
        result = source.acquire_report(REPORT_SELECTION)
    assert len(transport.calls) == result.request_count == 1
