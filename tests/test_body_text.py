"""One text derivation per rendition, each on a real publisher response.

The htm, txt and xml fixtures are exact publisher bytes; the PDF branch reads
the captured PyMuPDF page text under `tests/fixtures/gpo_pdf_text/`, so no PDF
is decoded here. The one live case is marked `integration`.
"""

from __future__ import annotations

import hashlib
import json
import os
from itertools import pairwise
from pathlib import Path

import pytest

from spicy_docs.extraction.body_text import (
    RENDITION_CLEANUP_RULES,
    RENDITION_DERIVATIONS,
    RENDITION_MEDIA_TYPES,
    BodyText,
    BodyTextError,
    RenditionCleanup,
    body_text,
    rendition_text,
)
from spicy_docs.extraction.gpo_normalize import GpoCleanupRecord, normalize_gpo_glyphs, normalize_gpo_pages
from spicy_docs.extraction.model import PageContent, PageResult, TextBlock
from spicy_docs.sources.agency_reports.report_blocks import parse_agency_blocks
from spicy_docs.sources.govinfo.bodies import BODY_PREFERENCE, PACKAGE_BODY_FORMATS

BODIES = Path(__file__).parent / "fixtures" / "govinfo_bodies"
BILLS = Path(__file__).parent / "fixtures" / "govinfo_bills"
PDF_TEXT = Path(__file__).parent / "fixtures" / "gpo_pdf_text"
PAGES = Path(__file__).parent / "fixtures" / "congressional_pages"
ENV_FILE = Path(os.environ.get("SPICY_DOCS_ENV_FILE", Path.home() / "Work/spicy-stack/spicy-docs/.env"))

HRPT1_HTM = (BODIES / "body-CRPT-119hrpt1.htm").read_bytes()
HRPT105_HTM = (BODIES / "body-CRPT-119hrpt105.htm").read_bytes()
CDIR_TXT = (BODIES / "body-CDIR-2026-02-20.excerpt.txt").read_bytes()
BILL_XML = (BILLS / "text-119hr6028ih.xml").read_bytes()
BILL_USLM = (BILLS / "uslm-119hconres11enr.xml").read_bytes()
HRPT105_PDF_PAGES: tuple[str, ...] = tuple(json.loads((PDF_TEXT / "CRPT-119hrpt105.json").read_text()))
STATEMENT_PAGE = (PAGES / "waysandmeans-johnson-opening-statement-2011-09-23.html").read_bytes()


class FakeExtractor:
    """Replays captured PyMuPDF page text, so the PDF branch needs no PDF."""

    def __init__(self, pages: tuple[str, ...]) -> None:
        self.pages = pages
        self.media_types: list[str] = []

    def extract(self, source: bytes, *, media_type: str):
        self.media_types.append(media_type)
        for number, text in enumerate(self.pages, start=1):
            yield PageResult({"page": number}, PageContent((TextBlock(text),), ()))


# ---------------------------------------------------------------------------
# The tables, and the one place they must agree with the grammar.
# ---------------------------------------------------------------------------


def test_the_derivation_table_covers_exactly_the_package_body_grammar() -> None:
    """`body_text` restates PACKAGE_BODY_FORMATS rather than importing upward; pin them equal."""
    assert set(RENDITION_DERIVATIONS) == set(PACKAGE_BODY_FORMATS)
    assert set(RENDITION_MEDIA_TYPES) == set(PACKAGE_BODY_FORMATS)
    for name, body_format in PACKAGE_BODY_FORMATS.items():
        assert RENDITION_MEDIA_TYPES[name] == body_format.media_types
    assert set(BODY_PREFERENCE) == set(RENDITION_DERIVATIONS)


def test_every_cleanup_rule_names_renditions_the_table_knows() -> None:
    """Cleanup rules are distinct, name known renditions (never pdf, whose rules live in gpo_normalize) and carry an
    artifact.
    """
    names = [rule.name for rule in RENDITION_CLEANUP_RULES]
    assert len(names) == len(set(names))
    for rule in RENDITION_CLEANUP_RULES:
        assert rule.renditions and set(rule.renditions) <= set(RENDITION_DERIVATIONS)
        assert "pdf" not in rule.renditions  # the PDF branch's rules are gpo_normalize.METADATA_RULES
        assert rule.artifact


# ---------------------------------------------------------------------------
# One derivation per rendition, each on real publisher bytes.
# ---------------------------------------------------------------------------


