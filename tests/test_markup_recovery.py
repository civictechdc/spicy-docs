"""Explicit candidate policies preserve text, source evidence and ordinary refusals."""

from hashlib import sha256
from pathlib import Path

import pytest

from spicy_docs.extraction.body_text import rendition_text
from spicy_docs.reading.markup import MarkupReadError, read_html_events, read_xml_events
from spicy_docs.reading.markup_recovery import recover_html_encoding_candidate, recover_xml_literal_candidate
from spicy_docs.reading.xml_recovery import recover_xml_candidate


def test_explicit_utf8_recovers_a_false_legacy_declaration_with_exact_evidence():
    body = '<meta charset="windows-1252"><p>Façade “easements” cost $2.</p>'.encode()
    result = recover_html_encoding_candidate(body, source_encoding="utf-8")
    assert result.status == "candidate"
    assert result.source_sha256 == sha256(body).hexdigest()
    assert result.candidate_body == '<meta charset="utf-8"><p>Façade “easements” cost $2.</p>'.encode()
    assert result.source_encoding == "utf-8"
    assert result.changes[0].original == body[:29]
    assert result.changes[0].byte_start == 0 and result.changes[0].byte_end == 29
    assert rendition_text(result.candidate_body, rendition="htm").text == 'Façade "easements" cost $2.'
    assert result.qualification == "not_qualified_for_selection"
    assert result.byte_positions_address == "candidate"


def test_selected_legacy_encoding_transcodes_whole_body_and_preserves_preformatted_text():
    body = b'<meta charset="iso-8859-1">\n<p>\x93QI\x94</p><meta http-equiv="Content-Type" content="text/html; charset=windows-1252"><pre>A  B\nC</pre>'
    result = recover_html_encoding_candidate(body, source_encoding="windows-1252")
    assert result.status == "candidate" and len(result.changes) == 2
    assert (
        result.candidate_body == '<meta charset="utf-8">\n<p>“QI”</p><meta charset="utf-8"><pre>A  B\nC</pre>'.encode()
    )
    assert '"QI"' in rendition_text(result.candidate_body, rendition="htm").text
    assert b"<pre>A  B\nC</pre>" in result.candidate_body
    for change in result.changes:
        assert body[change.byte_start : change.byte_end] == change.original
    with pytest.raises(MarkupReadError):
        read_html_events(body)  # The ordinary UTF-8 policy is unchanged.


def test_encoding_tag_detection_ignores_comments_and_scripts_and_tracks_nonascii_offsets():
    prefix = '<p>é</p>\n<!-- <meta charset="bad"> --><script>"<meta charset=bad>"</script>\n'.encode()
    body = prefix + b'<meta charset="windows-1252"/><p>retained</p>'
    result = recover_html_encoding_candidate(body, source_encoding="utf-8")
    assert result.status == "candidate" and len(result.changes) == 1
    assert result.changes[0].byte_start == len(prefix)
    assert result.candidate_body.startswith(prefix)


@pytest.mark.parametrize(
    ("body", "encoding"),
    [
        (b"<p>bad\x9d</p>", "windows-1252"),
        (b"<p>bad\xcb</p>", "utf-8"),
        (b"\xef\xbb\xbf<p>x</p>", "windows-1252"),
        (b"\xff\xfe<\x00p\x00>", "utf-8"),
    ],
)
def test_encoding_repair_never_uses_replacement_decode_or_ignores_a_bom(body, encoding):
    result = recover_html_encoding_candidate(body, source_encoding=encoding)
    assert result.status == "refused" and result.candidate_body is None


def test_html_candidate_bounds_apply_to_unchanged_bytes_growth_and_declarations():
    body = b"<p>plain</p>"
    assert (
        recover_html_encoding_candidate(body, source_encoding="utf-8", max_candidate_bytes=len(body) - 1).status
        == "refused"
    )
    assert (
        recover_html_encoding_candidate(body, source_encoding="utf-8", max_candidate_bytes=len(body)).candidate_body
        == body
    )
    legacy = b"<p>\x93\x94</p>"
    assert (
        recover_html_encoding_candidate(legacy, source_encoding="windows-1252", max_candidate_bytes=len(legacy)).status
        == "refused"
    )
    assert (
        recover_html_encoding_candidate(
            b'<meta charset="utf-8">' * 2, source_encoding="utf-8", max_declarations=1
        ).status
        == "refused"
    )
    assert recover_html_encoding_candidate(body, source_encoding="utf-8", max_events=1).status == "refused"
    assert recover_html_encoding_candidate(b"<a><b>x</b></a>", source_encoding="utf-8", max_depth=1).status == "refused"
    with pytest.raises(ValueError, match="source_encoding"):
        recover_html_encoding_candidate(body, source_encoding="guess")


def xml_body(subset=b'<!ENTITY title "Plain title">', content=b"&title;"):
    return b'<!DOCTYPE r SYSTEM "never-fetch.dtd" [' + subset + b"]><r>" + content + b"</r>"


