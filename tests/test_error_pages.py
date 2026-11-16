"""The one shared error-page classifier: walls, publisher error pages, interstitial titles and shape.

The wall and shell cases are ported from the ladder's suite, where these checks used to live;
the real pages under ``fixtures/error_pages`` (and CBO's DataDome capture) plant one publisher
page per family so the vocabulary is tested against bytes it did not write.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from spicy_docs.reading.error_pages import (
    GOVINFO_ERROR_PAGE_URL,
    check_not_govinfo_error_page,
    detect_error_page,
    detect_spa_shell,
    detect_wall,
    error_page_title,
    has_govinfo_error_marker,
    is_govinfo_error_url,
    sniff,
)
from spicy_docs.sources import walled_fetch
from spicy_docs.sources.fec.metadata import parse_page_links
from spicy_docs.sources.walled_fetch import Transport, WalledFetchResult

FIXTURES = Path(__file__).parent / "fixtures"
PAGES = FIXTURES / "error_pages"


@pytest.mark.parametrize(
    ("body", "marker"),
    [
        (b"<title>Access Denied</title>", "Access Denied"),
        (b"errors.edgesuite.net said no", "errors.edgesuite.net"),
        (b"Server: AkamaiGHost", "AkamaiGHost"),
        (b"<title>Attention Required! | Cloudflare</title>", "Attention Required! | Cloudflare"),
        (b"Just a moment...", "Just a moment"),
        (b"Cloudflare Ray ID: 1234", "Cloudflare Ray ID"),
        (b"cf-ray: 1234", "cf-ray"),
        (b"You are unable to access", "You are unable to access"),
        (b"please solve the captcha", "captcha"),
        (b"<results><investigations>", None),
        (b"%PDF-1.4", None),
        # cbo.gov's DataDome challenge loads from DataDome's host; a genuine
        # cbo.gov page carries only DataDome's ddjskey tag, never that host.
        (b"<script src='https://ct.captcha-delivery.com/c.js'></script>", "captcha-delivery.com"),
        (b"<script>window.ddjskey='A5C4';window.ddoptions={};</script>", None),
        # Measured 2026-09-24: the real FCC ECFS React shell carries Akamai Bot
        # Manager's script tag while being the publisher's page, so that
        # string alone is never a wall.
        (b"<!doctype html><div id=root><script>bazadebezolkohpepadr.js</script>", None),
    ],
)
def test_detect_wall_names_each_vocabulary_marker(body: bytes, marker: str | None) -> None:
    assert detect_wall(body) == marker


def test_detect_wall_prefers_the_seed_marker_when_two_match() -> None:
    body = b"<HTML><TITLE>Access Denied</TITLE>You don't have permission to access"
    assert detect_wall(body) == "You don't have permission to access"


@pytest.mark.parametrize(
    ("body", "refusal", "marker", "family"),
    [
        (b"<title>Attention Required! | Cloudflare</title>", False, "Attention Required! | Cloudflare", "cloudflare"),
        (b"errors.edgesuite.net said no", False, "errors.edgesuite.net", "akamai"),
        (b"<title>Access Denied</title>", False, None, None),
        (b"<title>Access Denied</title>", True, "Access Denied", "akamai"),
        (b"Just a moment...", True, "Just a moment", "cloudflare"),
        (b"please solve the captcha", True, "captcha", "generic"),
        (b"%PDF-1.4 Access Denied Cloudflare Ray ID", True, None, None),
        (b" " * (64 * 1024) + b"Cloudflare Ray ID", True, None, None),
    ],
)
def test_detect_wall_reads_generic_words_only_on_a_refusal_and_names_the_family(body, refusal, marker, family):
    """Block-page chrome walls any answer; generic words, a PDF and bytes past the scanned head never wall a 2xx."""
    wall = detect_wall(body, refusal=refusal)
    assert wall == marker
    assert (wall.family if wall is not None else None) == family
    if wall is not None:
        assert repr(wall) == repr(marker), "a quoted marker reads exactly as its text"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b'<div id="root"></div>', True),
        (b'<!doctype html><html><body><div id="root"></div></body></html>', True),
        (b"You need to enable JavaScript to run this app.", True),
        (b'<div id="root"></div>You don\'t have permission to access', False),
        (b'<div id="root"></div>Just a moment...', False),
        (b"%PDF-1.4", False),
        (b"<html>plain page</html>", False),
        (b"", False),
    ],
)
def test_detect_spa_shell_names_the_viewer_shell_and_never_a_wall(body: bytes, expected: bool) -> None:
    assert detect_spa_shell(body) is expected


@pytest.mark.parametrize(
    ("path", "status", "url", "family", "wall"),
    [
        (PAGES / "akamai-fcc-ecfs-document-403.html", 403, "https://www.fcc.gov/ecfs/document/1/1", "akamai", True),
        (PAGES / "cloudflare-cftc-portal-403.html", 403, "https://comments.cftc.gov/x", "cloudflare", True),
        (PAGES / "cloudfront-regulations-gov-403.html", 403, "https://downloads.regulations.gov/x", "cloudfront", True),
        (FIXTURES / "cbo" / "cbo-datadome-challenge.html", 403, "https://www.cbo.gov/x", "datadome", True),
        (PAGES / "s3-regulations-gov-access-denied-403.xml", 403, None, "s3-access-denied", False),
        (PAGES / "govinfo-error-page-200.html", 200, GOVINFO_ERROR_PAGE_URL, "govinfo-error", False),
        # The ladder's direct rung follows no redirect: the error page at the requested locator is named by its bytes.
        (
            PAGES / "govinfo-error-page-200.html",
            200,
            "https://www.govinfo.gov/content/pkg/X/xml/X.xml",
            "govinfo-error",
            False,
        ),
    ],
)
def test_each_real_page_is_named_by_its_family(path: Path, status: int, url: str | None, family: str, wall: bool):
    page = detect_error_page(path.read_bytes(), status_code=status, url=url)
    assert page is not None and page.family == family and page.wall is wall


@pytest.mark.parametrize("name", ["akamai-fcc-ecfs-document-403.html", "cloudflare-cftc-portal-403.html"])
def test_block_pages_served_with_200_are_still_walls(name: str):
    """A proxy can hand back the block page as its own 200; chrome or its title still names it."""
    page = detect_error_page((PAGES / name).read_bytes(), status_code=200, url="https://example.gov/x")
    assert page is not None
    assert page.wall or page.family == "interstitial-title"


def test_the_real_cloudflare_challenge_is_a_wall_on_a_refusal_and_an_interstitial_on_a_200():
    """No proxy 200 interstitial was ever retained; the real challenge read as a 200 stands in for one."""
    body = (PAGES / "cloudflare-challenge-cftc-pdf.html").read_bytes()
    refused = detect_error_page(body, status_code=403)
    assert refused is not None and refused.family == "cloudflare" and refused.wall
    passed_through = detect_error_page(body, status_code=200, media_types=("application/pdf",))
    assert passed_through is not None and passed_through.family == "interstitial-title"
    assert passed_through == "Just a moment..."


def test_s3_access_denied_is_a_publisher_document_not_akamais_words():
    """S3's <Message>Access Denied</Message> carries Akamai's refusal words; the document is named first."""
    body = (PAGES / "s3-regulations-gov-access-denied-403.xml").read_bytes()
    assert detect_wall(body, refusal=True) == "Access Denied"
    page = detect_error_page(body, status_code=403)
    assert page is not None and page.family == "s3-access-denied" and not page.wall


def test_govinfo_witnesses_stay_separable_and_the_body_one_is_host_scoped():
    page = (PAGES / "govinfo-error-page-200.html").read_bytes()
    assert is_govinfo_error_url("https://www.govinfo.gov/error?x=1")
    assert not is_govinfo_error_url("https://www.govinfo.gov/app/details/X")
    assert has_govinfo_error_marker(page) and not has_govinfo_error_marker(b"<html>bill text</html>")
    with pytest.raises(ValueError, match="mine"):
        check_not_govinfo_error_page(page, "https://www.govinfo.gov/x", error_type=ValueError, message="mine")
    check_not_govinfo_error_page(b"<bill/>", "https://www.govinfo.gov/x", error_type=ValueError, message="mine")
    # Another host's page that merely links GovInfo's error page is not GovInfo's soft-404.
    quoted = b"<html><p>The link https://www.govinfo.gov/error is broken.</p></html>"
    assert detect_error_page(quoted, status_code=200, url="https://comments.cftc.gov/x") is None


@pytest.mark.parametrize(
    "title",
    [
        "Request Rejected",
        "Access Denied | Federal Election Commission",
        "Please verify you are human - FEC",
        "Just a moment...",
    ],
)
def test_fec_collection_pages_keep_their_own_phrase_search(title: str):
    """FEC's collection reader still refuses these phrases anywhere in an FEC title."""
    with pytest.raises(ValueError, match="challenge page"):
        parse_page_links(f"<title>{title} | FEC</title>".encode(), url="https://www.fec.gov/")