def test_htm_rendition_reads_the_pre_wrapper_and_drops_the_title_metadata() -> None:
    """The htm branch reads only the pre wrapper (4 markup elements, 591 metadata chars), dropping title metadata
    while keeping the printed heading.
    """
    derived = rendition_text(HRPT1_HTM, rendition="htm", media_type="text/html")

    assert isinstance(derived, BodyText)
    assert derived.rendition == "htm"
    assert derived.derivation == "markup-reader"
    assert derived.media_type == "text/html"
    assert derived.byte_size == len(HRPT1_HTM) == 13953
    assert derived.pages is None
    record = derived.record
    assert isinstance(record, RenditionCleanup)
    # The wrapper is html/title/body/pre and nothing else; only its text survives.
    assert record.markup_elements == 4
    assert record.metadata_element_chars == 591
    assert "PROVIDING FOR CONSIDERATION OF THE BILL" in derived.text
    assert "<pre>" not in derived.text and "<title>" not in derived.text
    # The title's own spelling of the heading is gone; the printed one stays.
    assert "House Report 119-1 - PROVIDING" not in derived.text


@pytest.mark.parametrize(("package_id", "bullets"), [("CRPT-112hrpt747", 297), ("CRPT-118hrpt963", 308)])
def test_htm_rendition_reads_a_body_with_more_unclosed_tags_than_the_generic_depth(package_id, bullets) -> None:
    """GPO prints a literal ``<bullet>`` it never closes in an activity report's ``<pre>``; the tolerant HTML grammar
    keeps each one open until ``</pre>``. Both reports refused nightly at the generic depth of 256 (ss-wxrf). The
    htm branch builds no tree, so its depth is bounded by the event bound and both read; the trimmed fixtures keep
    every bullet line verbatim.
    """
    from spicy_docs.reading.markup import MarkupReadError, read_html_events

    body = (BODIES / f"body-{package_id}.trimmed.htm").read_bytes()
    assert body.count(b"<bullet>") == bullets
    with pytest.raises(MarkupReadError, match="nesting depth"):
        read_html_events(body)
    derived = rendition_text(body, rendition="htm", media_type="text/html")
    assert derived.record.markup_elements == 4 + bullets
    assert "[From the U.S. Government Publishing Office]" in derived.text
    assert "<bullet>" not in derived.text and "</pre>" not in derived.text


def test_txt_rendition_normalizes_crlf_and_keeps_the_leading_layout() -> None:
    """The txt branch counts 111 normalized line endings and 52 stripped trailing-space lines, while keeping GPO's
    leading layout.
    """
    derived = rendition_text(CDIR_TXT, rendition="txt", media_type="text/plain")

    assert derived.derivation == "text-rendition-cleanup"
    assert derived.rendition == "txt"
    assert derived.pages is None
    record = derived.record
    assert isinstance(record, RenditionCleanup)
    assert record.markup_events == 0 and record.markup_elements == 0
    assert record.line_endings_normalized == 111
    assert record.trailing_space_lines == 52
    assert "\r" not in derived.text
    assert "Official Congressional Directory" in derived.text
    # Leading spaces are GPO's centering and stay; trailing ones go.
    assert any(line.startswith("  ") for line in derived.text.split("\n"))
    assert all(line == line.rstrip() for line in derived.text.split("\n"))


def test_xml_rendition_keeps_element_boundaries_as_line_breaks() -> None:
    """Block structure survives while metadata and indentation leave the prose."""
    derived = rendition_text(BILL_XML, rendition="xml", media_type="application/xml")

    assert derived.derivation == "markup-reader"
    assert derived.pages is None
    record = derived.record
    assert isinstance(record, RenditionCleanup)
    assert record.element_line_breaks == 4
    # The pretty-print indentation between elements is formatting, not content.
    assert record.metadata_element_chars == 81
    lines = derived.text.split("\n")
    assert "119th CONGRESS" in lines
    assert "H. R. 6028" in lines
    assert "Short title" in lines
    # Two elements' text never runs together on one line.
    assert "119th CONGRESSH. R. 6028" not in derived.text
    assert all(line.strip() for line in lines)


def test_uslm_rendition_takes_the_same_markup_reader_branch_as_xml() -> None:
    """B7: USLM's root varies by bill type (this one is <resolution>), so it reads as generic XML."""
    derived = rendition_text(BILL_USLM, rendition="uslm", media_type="application/xml")

    assert derived.derivation == RENDITION_DERIVATIONS["uslm"] == "markup-reader"
    assert derived.rendition == "uslm"
    assert derived.pages is None
    record = derived.record
    assert isinstance(record, RenditionCleanup)
    # The retained USLM fixture keeps the native body while dropping its meta container.
    assert record.markup_elements == 42
    assert record.element_line_breaks == 12
    assert record.metadata_element_chars == 436
    assert record.line_endings_normalized == 0
    lines = derived.text.split("\n")
    assert "119 HCONRES 11 ENR: Concurrent Resolution" not in derived.text
    assert "Concurrent Resolution" in lines
    assert "Resolved by the House of Representatives (the Senate concurring)," in derived.text
    assert all(line.strip() for line in lines)