def test_literal_candidate_preserves_source_and_replays_exact_byte_edits():
    body = b"<!-- <!DOCTYPE fake []> -->" + xml_body(content=b"Before &title; after.")
    result = recover_xml_literal_candidate(body)
    assert result.status == "candidate"
    assert result.candidate_body == b"<!-- <!DOCTYPE fake []> --><r>Before Plain title after.</r>"
    parts, cursor = [], 0
    for change in result.changes:
        assert body[change.byte_start : change.byte_end] == change.original
        parts.extend((body[cursor : change.byte_start], change.replacement))
        cursor = change.byte_end
    assert b"".join((*parts, body[cursor:])) == result.candidate_body
    assert result.source_sha256 == sha256(body).hexdigest()
    assert result.candidate_sha256 == sha256(result.candidate_body).hexdigest()
    assert result.policy == "bounded-literal-xml-candidate-v1"
    assert result.qualification == "not_qualified_for_selection"
    assert rendition_text(result.candidate_body, rendition="xml").text == "Before Plain title after."
    with pytest.raises(MarkupReadError):
        read_xml_events(body, allow_external_doctype=True, allow_empty_internal_subset=True)
    assert recover_xml_candidate(body).status == "refused"


def test_complete_retained_bill_keeps_its_title_boundary_facts_and_ordinary_refusal():
    body = (Path(__file__).parent / "fixtures/markup_compatibility/663a929f5a51.raw").read_bytes()
    assert sha256(body).hexdigest() == "663a929f5a512742ca2f12b28c283a42ba694fd90f8ffd21ec1fd8450859f747"
    result = recover_xml_literal_candidate(body)
    assert result.status == "candidate"
    text = rendition_text(result.candidate_body, rendition="xml").text
    assert "John Muir National Historic Site Boundary Adjustment Act" in text
    assert "H. R. 3706" in text and "January 20, 2004" in text
    assert "PWR–OL 426–80,044a" in text and "August 2001" in text
    assert "donation, purchase with donated or appropriated funds, exchange, or otherwise" in text
    assert "August 31, 1964" in text and "16 U.S.C. 461" in text


@pytest.mark.parametrize(
    "subset",
    [
        b'<!ENTITY title SYSTEM "file:///never-read">',
        b'<!ENTITY % title "bad">%title;',
        b'<!ENTITY inner "nested"><!ENTITY title "&inner;">',
        b'<!ENTITY title "<b>markup</b>">',
        b'<!ENTITY title "&#65;">',
        b'<!ENTITY title "first"><!ENTITY title "second">',
        b'<!ENTITY amp "changed">',
        b'<!ENTITY title "plain"><!ATTLIST r injected CDATA "not source">',
        b'<!ENTITY title "control\x01">',
    ],
)
def test_entity_policy_refuses_unsafe_or_unsupported_definitions(subset):
    result = recover_xml_literal_candidate(xml_body(subset))
    assert result.status == "refused" and result.candidate_body is None


@pytest.mark.parametrize(
    "content", [b"<!--&title;-->", b"<![CDATA[&title;]]>", b'<x attr="&title;"/>', b"&unknown;", b"<cut"]
)
def test_nontext_references_and_malformed_sources_never_become_partial_success(content):
    result = recover_xml_literal_candidate(xml_body(content=content))
    assert result.status == "refused" and result.candidate_body is None


def test_external_dtd_is_never_loaded_for_defaults_or_missing_entities(tmp_path):
    external = tmp_path / "must-not-load.dtd"
    external.write_text('<!ENTITY remote "MUST NOT APPEAR"><!ATTLIST r injected CDATA "MUST NOT APPEAR">')
    body = xml_body().replace(b"never-fetch.dtd", external.as_uri().encode())
    result = recover_xml_literal_candidate(body)
    assert result.status == "candidate" and b"MUST NOT APPEAR" not in result.candidate_body
    assert b"injected" not in result.candidate_body
    assert recover_xml_literal_candidate(body.replace(b"<r>&title;", b"<r>&remote;")).status == "refused"


def test_xml_candidate_refuses_before_exceeding_definition_reference_or_output_bounds():
    assert recover_xml_literal_candidate(xml_body(), max_literal_bytes=2).status == "refused"
    assert (
        recover_xml_literal_candidate(xml_body(b'<!ENTITY a "a"><!ENTITY title "b">'), max_definitions=1).status
        == "refused"
    )
    assert recover_xml_literal_candidate(xml_body(content=b"&title;" * 3), max_references=2).status == "refused"
    assert recover_xml_literal_candidate(xml_body(), max_declaration_bytes=10).status == "refused"
    expected = b"<r>Plain title</r>"
    assert recover_xml_literal_candidate(xml_body(), max_candidate_bytes=len(expected) - 1).status == "refused"
    assert recover_xml_literal_candidate(xml_body(), max_candidate_bytes=len(expected)).candidate_body == expected
    assert recover_xml_literal_candidate(xml_body(content=b"<x>&title;</x>"), max_depth=1).status == "refused"
    assert recover_xml_literal_candidate(xml_body(), max_events=1).status == "refused"


@pytest.mark.parametrize("value", [False, 0, -1, 1.5])
def test_invalid_bounds_are_configuration_errors(value):
    with pytest.raises(ValueError):
        recover_xml_literal_candidate(xml_body(), max_references=value)
    with pytest.raises(ValueError):
        recover_html_encoding_candidate(b"<p>x</p>", source_encoding="utf-8", max_declarations=value)
