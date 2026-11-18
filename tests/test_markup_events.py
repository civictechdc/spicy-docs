"""Markup reading: source text, byte spans, callback independence and refusal bounds.

Pins that XML and HTML events keep original byte coordinates through entities,
encodings, comments, CDATA and arbitrary feed chunking, that text and element
counts match independent parsers, and which malformed, namespace-invalid or
unsafe documents (external DOCTYPEs included) are refused.
"""

from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import pytest

from spicy_docs.reading.markup import MarkupRead, MarkupReadError, read_html_events, read_xml_events
from spicy_docs.reading.xml import scan_xml

FIXTURES = Path(__file__).parent / "fixtures"

COMPATIBLE_HTML = {"encoding_policy": "declared-or-windows-1252"}


def text_events(result):
    return [event for event in result.events if event.kind == "text"]


def check_spans(body, result):
    for event in text_events(result):
        assert 0 <= event.byte_start < event.byte_end <= len(body)
        assert event.is_literal is (body[event.byte_start : event.byte_end] == event.text.encode("utf-8"))
    return "".join(event.text for event in text_events(result))


def test_retained_undeclared_windows1252_preserves_text_and_original_spans():
    body = (FIXTURES / "markup_compatibility/a8b5d817aa43.raw").read_bytes()
    with pytest.raises(MarkupReadError, match="UTF-8"):
        read_html_events(body)
    result = read_html_events(body, **COMPATIBLE_HTML)
    reference = _HtmlReference()
    reference.feed(body.decode("windows-1252"))
    reference.close()
    assert check_spans(body, result) == "".join(reference.text)
    assert "“Water Quality Financing Act of 2002,”" in check_spans(body, result)
    assert (result.source_encoding, result.encoding_basis) == ("windows-1252", "windows-1252-fallback")
    changed = [event for event in text_events(result) if "“" in event.text]
    assert changed and all(b"\x93" in body[event.byte_start : event.byte_end] for event in changed)


@pytest.mark.parametrize(
    "declaration",
    [
        b'<meta charset="windows-1252">',
        b'<meta http-equiv="Content-Type" content="text/html; charset=cp1252">',
        b"<META CHARSET=windows-1252/>",
    ],
)
def test_html_declared_encoding_keeps_preformatted_text_entities_and_byte_spans(declaration):
    body = declaration + b"<pre>  \x93caf\xe9\x94\r\n    &amp; &#8364;</pre><p>end</p>"
    result = read_html_events(body, **COMPATIBLE_HTML)
    assert check_spans(body, result) == "  “café”\r\n    & €end"
    assert (result.source_encoding, result.encoding_basis) == ("windows-1252", "declared")
    assert result.events[-1].byte_start == body.index(b"</p>")


@pytest.mark.parametrize(
    "body,expected,basis",
    [
        ("<p>café — 日本語</p>".encode(), "café — 日本語", "utf-8"),
        (b'\xef\xbb\xbf<meta charset="utf-8"><p>caf\xc3\xa9</p>', "café", "utf-8-bom"),
        (b'<!--<meta charset="windows-1252">--><p>caf\xc3\xa9</p>', "café", "utf-8"),
    ],
)
def test_html_utf8_wins_without_a_conflicting_declaration(body, expected, basis):
    result = read_html_events(body, **COMPATIBLE_HTML)
    assert check_spans(body, result) == expected
    assert (result.source_encoding, result.encoding_basis) == ("utf-8", basis)