def test_pdf_rendition_is_extraction_then_gpo_normalization() -> None:
    """The PDF branch reports three extracted pages joined by newline, gpo-normalized with footers on and line
    numbers off.
    """
    extractor = FakeExtractor(HRPT105_PDF_PAGES)
    derived = rendition_text(b"%PDF-1.4\nstub", rendition="pdf", extractor=extractor)

    assert extractor.media_types == ["application/pdf"]
    assert derived.derivation == "pdf-extraction-gpo-normalized"
    assert derived.media_type == "application/pdf"
    assert derived.pages is not None and len(derived.pages) == 3
    # The text is the pages joined the way report_blocks._flatten joins them.
    assert derived.text == "\n".join(derived.pages)
    record = derived.record
    assert isinstance(record, GpoCleanupRecord)
    assert record.line_numbers is False and record.gpo_footers is True
    assert normalize_gpo_pages(HRPT105_PDF_PAGES)[0] == derived.pages


@pytest.mark.parametrize(
    ("data", "rendition", "media_type"),
    [
        (HRPT1_HTM, "htm", "text/html"),
        (CDIR_TXT, "txt", "text/plain"),
        (BILL_XML, "xml", "application/xml"),
        (BILL_USLM, "uslm", "application/xml"),
    ],
)
def test_every_rendition_yields_nonempty_text_and_its_own_derivation(
    data: bytes, rendition: str, media_type: str
) -> None:
    """Every rendition yields non-empty text carrying its declared derivation and byte size."""
    derived = rendition_text(data, rendition=rendition, media_type=media_type)
    assert derived.text.strip()
    assert derived.derivation == RENDITION_DERIVATIONS[rendition]
    assert derived.byte_size == len(data)


# ---------------------------------------------------------------------------
# The cleanup rules, each with a before and an after.
# ---------------------------------------------------------------------------


def test_line_ending_rule() -> None:
    """CRLF is normalized to LF and the two endings are counted."""
    before = "Calendar No. 140\r\n113th Congress\r\n"
    after = rendition_text(before.encode(), rendition="txt")
    assert after.text == "Calendar No. 140\n113th Congress\n"
    assert after.record.line_endings_normalized == 2


def test_end_of_text_marker_rule() -> None:
    """A trailing end-of-text marker becomes a blank line and is counted."""
    before = "the last line\n\x1a\n"
    after = rendition_text(before.encode(), rendition="txt")
    assert after.text == "the last line\n\n"
    assert after.record.end_of_text_markers == 1


def test_gpo_quote_pair_rule_collapses_both_spellings_to_one_double_quote() -> None:
    """GPO spells one quotation ``/'' in htm and curly-doubled in its PDF."""
    htm = rendition_text(b"the ``Review of Final Rule'' resolution", rendition="txt")
    assert htm.text == 'the "Review of Final Rule" resolution'
    assert htm.record.quote_pairs_collapsed == 2
    # The same sentence as PyMuPDF renders it from the PDF, through the shared rule.
    assert normalize_gpo_glyphs("the ‘‘Review of Final Rule’’ resolution") == htm.text


def test_trailing_space_rule_keeps_leading_layout() -> None:
    """Trailing spaces are stripped and counted while the leading layout indent stays."""
    before = "        Mr. Chairman   \nbody   \n"
    after = rendition_text(before.encode(), rendition="txt")
    assert after.text == "        Mr. Chairman\nbody\n"
    assert after.record.trailing_space_lines == 2


def test_a_self_closing_title_does_not_swallow_the_body() -> None:
    """`<title/>` has no end tag; counting it open would drop everything after it."""
    derived = rendition_text(b"<html><title/><body><pre>REAL BODY</pre></body></html>", rendition="htm")
    assert "REAL BODY" in derived.text
    assert derived.record.metadata_element_chars == 0


LOADER = b'<script data-cfasync="false" src="/cdn-cgi/scripts/5c5dd728/cloudflare-static/email-decode.min.js"></script>'