@pytest.mark.parametrize(
    ("title", "phrase"),
    [
        # SpicyRegs' FEC context pages counted these whole titles as failed pages.
        (" Server Error ", "Server Error"),
        ("403 Forbidden", "403 Forbidden"),
        ("404 Not Found", "404 Not Found"),
        ("access denied", "access denied"),
        # Interstitial titles, whole.
        ("Just a moment...", "Just a moment..."),
        ("Request Rejected", "Request Rejected"),
        ("Verify you are human", "Verify you are human"),
        # A document quoting a phrase is not an error page.
        ("Access Denied: Barriers to Veterans Care | House Committee", None),
        ("Just a Moment Act", None),
        ("Please verify you are human - FEC", None),
        ("Campaign finance data | FEC", None),
        ("Server error codes explained | FEC", None),
    ],
)
def test_error_page_title_matches_only_a_whole_error_title(title: str, phrase: str | None):
    assert error_page_title(title) == phrase


QUOTING_TITLES = (
    "Access Denied: Barriers to Veterans Care",
    "Request Rejected? A Review of Appeals",
    "Just a Moment Act",
    "How to Verify You Are Human Online",
)


@pytest.mark.parametrize(
    "body",
    [
        (
            b"<!DOCTYPE html><html><head><title>Access Denied: Barriers to Veterans Care | House Committee"
            b"</title></head><body><h1>Request Rejected? Just a Moment Act; verify you are human</h1></body></html>"
        ),
        *(
            b'<?xml version="1.0"?><mods xmlns="http://www.loc.gov/mods/v3"><titleInfo><title>'
            + title.encode()
            + b"</title></titleInfo></mods>"
            for title in QUOTING_TITLES
        ),
        *(
            b'<?xml version="1.0"?><uscDoc xmlns="http://xml.house.gov/schemas/uslm/1.0"><meta>'
            b"<dc:title>" + title.encode() + b"</dc:title></meta><title>" + title.encode() + b"</title></uscDoc>"
            for title in QUOTING_TITLES
        ),
    ],
)
def test_documents_that_quote_the_phrases_return_clean_through_the_ladder(body: bytes):
    """A document quoting all four phrases in titles is the publisher's answer, HTML or MODS/USLM XML."""
    url = "https://www.govinfo.gov/content/pkg/X/mods.xml"
    answer = walled_fetch._classify_answer(Transport.ZYTE_HTTP, url, 200, "text/html", body, "req-1")
    assert isinstance(answer, WalledFetchResult)
    assert detect_error_page(body, status_code=200, url=url) is None