@pytest.mark.parametrize(
    "body",
    [
        b'<meta charset="utf-8"><p>\x93wrong\x94</p>',
        b'<meta charset="windows-1252"><meta charset="utf-8"><p>text</p>',
        b'<meta charset="windows-1252" charset="utf-8"><p>text</p>',
        b'\xef\xbb\xbf<meta charset="windows-1252"><p>text</p>',
        b'<meta charset="not-an-encoding"><p>text</p>',
        b'<meta charset="utf-16"><p>text</p>',
        b'<meta charset=""><p>text</p>',
        b"<p>\x81undefined</p>",
        "<p>not a supported HTML encoding</p>".encode("utf-16"),
        b" " * 1024 + b'<meta charset="windows-1252"><p>caf\xc3\xa9</p>',
    ],
)
def test_html_conflicts_unsupported_encodings_and_undecodable_bytes_refuse(body):
    with pytest.raises(MarkupReadError):
        read_html_events(body, **COMPATIBLE_HTML)


def test_transport_and_meta_charsets_must_agree():
    body = b'<meta charset="utf-8"><p>source</p>'
    with pytest.raises(MarkupReadError, match="conflicting"):
        read_html_events(body, declared_charsets=("windows-1252",), **COMPATIBLE_HTML)
    result = read_html_events(b"<p>\x93source\x94</p>", declared_charsets=("cp1252",), **COMPATIBLE_HTML)
    assert check_spans(b"<p>\x93source\x94</p>", result) == "“source”"
    assert result.encoding_basis == "declared"


@pytest.mark.parametrize("chunk", [1, 7, 65536])
def test_html_windows1252_positions_survive_chunk_boundaries(monkeypatch, chunk):
    body = b"<p>" + b"x" * 65530 + b"\x93caf\xe9\x94\n&amp;</p>"
    expected = read_html_events(body, **COMPATIBLE_HTML)
    monkeypatch.setattr("spicy_docs.reading.markup._HTML_FEED_CHARACTERS", chunk)
    assert read_html_events(body, **COMPATIBLE_HTML) == expected


@pytest.mark.parametrize("filename", ["cfr/annual-title1-vol1.xml", "uscode/title-05-s423.xml"])
def test_retained_xml_matches_independent_tree_text_counts_and_root(filename):
    """Retained XML matches ElementTree's root, element count and concatenated text."""
    body = (FIXTURES / filename).read_bytes()
    expected = ElementTree.fromstring(body)
    actual = read_xml_events(body)
    assert actual.root_expanded_name == expected.tag
    assert actual.element_count == sum(1 for _ in expected.iter())
    assert check_spans(body, actual) == "".join(expected.itertext())


def test_xml_literal_qnames_namespace_declarations_and_unknown_attributes_survive():
    """Literal qnames, namespace declarations and unknown attributes survive on start events."""
    body = b'<x:r xmlns:x="urn:outer" SOURCE="HED" x:extra="A &amp; B"><x:unknown xmlns:x="urn:inner" z=""/></x:r>'
    result = read_xml_events(body)
    assert result.root_name == "x:r"
    assert result.root_expanded_name == "{urn:outer}r"
    starts = [event for event in result.events if event.kind == "start"]
    assert starts[0].attributes == (("SOURCE", "HED"), ("x:extra", "A & B"))
    assert starts[0].namespace_declarations == (("x", "urn:outer"),)
    assert starts[1].name == "x:unknown"
    assert starts[1].attributes == (("z", ""),)
    assert starts[1].namespace_declarations == (("x", "urn:inner"),)
    assert [event.kind for event in result.events] == ["start", "start", "end", "end"]


@pytest.mark.parametrize("reader", [read_xml_events, read_html_events])
def test_comments_and_processing_instructions_do_not_extend_preceding_text_spans(reader):
    """Comments and processing instructions split text runs without extending their byte spans."""
    body = b"<p>A<!--x-->B<?q z?>C</p>"
    result = reader(body)
    assert check_spans(body, result) == "ABC"
    assert [body[event.byte_start : event.byte_end] for event in text_events(result)] == [b"A", b"B", b"C"]
    assert [event.kind for event in result.events] == ["start", "text", "comment", "text", "pi", "text", "end"]