@pytest.mark.parametrize(
    ("body", "text", "dropped"),
    [
        # A `<` in code is not a tag, and neither is a `</` that does not close the script.
        (b"<p>a</p><script>if (1 < 2) run();</script><p>b</p>", "a\nb", "if (1 < 2) run();"),
        (b"<script>var s = '</p><b>x</b>'; if (a<b) {}</script>kept", "kept", "var s = '</p><b>x</b>'; if (a<b) {}"),
        # `</script>` in a string does close it, in a browser too, which then shows the rest.
        (b"<script>var s = '</script>';</script>after", "';after", "var s = '"),
        (
            b'<script type="application/ld+json">{"@context":"https://schema.org","name":"a</b>"}</script>Seen',
            "Seen",
            '{"@context":"https://schema.org","name":"a</b>"}',
        ),
        (b"<style>p > a { color: red }</style>Seen", "Seen", "p > a { color: red }"),
        # The reader parses these two as ordinary markup; a scripting browser shows neither.
        (b'<p>a</p><noscript><img src="x"><p>Enable JavaScript</p></noscript><p>b</p>', "a\nb", "Enable JavaScript"),
        (b"<p>a</p><template><li>row</li></template><p>b</p>", "a\nb", "row"),
        (
            b"<noscript>one<style>two</style>three<template>four<template>five</template>six</template>seven</noscript>eight",
            "eight",
            "onetwothreefourfivesixseven",
        ),
        (b"<SCRIPT>x()</SCRIPT>a<Style>b{}</STYLE>c<NoScript>d</NOSCRIPT>e<TEMPLATE>f</template>g", "aceg", "x()b{}df"),
        # Inside the `<pre>` whose whitespace is the layout: the lines around it stay as they are.
        (b"<pre>line 1\n<script>s()</script>\nline 2\n<style>c{}</style></pre>", "line 1\n\nline 2\n", "s()c{}"),
        # Self-closed: the reader opens nothing, so nothing after it is lost. (A browser ignores the slash.)
        (b'<p>a</p><script src="x"/><style/><noscript/><template/><p>b</p>', "a\nb", ""),
        (b"a</script>b</noscript>c</style>d</template>e", "abcde", ""),
        # Never closed: the rest of the document is its content, as in a browser, and is counted.
        (b"<p>a</p><script>x()<p>b</p>", "a", "x()<p>b</p>"),
        (b"<p>a</p><style>p{}<p>b</p>", "a", "p{}<p>b</p>"),
        (b"<p>a</p><noscript><p>b</p>", "a", "b"),
        (b"<p>a</p><template><p>b</p>", "a", "b"),
        # An ancestor's end tag does not close it either.
        (b"<p>a</p><div><noscript>n</div>z", "a", "nz"),
    ],
)
def test_htm_drops_the_content_of_elements_that_are_not_body_text(body: bytes, text: str, dropped: str) -> None:
    """Script, JSON-LD, CSS, ``<noscript>`` and ``<template>`` content is not body text (ss-uxon); every expected
    text is written by hand, and ``metadata_element_chars`` counts exactly what was left out.
    """
    derived = rendition_text(body, rendition="htm")
    assert derived.text == text
    assert derived.record.metadata_element_chars == len(dropped)


@pytest.mark.parametrize(
    ("body", "text"),
    [
        # A browser ends <noscript> at the first </noscript> and shows "visible in a browser" and "more". The reader
        # parses its content as markup, where the raw-text <iframe> or <style> swallows that end tag.
        (b"<p>a</p><noscript><iframe src=x></noscript><p>visible in a browser</p><p>more</p>", "a"),
        (b"<noscript>n<style>css</noscript>after</style>tail", ""),  # a browser shows "aftertail"
        (b"<noscript>a<noscript>b</noscript>c</noscript>d", "d"),  # a browser shows "cd"
        # A browser renders a declarative shadow root.
        (b"<template shadowrootmode=open><p>shadow</p></template>", ""),
        # The other way, a leak: a browser keeps a commented <script>...</script> pair inside the script.
        (b"<script><!-- document.write('<script>y</script>'); --></script>", "'); -->"),
    ],
)
def test_where_the_htm_walk_and_a_browser_part_ways_is_pinned_as_a_known_limit(body: bytes, text: str) -> None:
    """Known limits, not wanted behaviour (``docs/decisions.md``): the first four lose text a browser shows. No
    measured body does any of it; a change to one of these is a change to what a host holds.
    """
    assert rendition_text(body, rendition="htm").text == text