@pytest.mark.parametrize(
    ("body", "status", "media_types", "family"),
    [
        (b"<html><head><title>Just a moment...</title></head></html>", 200, None, "interstitial-title"),
        (b"<html><head><title>Just a moment...</title></head></html>", 403, None, "cloudflare"),
        (b"<html><title>Server&#32;Error</title></html>", 200, None, "interstitial-title"),
        (b"<html><title>404 Not Found</title></html>", 404, None, "interstitial-title"),
        (
            b"<!doctype html><html><body>Please wait</body></html>",
            200,
            ("text/xml", "application/xml"),
            "unexpected-html",
        ),
        (b'<?xml version="1.0"?><!DOCTYPE html><html/>', 200, ("application/pdf",), "unexpected-html"),
        (b"<!doctype html><html><body>Please wait</body></html>", 200, ("text/html",), None),
        (b"<!doctype html><html><body>Please wait</body></html>", 200, None, None),
        (b"<senators><senator/></senators>", 200, ("text/xml",), None),
        (b'{"ok": true}', 200, ("application/json",), None),
        (b"", 200, ("application/pdf",), None),
        (b"%PDF-1.7 <title>Access Denied</title>", 200, ("application/pdf",), None),
        # A publisher's own prose quoting the generic words is not an error page on a 2xx.
        (b"<p>Comment: the captcha on the form failed. Just a moment ago I tried again.</p>", 200, None, None),
    ],
)
def test_detect_error_page_on_one_answer(body: bytes, status: int, media_types, family: str | None):
    page = detect_error_page(body, status_code=status, url="https://www.senate.gov/x", media_types=media_types)
    assert (page.family if page is not None else None) == family