def test_cdata_delimiters_are_not_claimed_by_text_runs():
    """CDATA delimiters are not claimed by the text runs they wrap."""
    body = b"<p>A<![CDATA[B]]>C</p>"
    result = read_xml_events(body)
    assert check_spans(body, result) == "ABC"
    assert [(event.byte_start, event.byte_end) for event in text_events(result)] == [(3, 4), (13, 14), (17, 18)]


def test_xml_entities_and_line_endings_keep_their_complete_source_spelling():
    """Entity and line-ending text keeps its complete source spelling at its original span."""
    body = b"<p>A\r\nB &amp; caf&#233;.</p>"
    result = read_xml_events(body)
    assert check_spans(body, result) == "A\nB & café."
    changed = [event for event in text_events(result) if not event.is_literal]
    assert [(event.text, body[event.byte_start : event.byte_end]) for event in changed] == [
        ("\n", b"\r\n"),
        ("&", b"&amp;"),
        ("é", b"&#233;"),
    ]


@pytest.mark.parametrize(
    "encoding,declared", [("utf-16", "UTF-16"), ("utf-16-be", "UTF-16"), ("iso-8859-1", "ISO-8859-1")]
)
def test_xml_declared_encoding_preserves_original_byte_coordinates(encoding, declared):
    """Declared UTF-16 and ISO-8859-1 documents keep original byte coordinates and expose declaration attributes."""
    body = f'<?xml version="1.0" encoding="{declared}"?><r>café &#8364;.</r>'.encode(encoding)
    result = read_xml_events(body)
    assert check_spans(body, result) == "café €."
    assert result.events[0].attributes == (("version", "1.0"), ("encoding", declared))
    assert any(not event.is_literal for event in text_events(result))


@pytest.mark.parametrize("chunk", [1, 7, 65536])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "iso-8859-1"])
def test_xml_events_are_independent_of_feed_and_character_callback_boundaries(monkeypatch, chunk, encoding):
    """XML events are identical across 1-, 7- and 65536-byte feed chunks and all three encodings."""
    body = (
        f'<?xml version="1.0" encoding="{encoding}"?><r>' + "a" * 65530 + "é\nplain &amp; \r\n<![CDATA[café]]>end</r>"
    ).encode(encoding)
    expected = read_xml_events(body)

    def feed(body, parser, **kwargs):
        for start in range(0, len(body), chunk):
            parser.Parse(body[start : start + chunk], False)
        parser.Parse(b"", True)

    monkeypatch.setattr("spicy_docs.reading.markup._feed_xml", feed)
    assert read_xml_events(body) == expected


@pytest.mark.parametrize("chunk", [1, 7, 65536])
@pytest.mark.parametrize("ending", ["tail</p>", "&notit &amp"])
def test_html_events_are_independent_of_feed_boundaries(monkeypatch, chunk, ending):
    """HTML events are identical across feed chunk sizes, including an incomplete tail entity."""
    body = ("<p>" + "a" * 65530 + "é\n&amp; &#233;<!--comment-->" + ending).encode()
    expected = read_html_events(body)
    monkeypatch.setattr("spicy_docs.reading.markup._HTML_FEED_CHARACTERS", chunk)
    assert read_html_events(body) == expected