@pytest.mark.parametrize(
    ("body", "text", "breaks"),
    [
        (b"<div>About</div><div>Chair</div>", "About\nChair", 1),
        (b"<p>One.</p><p>Two.</p>", "One.\nTwo.", 1),
        (b"<h1>Hearings</h1><p>Archived hearings.</p>", "Hearings\nArchived hearings.", 1),
        (b"<ul><li>2021</li><li>March</li><li>April</li></ul>", "2021\nMarch\nApril", 2),
        (
            b"<table><tr><th>Date</th><th>Title</th></tr><tr><td>02/25/20</td><td>Review</td></tr></table>",
            "Date\nTitle\n02/25/20\nReview",
            3,
        ),
        (b"<select><option>2021</option><option>March</option></select>", "2021\nMarch", 1),
        (b"1139 Longworth HOB<br>Washington<br/>D.C.", "1139 Longworth HOB\nWashington\nD.C.", 2),
        # Inline elements are part of the sentence: nothing is added inside it.
        (
            b'<p>The <b>quick</b> <a href="#">brown</a><span>ish</span> fox<sup>1</sup>.</p>',
            "The quick brownish fox1.",
            0,
        ),
        # Nested blocks are still one boundary, never a blank line.
        (b"<div><div><p>A</p></div></div><div><ul><li>B</li></ul></div>", "A\nB", 1),
        # Where the source already breaks the line, nothing is added; its whitespace stays as it is.
        (b"<div>A</div>\n  <div>B</div>", "A\nB", 1),
        (b"<div>A</div>\n\n<div>B</div>", "A\nB", 1),
        (b"<div>A</div>\ntail <b>text</b><div>B</div>", "A\ntail text\nB", 2),
        (b"<div>A</div>  <div>B</div>", "A\nB", 1),
        # A break separates two pieces of text: none leads or trails the document.
        (b"<div><p>A</p></div><p></p>", "A", 0),
        # <pre> is verbatim inside and a block outside.
        (b"<pre>a<div>b</div>c<br>d</pre>", "abcd", 0),
        (b"<p>Intro</p><pre>x  y\n  z</pre>after", "Intro\nx  y\n  z\nafter", 2),
        # A boundary inside a dropped element is not on the page.
        (b"foo<noscript><div>x</div></noscript>bar", "foobar", 0),
        # One break however many boundaries: no blank line, where a browser shows one for a doubled <br>.
        (b"a<br><br>b", "a\nb", 1),
        # A cell is a line, so an empty cell leaves none and a row is not kept together.
        (
            b"<table><tr><td>Smith</td><td></td><td>Yea</td></tr><tr><td>Jones</td><td>Nay</td></tr></table>",
            "Smith\nYea\nJones\nNay",
            3,
        ),
        # GPO's end-of-text marker is deleted afterwards, so it is not text to break a line for.
        (b"<html><body><pre>a</pre>\x1a</body></html>", "a", 0),
        (b"<pre>a</pre>\x1a<p>b</p>", "a\nb", 1),
    ],
)
def test_htm_text_from_two_block_elements_never_runs_together(body: bytes, text: str, breaks: int) -> None:
    """A block-level element or ``<br>`` between two pieces of visible text on one line breaks the line, once; every
    expected text is written by hand, and ``element_line_breaks`` counts the breaks added.
    """
    derived = rendition_text(body, rendition="htm")
    assert derived.text == text
    assert derived.record.element_line_breaks == breaks


def test_a_real_house_page_reads_one_block_to_a_line() -> None:
    """The House's Statement of Disbursements page (retained publisher bytes) sets its whole body on one source line:
    ``<h2>Introduction</h2><p>The Statement ...``. The pairs below were read off the markup by eye.
    """
    page = (Path(__file__).parent / "fixtures" / "house_disbursements_index" / "current.html").read_bytes()
    lines = rendition_text(page, rendition="htm", media_type="text/html").text.split("\n")
    stripped = [line.strip() for line in lines]

    def follows(first: str, second: str) -> bool:
        return any(a == first and b.startswith(second) for a, b in pairwise(stripped))

    # <h2>Introduction</h2><p>The Statement of Disbursements (SOD) is ...   (was "IntroductionThe Statement")
    assert follows("Introduction", "The Statement of Disbursements (SOD) is a quarterly public report")
    # <h2>Three Volumes</h2><ol><li><a><strong>Part 1 of 3</strong></a> (3.8MB PDF)<ul><li>House Leadership ...
    assert follows("Three Volumes", "Part 1 of 3 (3.8MB PDF)")
    assert follows("Part 1 of 3 (3.8MB PDF)", "House Leadership Offices, Salaries and Expenses")
    # ... in a single file</strong></a> (14.4MB PDF)<br>This version contains ...
    assert follows("View all three volumes in a single file (14.4MB PDF)", "This version contains a linked table")
    assert not any("IntroductionThe" in line or "VolumesPart" in line for line in lines)


def test_a_govinfo_shaped_body_keeps_its_layout_with_or_without_the_empty_script_govinfo_appends() -> None:
    """A GovInfo body is a title and one ``<pre>``; some also end in Cloudflare's empty loader."""
    body = (
        b"<html>\n<title> - REPORT</title>\n<body><pre>\n[House Report 1-1]\n\n"
        b"      COLUMN ONE     COLUMN TWO   \n``quoted''\n</pre></body>\n</html>\n"
    )
    expected = '\n\n\n[House Report 1-1]\n\n      COLUMN ONE     COLUMN TWO\n"quoted"\n\n\n'
    assert rendition_text(body, rendition="htm").text == expected
    with_loader = rendition_text(body.replace(b"</pre>", b"</pre>" + LOADER), rendition="htm")
    assert with_loader.text == expected
    assert with_loader.record.metadata_element_chars == len(" - REPORT")


