"""Readable XML text renditions and exact code-point character-offset maps."""

from __future__ import annotations

import hashlib
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from spicy_docs.reading.xml_text import (
    BILL_DTD_RENDITION,
    ECFR_RENDITION,
    MAX_XML_BYTES,
    MAX_XML_DEPTH,
    TEXT_OFFSET_UNIT,
    USLM_RENDITION,
    map_source_span,
    read_text,
    read_xml_text_index,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _resolve_xpath(root: ET.Element, xpath: str) -> ET.Element:
    steps = [int(step.strip("[]")) for step in xpath.split("/*")[1:]]
    assert steps[0] == 1
    node = root
    for index in steps[1:]:
        node = list(node)[index - 1]
    return node


def _reconstruct_from_source_map(rendered: dict) -> str:
    source = rendered["source_text"]
    return "".join(
        source[part["source_start"] : part["source_end"]] if part["kind"] == "source" else part["text"]
        for part in rendered["source_map"]
    )


@pytest.mark.parametrize(
    ("profile", "fixture", "expected_method"),
    [
        ("uslm", "uscode/title-05-s423.xml", USLM_RENDITION),
        ("uslm", "uslm/plaw-119publ1.xml", USLM_RENDITION),
        ("uslm", "uslm/statute-65-excerpt.xml", USLM_RENDITION),
        ("uslm", "uslm/statute-137-excerpt.xml", USLM_RENDITION),
        ("ecfr", "cfr/ecfr-authority-title1-part18.xml", ECFR_RENDITION),
    ],
)
def test_retained_sources_preserve_source_map_and_xpath_spans(profile: str, fixture: str, expected_method: str) -> None:
    xml = (FIXTURES / fixture).read_bytes()
    rendered = read_text(xml, profile=profile)
    assert rendered["method"] == expected_method
    assert rendered["offset_unit"] == TEXT_OFFSET_UNIT == "unicode_code_points"
    assert rendered["text_sha256"] == "sha256:" + hashlib.sha256(rendered["text"].encode("utf-8")).hexdigest()
    assert _reconstruct_from_source_map(rendered) == rendered["text"]

    root = ET.fromstring(xml)
    assert rendered["source_text"] == "".join(root.itertext())
    index = read_xml_text_index(xml, profile=profile)
    for xpath, info in rendered["nodes"].items():
        elem = _resolve_xpath(root, xpath)
        assert elem.tag.rsplit("}", 1)[-1] == info["tag"]
        raw = "".join(elem.itertext())
        assert rendered["source_text"][info["source_start"] : info["source_end"]] == raw
        span = index.span_for_xpath(xpath)
        if raw:
            assert span.start == info["start"] and span.end == info["end"]
            assert span.text == rendered["text"][span.start : span.end]
            assert map_source_span(rendered["source_map"], info["source_start"], info["source_end"]) == (
                span.start,
                span.end,
            )
        else:
            assert "start" not in info and "end" not in info
            assert span.start is None and span.end is None and span.text is None


def test_nested_entities_unicode_and_repeated_identical_citations_keep_exact_code_point_spans() -> None:
    xml = (
        '<statutesAtLarge xmlns="http://schemas.gpo.gov/xml/uslm">'
        "<meta><volume>137</volume></meta><main><section><content>"
        "Prefix caf&#233; &amp; \U0001f989 \u2003 "
        '<ref href="/us/usc/t15/s18a">15 U.S.C. 18a</ref>, '
        '<ref href="/us/usc/t46/s1245/1111">46 U.S.C. &#167; 1245 &amp; <i>et seq</i></ref>, and again '
        '<ref href="/us/usc/t15/s18a">15 U.S.C. 18a</ref> plus empty <ref href="/us/usc/t1/s1"/>.'
        "</content></section></main></statutesAtLarge>"
    ).encode("utf-8")
    index = read_xml_text_index(xml, source_family="statute")
    assert index.rendition == USLM_RENDITION
    assert index.offset_unit == "unicode_code_points"

    first = index.span_for_xpath("/*[1]/*[2]/*[1]/*[1]/*[1]")
    nested = index.span_for_xpath("/*[1]/*[2]/*[1]/*[1]/*[2]")
    second = index.span_for_xpath("/*[1]/*[2]/*[1]/*[1]/*[3]")
    empty = index.span_for_xpath("/*[1]/*[2]/*[1]/*[1]/*[4]")

    assert first.text == "15 U.S.C. 18a"
    assert second.text == "15 U.S.C. 18a"
    assert first.start is not None and first.end is not None
    assert second.start is not None and second.end is not None
    assert first.end < second.start
    assert index.text[first.start : first.end] == "15 U.S.C. 18a"
    assert index.text[second.start : second.end] == "15 U.S.C. 18a"
    # Non-BMP emoji (🦉) and multi-byte UTF-8 (§, é, em-space) count as 1 code point each, never UTF-8 bytes.
    expected_prefix = "137\n\nPrefix café & 🦉 \u2003 "
    assert index.text[: first.start] == expected_prefix
    assert first.start == len(expected_prefix)
    assert nested.start is not None and nested.end is not None
    assert nested.text == "46 U.S.C. § 1245 & et seq"
    assert index.text[nested.start : nested.end] == "46 U.S.C. § 1245 & et seq"
    assert empty.start is None and empty.end is None and empty.text is None


def test_ecfr_subspan_projection_crosses_inserted_block_boundary_accurately() -> None:
    xml = (FIXTURES / "cfr/ecfr-authority-title1-part18.xml").read_bytes()
    index = read_xml_text_index(xml, source_family="ecfr")
    auth = index.nodes["/*[1]/*[2]"]
    raw_auth = index.source_text[auth["source_start"] : auth["source_end"]]
    assert "Authority:44 U.S.C. 1506" in raw_auth
    # Rendered text inserts \n\n between <HED>Authority:</HED> and <PSPACE>44 U.S.C. 1506...</PSPACE>.
    assert "Authority:\n\n44 U.S.C. 1506" in index.text
    local_start = raw_auth.index("44 U.S.C. 1506")
    local_end = local_start + len("44 U.S.C. 1506")
    projected = index.map_element_subspan("/*[1]/*[2]", local_start, local_end)
    assert projected is not None
    assert index.text[projected[0] : projected[1]] == "44 U.S.C. 1506"

    # A subspan that starts in <HED> and ends in <PSPACE> spans the inserted \n\n boundary.
    cross_start = raw_auth.index("Authority:")
    cross = index.map_element_subspan("/*[1]/*[2]", cross_start, local_end)
    assert cross is not None
    assert index.text[cross[0] : cross[1]] == "Authority:\n\n44 U.S.C. 1506"


def test_bill_dtd_and_uslm_bill_profiles_select_exact_renditions() -> None:
    dtd = (
        b'<!DOCTYPE bill SYSTEM "https://example.invalid/bill.dtd">'
        b"<bill><legis-body><section><enum>1.</enum><header>Short title</header>"
        b'<text>See <external-xref legal-doc="usc" parsable-cite="usc/10/2802">10 U.S.C. 2802</external-xref> '
        b'and <external-xref legal-doc="usc" parsable-cite="usc/10/2802">10 U.S.C. 2802</external-xref>.</text>'
        b"</section></legis-body></bill>"
    )
    index = read_xml_text_index(dtd, source_family="bill")
    assert index.rendition == BILL_DTD_RENDITION
    first = index.span_for_xpath("/*[1]/*[1]/*[1]/*[3]/*[1]")
    second = index.span_for_xpath("/*[1]/*[1]/*[1]/*[3]/*[2]")
    assert first.text == second.text == "10 U.S.C. 2802"
    assert first.start is not None and second.start is not None and first.end is not None
    assert first.end < second.start
    assert index.text[first.start : first.end] == "10 U.S.C. 2802"
    assert index.text[second.start : second.end] == "10 U.S.C. 2802"

    uslm_bill = (
        b'<bill xmlns="http://schemas.gpo.gov/xml/uslm"><main><section>'
        b'<content><ref href="/us/usc/t5/s1">5 U.S.C. 1</ref></content></section></main></bill>'
    )
    uslm_index = read_xml_text_index(uslm_bill, source_family="bill")
    assert uslm_index.rendition == USLM_RENDITION
    ref = uslm_index.span_for_xpath("/*[1]/*[1]/*[1]/*[1]/*[1]")
    assert ref.text == "5 U.S.C. 1"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le", "utf-16-be", "iso-8859-1"])
def test_declared_encodings_preserve_decoded_codepoint_offsets(encoding: str) -> None:
    decl = "UTF-16" if encoding.startswith("utf-16") else encoding
    xml = f'<?xml version="1.0" encoding="{decl}"?><ECFR><P>café § 1</P></ECFR>'.encode(encoding)
    rendered = read_text(xml)
    assert rendered["source_text"] == "café § 1"
    assert rendered["nodes"]["/*[1]/*[1]"]["start"] == 0
    assert rendered["nodes"]["/*[1]/*[1]"]["end"] == 8


def test_fragment_mode_and_refusals() -> None:
    fragment = b'<section><ref href="/us/usc/t5/s401">section 401</ref></section>'
    with pytest.raises(ValueError, match="Expected a captured USLM document"):
        read_text(fragment, profile="uslm")
    index = read_xml_text_index(fragment, source_family="uscode", allow_fragments=True)
    span = index.span_for_xpath("/*[1]/*[1]")
    assert span.text == "section 401" and span.start == 0 and span.end == 11

    with pytest.raises(ValueError, match="Unknown publisher XML text profile"):
        read_text(b"<ECFR><P>A</P></ECFR>", profile="unknown")
    with pytest.raises(ValueError, match="Expected a captured USLM document"):
        read_text(b"<ECFR><P>A</P></ECFR>", profile="uslm")
    with pytest.raises(ValueError, match="inert external DOCTYPE"):
        read_text(b'<!DOCTYPE ECFR [<!ENTITY x "y">]><ECFR><P>&x;</P></ECFR>')
    with pytest.raises(ValueError, match="within max_bytes"):
        read_text(b"<ECFR><P>A</P></ECFR>", max_bytes=5)
    assert MAX_XML_BYTES == 256 * 1024 * 1024 and MAX_XML_DEPTH == 256
    with pytest.raises(ValueError, match="nesting depth"):
        read_text(b"<ECFR><P><P>x</P></P></ECFR>", max_depth=2)
    with pytest.raises(ValueError, match="local span exceeds"):
        index.map_element_subspan("/*[1]/*[1]", 0, 999)


def test_map_source_span_and_subspan_edge_bounds() -> None:
    xml = b"<ECFR><P>abc</P></ECFR>"
    rendered = read_text(xml)
    index = read_xml_text_index(xml)
    length = len(rendered["source_text"])
    assert length == 3

    assert map_source_span(rendered["source_map"], 0, 0) is None
    assert map_source_span(rendered["source_map"], length, length) is None
    assert index.map_source_span(0, 0) is None
    assert index.map_source_span(length, length) is None
    assert index.map_element_subspan("/*[1]/*[1]", 0, 0) is None
    assert index.map_element_subspan("/*[1]/*[1]", length, length) is None

    for bad_start, bad_end in (
        (length + 1, length + 1),
        (0, length + 1),
        (-1, 0),
        (2, 1),
        (True, True),
        (False, 1),
        (0, True),
    ):
        with pytest.raises(ValueError):
            map_source_span(rendered["source_map"], bad_start, bad_end)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            index.map_source_span(bad_start, bad_end)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            index.map_element_subspan("/*[1]/*[1]", bad_start, bad_end)  # type: ignore[arg-type]

    empty_xml = b"<ECFR><P/></ECFR>"
    empty_rendered = read_text(empty_xml)
    empty_index = read_xml_text_index(empty_xml)
    assert map_source_span(empty_rendered["source_map"], 0, 0) is None
    assert empty_index.map_source_span(0, 0) is None
    for bad in ((0, 1), (1, 1)):
        with pytest.raises(ValueError, match="exceeds mapped source_text length"):
            map_source_span(empty_rendered["source_map"], *bad)
        with pytest.raises(ValueError, match="exceeds mapped source_text length"):
            empty_index.map_source_span(*bad)


def test_utf8_bom_and_crlf_preserve_source_text_and_span_parity() -> None:
    xml = (
        b"\xef\xbb\xbf"
        b'<statutesAtLarge xmlns="http://schemas.gpo.gov/xml/uslm">\r\n'
        b"<meta><volume>65</volume></meta>\r\n"
        b'<main><section><content>See <ref href="/us/stat/63/612">63 Stat. 612</ref>.\r\n'
        b"Line two.</content></section></main>\r\n"
        b"</statutesAtLarge>\r\n"
    )
    rendered = read_text(xml, profile="uslm")
    root = ET.fromstring(xml)
    assert rendered["source_text"] == "".join(root.itertext())
    assert "\r" not in rendered["source_text"] and "\ufeff" not in rendered["source_text"]
    assert "\r" not in rendered["text"] and "\ufeff" not in rendered["text"]
    index = read_xml_text_index(xml, source_family="statute")
    span = index.span_for_xpath("/*[1]/*[2]/*[1]/*[1]/*[1]")
    assert span.start is not None and span.end is not None
    assert span.text == "63 Stat. 612"
    assert index.text[span.start : span.end] == "63 Stat. 612"