class _HtmlReference(HTMLParser):
    """Independent standard-library text/count behavior used by the prior receivers."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text = []
        self.count = 0

    def handle_data(self, data):
        self.text.append(data)

    def handle_starttag(self, tag, attrs):
        self.count += 1

    def handle_startendtag(self, tag, attrs):
        self.count += 1


@pytest.mark.parametrize(
    "body",
    [
        b"<head><title>A &amp; B</title></head><p>Text</p><script>x=&copy;</script>",
        b'<p>A<br>B</p><custom data-x="one" data-x="two" disabled/>',
        b"<p>&notit; &not; &notit &copy= &copy &bad; &amp &amp; &#65 &#65; &#x41; &#0; &#x1;</p>",
        b"<p>incomplete &foo &amp",
        b"plain & trailing",
        b"<p><!-- unclosed",
        b"<!DOCTYPE html><P>A</unexpected>B<?pi data?><p>C",
        "<p>café\fnext\u2028same line\nsecond — dash</p>".encode(),
    ],
)
def test_html_text_and_counts_match_the_existing_parser_without_policy(body):
    """HTML text and element counts match the standard-library parser on malformed and edge-case bodies."""
    reference = _HtmlReference()
    reference.feed(body.decode())
    reference.close()
    result = read_html_events(body)
    assert check_spans(body, result) == "".join(reference.text)
    assert result.element_count == reference.count


def test_retained_html_excerpt_matches_independent_text_and_counts():
    """A retained HTML excerpt matches the standard-library parser's text and element counts."""
    body = (FIXTURES / "cfr_metadata/subject-index-45.html").read_bytes()
    reference = _HtmlReference()
    reference.feed(body.decode())
    reference.close()
    result = read_html_events(body)
    assert check_spans(body, result) == "".join(reference.text)
    assert result.element_count == reference.count


def test_duplicate_html_attributes_null_values_and_empty_decoded_entities_survive():
    """Duplicate attributes, valueless attributes and decoded-empty entities survive with their source spans."""
    body = b'<custom a="one" a="two" disabled>&#x1;</custom>'
    result = read_html_events(body)
    assert result.events[0].attributes == (("a", "one"), ("a", "two"), ("disabled", None))
    event = text_events(result)[0]
    assert event.text == ""
    assert body[event.byte_start : event.byte_end] == b"&#x1;"


@pytest.mark.parametrize(
    "body",
    [
        b"<r><x></r>",
        b"<x:r/>",
        b'<r a="1" a="2"/>',
        b"<r>&unknown;</r>",
        b'<!DOCTYPE r SYSTEM "file:///never-read"><r/>',
        b'<!DOCTYPE r [<!ENTITY x "substitute">]><r>&x;</r>',
        b'<?xml version="1.0" encoding="unknown"?><r/>',
    ],
)
def test_namespace_invalid_malformed_and_unsafe_xml_refuses(body):
    """Namespace-invalid, malformed, entity-bearing and unknown-encoding XML raises ``MarkupReadError``."""
    with pytest.raises(MarkupReadError):
        read_xml_events(body)


def test_real_bill_external_doctype_requires_explicit_inert_permission():
    """A real bill's external DOCTYPE needs ``allow_external_doctype=True``; it is then recorded, not loaded."""
    body = (FIXTURES / "govinfo_bills/text-119hr6028ih.xml").read_bytes()
    with pytest.raises(MarkupReadError, match="DOCTYPE"):
        read_xml_events(body)
    result = read_xml_events(body, allow_external_doctype=True)
    assert check_spans(body, result) == "".join(ElementTree.fromstring(body).itertext())
    declaration = next(event for event in result.events if event.name == "doctype")
    assert declaration.attributes == (
        ("name", "bill"),
        ("system", "bill.dtd"),
        ("public", "-//US Congress//DTDs/bill.dtd//EN"),
    )


def test_inert_permission_does_not_load_a_dtd_or_enable_declared_entities(tmp_path):
    """Inert permission records the DOCTYPE without fetching the DTD or enabling declared entities."""
    path = tmp_path / "test.dtd"
    path.write_text('<!ENTITY outside "changed">')
    declaration = f'<!DOCTYPE r SYSTEM "{path.as_uri()}">'.encode()
    body = declaration + b"<r>source</r>"
    assert check_spans(body, read_xml_events(body, allow_external_doctype=True)) == "source"
    with pytest.raises(MarkupReadError):
        read_xml_events(declaration + b"<r>&outside;</r>", allow_external_doctype=True)
    with pytest.raises(MarkupReadError, match="DOCTYPE"):
        read_xml_events(b'<!DOCTYPE r [<!ENTITY x "changed">]><r>&x;</r>', allow_external_doctype=True)