@pytest.mark.parametrize(
    ("name", "text_sha256"),
    [
        ("body-CHRG-119jhrg60491.htm", "95f7e71e89aa1123bf673fba567c1efb9d7de397706eee6fe8bbed5aa29c1ac0"),
        ("body-CRPT-112hrpt747.trimmed.htm", "1302f59cdc1b293203b51138382e1214886f227397f4450f5c2fe9d0f705dce1"),
        ("body-CRPT-118hrpt963.trimmed.htm", "e8cd279b265005f08d95457ce8e6522938a71874eb545363e68460490e087880"),
        ("body-CRPT-119hrpt1.htm", "2dee7d3bfd5750b4e630678f7333e479c92fecd75b624c006c34b55b0d622cf8"),
        ("body-CRPT-119hrpt105.htm", "5c6d568599127f15e05501c05e036866dc4e161e1f0e7a561029d563fe8cc2cd"),
        ("body-CRPT-119hrpt494-pt2.htm", "b930ab1f1aa015fee7f69ec53a39a58c4d229445ccbe6695bf15f1da35cf9042"),
        ("body-CRPT-119hrpt649.htm", "e4f929e4f25d59399f4c0b7a725057577b0ae7caff00ff22803aebc6adb1d590"),
        ("body-CRPT-119hrpt796.htm", "484c96ce7d03f15bce3068bcbc81308f6c8571725e558b080a28e48b6191c850"),
        (
            "granule-body-CREC-2026-09-18-pt1-PgS4837-4.htm",
            "5658f3665e79454998ac0e9828e8d3ad1072e5bd3225e28609a27848993a85cc",
        ),
    ],
)
def test_every_govinfo_body_fixture_derives_the_text_it_did_before_the_rule_widened(name, text_sha256) -> None:
    """Each digest was taken at 808ef255 (0.83.0), when only ``<title>`` was dropped; the text is byte-identical."""
    derived = rendition_text((BODIES / name).read_bytes(), rendition="htm", media_type="text/html")
    assert hashlib.sha256(derived.text.encode()).hexdigest() == text_sha256


def test_a_congressional_web_page_reads_as_its_visible_text_not_its_json_ld_script_or_css() -> None:
    """ct-chc4: this Ways and Means statement's text opened on its schema.org graph. The page is unchanged publisher
    bytes (fixture README); every property below was read off the page by eye, and the dropped count by a regex over
    its decoded text, not by the reader.
    """
    assert hashlib.sha256(STATEMENT_PAGE).hexdigest() == (
        "0f75d772186645f126a6469d2557e13c3d2845124c07f570251bd240b26c5083"
    )
    derived = rendition_text(STATEMENT_PAGE, rendition="htm", media_type="text/html")
    text = derived.text

    # Nine <script> (JSON-LD graph, speculation rules, emoji settings and loader) and six <style>.
    for hidden in (
        '"@context"',
        "@graph",
        "href_matches",
        "sbiajaxurl",
        "wpEmojiSettingsSupports",
        "--wp--preset--",
        "contain-intrinsic-size",
        "#pum-12483",
        "sourceURL",
        "{",
        "}",
    ):
        assert hidden.encode() in STATEMENT_PAGE and hidden not in text
    # 115 title characters, 8,051 of script and 18,891 of CSS.
    assert derived.record.metadata_element_chars == 115 + 8_051 + 18_891

    # The head is all metadata, script and CSS, and only scripts follow the footer.
    words = text.split()
    assert words[:3] == ["Skip", "to", "content"]
    assert text.rstrip().endswith("1139 Longworth HOB Washington D.C. 20515 | P: (202) 225-3625")
    # Once, from the <h1>: the title's and the JSON-LD's copies are gone.
    heading = "Johnson Opening Statement: Joint Hearing on Work Incentives in Social Security Disability Programs"
    assert STATEMENT_PAGE.count(heading.encode()) > 1 and text.count(heading) == 1
    assert "September 23, 2011" in text
    assert "vulnerable citizens are at the center of a perfect storm." in text
    assert "While back home in August, I visited the Walgreens Distribution Center in Waxahachie, Texas." in text
    # Template whitespace becomes structural boundaries, without leading blank lines.
    assert derived.text.startswith("Skip to content\n")
    assert "\n\n" not in derived.text


def test_blank_lines_survive_the_htm_branch_because_the_parser_reads_them() -> None:
    """A heading's body is "the non-blank lines under it"; dropping blanks would merge blocks."""
    derived = rendition_text(HRPT105_HTM, rendition="htm", media_type="text/html")
    assert "\n\n" in derived.text
    assert derived.record.whitespace_only_lines == 0