def test_sniff_reads_past_the_prolog_ported_from_spicy_regs():
    assert sniff((PAGES / "govinfo-error-page-200.html").read_bytes()[:4096]) == "html"
    assert sniff(b'\xef\xbb\xbf<?xml version="1.0"?><!DOCTYPE html><html/>') == "html"
    assert sniff(b'<?xml version="1.0"?><uscDoc/>') == "xml"
    assert sniff(b"  [1, 2]") == "json" and sniff(b"") == "empty"
    assert sniff(b"%PDF-1.4") == "pdf" and sniff(b"PK\x03\x04") == "zip" and sniff(b"BZh9") == "bzip2"
    assert sniff(b"<br />\n<b>Warning</b>") == "html"


@pytest.mark.parametrize(
    "pdf_or_extracted_body",
    [
        (
            b"%PDF-1.7\n1 0 obj\n<< /Title (Access Denied: FOIA Review of 403 Forbidden Cloudflare Outages) >>\n"
            b"stream\n403 Forbidden Access Denied Attention Required! | Cloudflare Cloudflare Ray ID: 8a1b2c\nendstream"
        ),
        b"\xef\xbb\xbf\r\n%PDF-1.5\n403 Forbidden Access Denied captcha-delivery.com <Code>AccessDenied</Code>",
        b"PK\x03\x04\x14\x00\x00\x00403 Forbidden Access Denied Cloudflare Ray ID",
    ],
)
@pytest.mark.parametrize("status", [None, 200, 403])
def test_pdf_and_archive_payloads_discussing_403_forbidden_or_cloudflare_never_misclassify(
    pdf_or_extracted_body: bytes, status: int | None
) -> None:
    assert detect_wall(pdf_or_extracted_body, refusal=True) is None
    assert detect_error_page(pdf_or_extracted_body, status_code=status, url="https://www.gao.gov/x.pdf") is None


def test_extracted_plain_text_and_html_articles_discussing_403_forbidden_or_waf_outages_return_none() -> None:
    prose = (
        b"FOIA Oversight Report: Requesters encountered '403 Forbidden', 'Access Denied', "
        b"'Cloudflare Ray ID: 99aa11', 'errors.edgesuite.net', 'Attention Required', 'Just a moment', "
        b"'cf-ray', 'Request blocked', and 'captcha' during the portal outage."
    )
    assert detect_error_page(prose) is None
    assert detect_error_page(prose, status_code=200, source_format="pdf") is None

    # Raw HTML error/wall response served for a requested PDF (even with source_format="pdf" or quoting %PDF-) MUST fire:
    html_wall_on_pdf = detect_error_page(
        b"<html><title>403 Forbidden</title><body>Cloudflare Ray ID: 99aa11</body></html>",
        source_format="pdf",
    )
    assert html_wall_on_pdf is not None and html_wall_on_pdf.family == "cloudflare"

    html_quoting_pdf_magic = detect_error_page(
        b"<html><head><title>403 Forbidden</title></head><body>Expected %PDF- header</body></html>"
    )
    assert html_quoting_pdf_magic is not None and html_quoting_pdf_magic.family == "interstitial-title"

    # HTML refusal body without recorded status_code still detects generic refusal markers (INVARIANT 8):
    unstated_html_refusal = detect_error_page(b"<html><body>Access Denied</body></html>")
    assert unstated_html_refusal == "Access Denied" and unstated_html_refusal.family == "akamai"

    # 2xx HTML article quoting refusal phrases in prose returns None:
    html_article = (
        b"<!doctype html><html><head><title>FOIA Portal Outage Analysis</title></head>"
        b"<body><p>Users saw 403 Forbidden and Access Denied responses during the outage.</p></body></html>"
    )
    assert detect_error_page(html_article, status_code=200) is None

    # Genuine HTML error titles still fire without requiring status_code:
    html_403 = (
        b"<!doctype html><html><head><title>403 Forbidden</title></head><body><h1>403 Forbidden</h1></body></html>"
    )
    found = detect_error_page(html_403)
    assert found is not None and found.family == "interstitial-title" and found == "403 Forbidden"