@pytest.mark.parametrize("value", [None, 0, 1, "true"])
def test_inert_doctype_permission_must_be_explicit_boolean(value):
    """``allow_external_doctype`` must be a real boolean; ``None``, ``0``, ``1`` and ``"true"`` are refused."""
    with pytest.raises(MarkupReadError, match="allow_external_doctype"):
        read_xml_events(b"<r/>", allow_external_doctype=value)


@pytest.mark.parametrize("reader", [read_xml_events, read_html_events])
@pytest.mark.parametrize("setting", ["max_bytes", "max_events", "max_depth"])
@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_bound_configuration_refuses(reader, setting, limit):
    """Every bound setting refuses zero, negative, boolean and fractional limits by name."""
    with pytest.raises(MarkupReadError, match=setting):
        reader(b"<r/>", **{setting: limit})


def test_empty_html_is_an_empty_observation_but_empty_xml_refuses():
    """Empty HTML is an empty observation while empty XML raises ``MarkupReadError``."""
    assert read_html_events(b"") == MarkupRead((), 0, None, None, "utf-8", "utf-8")
    with pytest.raises(MarkupReadError, match="nonempty bytes"):
        read_xml_events(b"")


@pytest.mark.parametrize("setting", ["max_bytes", "max_events", "max_depth"])
@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_empty_html_still_validates_all_bounds(setting, limit):
    """Empty HTML still validates every bound before succeeding."""
    with pytest.raises(MarkupReadError, match=setting):
        read_html_events(b"", **{setting: limit})


@pytest.mark.parametrize("reader", [read_xml_events, read_html_events])
def test_input_event_and_depth_limits_refuse_before_success(reader):
    """Byte, event and depth limits refuse before success, and non-bytes input is refused."""
    body = b"<r>" * 4 + b"text" + b"</r>" * 4
    with pytest.raises(MarkupReadError, match="max_bytes"):
        reader(body, max_bytes=len(body) - 1)
    with pytest.raises(MarkupReadError, match="max_events"):
        reader(body, max_events=4)
    with pytest.raises(MarkupReadError, match="nesting depth"):
        reader(body, max_depth=3)
    with pytest.raises(MarkupReadError, match="bytes"):
        reader("<r/>")


def test_an_html_end_tag_closes_its_innermost_match_exactly_as_a_backward_scan_would():
    """The per-name index closes the innermost open match and everything opened inside it, and ignores an end tag
    nothing opened: on random tag soup its open stack equals a backward scan's after every event."""
    import random

    from spicy_docs.reading import markup

    names = ["a", "b", "c", "bullet", "br"]
    rng = random.Random(20261109)
    for _ in range(200):
        parser = markup._HtmlEvents(b"", "", max_events=10_000, max_depth=10_000)
        expected: list[str] = []
        for _ in range(60):
            name = rng.choice(names)
            if rng.random() < 0.55:
                parser.handle_starttag(name, [])
                if name not in markup.HTML_VOID_TAGS:
                    expected.append(name)
            else:
                parser.handle_endtag(name)
                for index in range(len(expected) - 1, -1, -1):
                    if expected[index] == name:
                        del expected[index:]
                        break
            assert parser.stack == expected
            assert {key: [parser.stack[i] for i in value] for key, value in parser._open.items() if value} == {
                key: [key] * expected.count(key) for key in set(expected)
            }


def test_html_invalid_utf8_refuses():
    """Invalid UTF-8 in HTML raises ``MarkupReadError`` naming UTF-8."""
    with pytest.raises(MarkupReadError, match="UTF-8"):
        read_html_events(b"<p>\xff</p>")


def test_existing_xml_scan_still_preserves_callback_exception_identity():
    """A callback exception propagates with its identity unchanged."""
    marker = RuntimeError("caller failure")

    def fail(*args):
        raise marker

    with pytest.raises(RuntimeError) as failure:
        scan_xml(
            b"<r>text</r>",
            start=lambda *args: None,
            end=lambda *args: None,
            data=fail,
            max_bytes=1024,
            error_type=ValueError,
            label="callback",
        )
    assert failure.value is marker