# ---------------------------------------------------------------------------
# The parser comparison: does the report parser accept the htm rendition?
# ---------------------------------------------------------------------------


def test_the_htm_rendition_parses_into_the_same_blocks_as_the_pdf_text() -> None:
    """Pinned 2026-09-19 on CRPT-119hrpt105, the one package held in both renditions.

    The PDF side reproduces the pinned count: 11 header lines, 9 matched
    blocks after the mid-word-break guard. The htm side matches it on every
    real heading and is one block *shorter*, and that one block is right to be
    missing: the PDF's extra `REPORT` block is the cover masthead, and its
    whole body is the two decorative cover glyphs `"` and `!` that
    `docs/extraction-gpo.md` already records as PyMuPDF artifacts of this
    exact page. The cleanup is what changes, never the parser's patterns.
    """
    htm = rendition_text(HRPT105_HTM, rendition="htm", media_type="text/html")
    pdf = rendition_text(b"%PDF-1.4\nstub", rendition="pdf", extractor=FakeExtractor(HRPT105_PDF_PAGES))

    htm_blocks = parse_agency_blocks(htm.text)
    pdf_blocks = parse_agency_blocks(pdf.text)
    assert len(pdf_blocks) == 10
    assert len([b for b in pdf_blocks if b.pattern not in {"preamble", "full_report"}]) == 9
    assert len(htm_blocks) == 9
    assert len([b for b in htm_blocks if b.pattern not in {"preamble", "full_report"}]) == 8

    # The one divergent block, and why the htm side is the right one.
    only_pdf = [b for b in pdf_blocks if b.agency_key == "REPORT"]
    assert len(only_pdf) == 1
    assert only_pdf[0].body == '"\n!'
    assert not [b for b in htm_blocks if b.agency_key == "REPORT"]

    # Every other heading is present on both sides, modulo GPO's justified
    # double spaces, which the PDF branch collapses and the htm branch keeps
    # because that spacing is the table layout.
    def squeeze(blocks) -> set[str]:
        return {" ".join(b.agency.split()) for b in blocks if b.agency and b.agency_key != "REPORT"}

    assert squeeze(htm_blocks) == squeeze(pdf_blocks)


def test_the_pdf_branch_splits_words_the_htm_branch_keeps_whole() -> None:
    """Why PDF is last: a committee report is never gutter-numbered, so
    `normalize_gpo_pages` cannot rejoin its print wraps."""
    htm = rendition_text(HRPT105_HTM, rendition="htm", media_type="text/html")
    pdf = rendition_text(b"%PDF-1.4\nstub", rendition="pdf", extractor=FakeExtractor(HRPT105_PDF_PAGES))

    def wraps(text: str) -> int:
        return sum(
            1
            for line in text.split("\n")
            if line.endswith("-") and line[:-1].endswith(tuple("abcdefghijklmnopqrstuvwxyz"))
        )

    assert wraps(pdf.text) == 16
    assert wraps(htm.text) == 0
    # The whole words only one side has.
    assert "resolution" in htm.text and "designees" in htm.text
    assert "reso\nlution" not in htm.text
    assert "olution" in pdf.text.replace("resolution", "")


# ---------------------------------------------------------------------------
# Refusals, and the fetched-body adapter.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rendition", ["", "html", "jpeg", None, 7])
def test_an_unknown_rendition_is_refused_by_name(rendition: object) -> None:
    """Empty, unknown and non-string rendition names are all refused."""
    with pytest.raises(BodyTextError, match="rendition must be one of"):
        rendition_text(b"body", rendition=rendition)  # type: ignore[arg-type]


def test_a_media_type_that_disagrees_with_the_rendition_is_refused() -> None:
    """A media type outside the rendition's own is refused, while a charset parameter is not a disagreement."""
    with pytest.raises(BodyTextError, match="not one of text/html"):
        rendition_text(HRPT1_HTM, rendition="htm", media_type="application/pdf")
    # A charset parameter is not a disagreement.
    assert rendition_text(HRPT1_HTM, rendition="htm", media_type="text/html; charset=utf-8").text


def test_empty_bytes_are_refused_because_no_body_route_can_mean_empty() -> None:
    """Empty bytes are refused: no body route can mean empty."""
    with pytest.raises(BodyTextError, match="nonempty bytes"):
        rendition_text(b"", rendition="txt")


def test_undecodable_text_is_refused_rather_than_replaced() -> None:
    """Non-UTF-8 bytes are refused rather than replacement-decoded."""
    with pytest.raises(BodyTextError, match="must be UTF-8"):
        rendition_text(b"\xff\xfe not utf-8", rendition="txt")