def test_retained_empty_internal_subset_requires_both_explicit_permissions():
    body = (FIXTURES / "markup_compatibility/289eef3d0a85.raw").read_bytes()
    for permission in ({}, {"allow_external_doctype": True}, {"allow_empty_internal_subset": True}):
        with pytest.raises(MarkupReadError, match="DOCTYPE"):
            read_xml_events(body, **permission)
    result = read_xml_events(body, allow_external_doctype=True, allow_empty_internal_subset=True)
    assert check_spans(body, result) == "".join(ElementTree.fromstring(body).itertext())
    assert "In section 6, add at the end of the bill before the period." in check_spans(body, result)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "iso-8859-1"])
def test_empty_xml_subset_preserves_encoding_and_original_coordinates(encoding):
    body = (
        f'<?xml version="1.0" encoding="{encoding}"?>'
        '<!DOCTYPE r SYSTEM "https://example.invalid/never-fetch" [ \r\n\t ]><r>café</r>'
    ).encode(encoding)
    result = read_xml_events(body, allow_external_doctype=True, allow_empty_internal_subset=True)
    assert check_spans(body, result) == "café"


@pytest.mark.parametrize(
    "subset,content",
    [
        ('<!ENTITY x "changed">', "&x;"),
        ('<!ENTITY x SYSTEM "file:///must-not-read">', "&x;"),
        ('<!ENTITY % x SYSTEM "https://example.invalid/never-fetch">%x;', "source"),
        ("%undeclared;", "source"),
        ('<!ATTLIST r altered CDATA "injected">', "source"),
        ("<!ELEMENT r ANY>", "source"),
        ('<!NOTATION n SYSTEM "file:///must-not-read">', "source"),
        ("<!--not empty-->", "source"),
        ("<?not empty?>", "source"),
    ],
)
def test_empty_subset_permission_refuses_all_content_and_cannot_change_the_document(subset, content):
    body = f'<!DOCTYPE r SYSTEM "https://example.invalid/never-fetch" [{subset}]><r>{content}</r>'.encode()
    with pytest.raises(MarkupReadError):
        read_xml_events(body, allow_external_doctype=True, allow_empty_internal_subset=True)


def test_empty_subset_cannot_supply_entities_from_an_external_dtd(tmp_path):
    dtd = tmp_path / "forbidden.dtd"
    dtd.write_text('<!ENTITY outside "MUST NOT APPEAR"><!ATTLIST r altered CDATA "injected">')
    header = f'<!DOCTYPE r SYSTEM "{dtd.as_uri()}" []>'.encode()
    result = read_xml_events(header + b"<r>source</r>", allow_external_doctype=True, allow_empty_internal_subset=True)
    assert check_spans(header + b"<r>source</r>", result) == "source"
    assert next(event for event in result.events if event.kind == "start").attributes == ()
    with pytest.raises(MarkupReadError):
        read_xml_events(header + b"<r>&outside;</r>", allow_external_doctype=True, allow_empty_internal_subset=True)


def test_compatibility_does_not_repair_truncated_or_malformed_xml():
    valid = (FIXTURES / "markup_compatibility/289eef3d0a85.raw").read_bytes()
    malformed = (FIXTURES / "markup_compatibility/4cad751b9ec4.raw").read_bytes()
    for body in (valid[:-20], malformed):
        with pytest.raises(MarkupReadError, match="malformed"):
            read_xml_events(body, allow_external_doctype=True, allow_empty_internal_subset=True)


@pytest.mark.parametrize("value", [None, 0, 1, "true"])
def test_empty_subset_permission_must_be_explicit_boolean(value):
    with pytest.raises(MarkupReadError, match="allow_empty_internal_subset"):
        read_xml_events(b"<r/>", allow_empty_internal_subset=value)