class FakeBody:
    """The three facts `FetchedBody` names, as `GovInfoPackageBody` states them."""

    class Identity:
        media_type = "text/html"
        byte_size = len(HRPT1_HTM)

    class Capture:
        body = HRPT1_HTM

    format = "htm"
    body = Identity()
    body_capture = Capture()


def test_body_text_reads_the_rendition_off_the_fetched_body() -> None:
    """rendition_text reads rendition, media type and size off a fetched body and equals the explicit-argument call."""
    derived = body_text(FakeBody())
    assert derived.rendition == "htm"
    assert derived.media_type == "text/html"
    assert derived.byte_size == len(HRPT1_HTM)
    assert derived == rendition_text(HRPT1_HTM, rendition="htm", media_type="text/html")


def test_body_text_refuses_something_that_is_not_a_fetched_body() -> None:
    """An input that does not state its format is refused."""
    with pytest.raises(BodyTextError, match="must state format"):
        body_text(object())  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Live: the committee-report renditions GovInfo actually offers.
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_live_committee_report_offers_no_txt_rendition_and_its_htm_matches_the_fixture() -> None:
    """Bounded, keyed, one package. CRPT offers htm and pdf; `txt` is not on offer.

    This is the measurement behind the fixture that stands in for a committee
    report's "text rendition": there is no `text/{id}.txt` for CRPT at all, so
    the text-bearing rendition the sealed order reaches is `htm`.
    """
    from spicy_docs.sources.govinfo.body_acquisition import (
        GovInfoBodyAcquirer,
        GovInfoBodyBudget,
        GovInfoFormatNotOfferedError,
    )
    from spicy_docs.transport.credentials import read_api_key

    if not ENV_FILE.exists():
        pytest.skip(f"no credential file at {ENV_FILE}")
    budget = GovInfoBodyBudget(
        max_requests=6,
        max_body_bytes=1024 * 1024,
        max_metadata_bytes=4 * 1024 * 1024,
        timeout_seconds=60,
        min_request_interval_seconds=0.5,
    )
    with GovInfoBodyAcquirer(budget=budget, api_key=read_api_key(ENV_FILE, "API_GOV")) as client:
        with pytest.raises(GovInfoFormatNotOfferedError) as caught:
            client.acquire("CRPT-119hrpt105", prefer=("txt",))
        assert caught.value.offered_formats == ("htm", "pdf")

        result = client.acquire("CRPT-119hrpt105")

    assert result.format == "htm"
    assert result.body_capture.body == HRPT105_HTM
    derived = body_text(result)
    assert derived.rendition == "htm"
    assert derived.derivation == "markup-reader"
    assert derived == rendition_text(HRPT105_HTM, rendition="htm", media_type="text/html")


def test_xml_metadata_is_not_prose_and_inline_citations_stay_in_the_sentence():
    body = b"<bill><metadata><dublinCore><format>text/xml</format></dublinCore></metadata><text>Mr. Clyburn (for himself,<cosponsor> Ms. Adams</cosponsor>,) cites <external-xref>section 2</external-xref> and <quote>the <term>Act</term></quote>.</text></bill>"
    text = rendition_text(body, rendition="xml").text
    assert text == "Mr. Clyburn (for himself, Ms. Adams,) cites section 2 and the Act."


def test_non_pre_template_whitespace_and_adjacent_navigation_controls():
    body = b"<html>\n\n\t\t<nav><a>About</a><a>Chair</a><button>Go</button></nav>\n\t<p>The <b>Act</b>.</p></html>"
    assert rendition_text(body, rendition="htm").text == "About Chair Go\nThe Act."


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b'<p>anti<a href="/x">discrimination</a> law</p>', "antidiscrimination law"),
        (b"<p><a>inter</a><a>state</a> commerce.</p>", "interstate commerce."),
        (b"<div><a>inter</a><a>state</a></div>", "interstate"),
        (b"<p><a>Act</a>, <em>section</em> <a>2</a>.</p>", "Act, section 2."),
        (
            b"<p>anti<span><a>discrimination</a></span>; <b>inter</b><i>state</i>.</p>",
            "antidiscrimination; interstate.",
        ),
        (b"<p><a>First</a> <a>Second</a></p>", "First Second"),
        (b"<nav><a><span>About</span></a><a>Chair</a></nav>", "About Chair"),
        (b"<div><button>Go</button><button>Back</button></div>", "Go Back"),
        (b"<p>Use <button>Go</button>, then continue.</p>", "Use Go, then continue."),
    ],
)
def test_anchor_markup_does_not_invent_prose_word_boundaries(body, expected):
    assert rendition_text(body, rendition="htm").text == expected
