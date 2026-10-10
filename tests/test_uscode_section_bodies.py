"""Content fields round-trip to retained originals without conflating notes."""

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from spicy_docs.sources.uscode import UsCodeSourceError
from spicy_docs.sources.uscode import section_bodies as reader

FIXTURES = Path(__file__).parent / "fixtures" / "uscode"
NS = "{http://xml.house.gov/schemas/uslm/1.0}"


def annual_rows(body):
    rows = []
    assert reader.scan_annual_section_bodies(body, on_section=rows.append) == len(rows)
    return rows


def xml_rows(body):
    rows = []
    assert reader.scan_xml_section_bodies(body, on_section=rows.append) == len(rows)
    return rows


def test_retained_annual_stub_keeps_notes_and_null_body_with_original_spans():
    raw = (FIXTURES / "annual-2012usc40-sections.htm").read_bytes()
    stub, live = annual_rows(raw)
    assert stub.structure.bracketed and stub.body_text is None and live.body_text is None
    assert [f.name for f in stub.fields] == ["repealedhead", "repealsummary", "notes", "effectivedate-repeal-note"]
    assert "60 days after Oct. 6, 2006" in stub.fields[-1].text
    for row in (stub, live):
        for value in row.fields:
            html = raw[slice(*value.byte_span)]
            assert html and b"field-end:" not in html or value.name == "notes"
    assert raw[slice(*live.fields[0].byte_span)].decode() == live.structure.heading.html


def test_annual_named_statute_ranges_empty_encoding_and_unknown_fields():
    raw = b"""<!-- documentid:x usckey:N --><!-- itempath:/50/APPENDIX/[Secs. 1 to 3 -->
<!-- field-start:statute --><p>First &amp; <b>second</b>.</p><p>Next.</p><!-- field-end:statute -->
<!-- field-start:sourcecredit --><p>Credit.</p><!-- field-end:sourcecredit -->
<!-- field-start:unknown --><p>Bad \xff byte.</p><!-- field-end:unknown -->
<!-- itempath:/50/APPENDIX/Sec. 4 --><!-- field-start:statute --><!-- field-end:statute -->"""
    first, second = annual_rows(raw)
    assert first.structure.parts[0].range_end == "3"
    assert first.body_text == "First & second.\nNext.\n"
    assert first.issues == ("invalid_utf8",)
    assert "Credit" not in first.body_text and first.fields[2].name == "unknown"
    assert raw[slice(*first.fields[0].byte_span)] == b"<p>First &amp; <b>second</b>.</p><p>Next.</p>"
    assert second.body_text == "" and "missing_usckey" in second.issues


@pytest.mark.parametrize("tail", [b"<!-- field-start:statute -->Text", b"<!-- field-end:statute -->", b"<!--"])
def test_annual_malformed_late_field_refuses(tail):
    with pytest.raises(UsCodeSourceError):
        annual_rows(b"<!-- itempath:/1/Sec. 1 -->" + tail)


def test_real_xml_fields_and_hierarchy_match_independent_tree_text():
    raw = (FIXTURES / "title-05-s423.xml").read_bytes()
    rows = xml_rows(raw)
    assert len(rows) == 1
    row = rows[0]
    section = ET.fromstring(raw).find(NS + "section")
    assert row.native_text == "".join(section.itertext())
    assert row.element.source_xpath == "/*[1]/*[1]"
    assert row.ancestors[0].attributes["identifier"] == "/us/usc/t5"
    assert row.context == "main-body-candidate"
    assert [(f.name, f.text) for f in row.fields] == [(e.tag, "".join(e.itertext())) for e in section]
    assert "annual rate of basic pay" in row.body_text
    assert "Historical and Revision Notes" not in row.body_text
    assert "Pub. L. 117–286" not in row.body_text
    assert row.issues == ()


def test_xml_nested_note_occurrences_unknown_children_and_empty_body_are_explicit():
    raw = f'''<uscDoc xmlns="{NS[1:-1]}"><section identifier="/us/usc/t50a/s1...3" status="repealed">
<num>1 to 3</num><mystery>Unknown</mystery><content/><notes><quotedContent><section>
<content>Quoted &amp; preserved.</content></section></quotedContent></notes></section></uscDoc>'''.encode()
    quoted, outer = xml_rows(raw)
    assert quoted.context == "notes-or-quoted-content" and quoted.body_text == "Quoted & preserved."
    assert quoted.element.attributes == {}
    assert outer.body_text == "" and outer.issues == ("unclassified-child:" + NS + "mystery",)
    assert outer.element.attributes["identifier"] == "/us/usc/t50a/s1...3"
    assert "Unknown" in outer.native_text
    assert xml_rows(f'<section xmlns="{NS[1:-1]}"><num>Stub</num></section>'.encode())[0].body_text is None


def test_bounds_foreign_namespace_and_callback_failure(monkeypatch):
    raw = f'<section xmlns="{NS[1:-1]}"><content>Long</content></section>'.encode()
    monkeypatch.setattr(reader, "MAX_SECTION_CHARACTERS", 2)
    with pytest.raises(UsCodeSourceError, match="content bound"):
        xml_rows(raw)
    assert xml_rows(b'<section xmlns="foreign"><content>Not USLM</content></section>') == []
    with pytest.raises(UsCodeSourceError):
        reader.scan_xml_section_bodies(raw, on_section=lambda _: None, max_bytes=1)
    monkeypatch.setattr(reader, "MAX_SECTION_CHARACTERS", 100)
    error = RuntimeError("sink")

    def broken(_):
        raise error

    with pytest.raises(RuntimeError) as raised:
        reader.scan_xml_section_bodies(raw, on_section=broken)
    assert raised.value is error
    with pytest.raises(UsCodeSourceError):
        xml_rows(raw + b"<broken>")


def test_nested_notes_do_not_leak_into_outer_body_and_singular_note_context_survives():
    raw = f'''<uscDoc xmlns="{NS[1:-1]}"><section><subsection><num>(a)</num>
<content>Present body.</content><notes><note><section><content>Quoted former law.</content>
</section></note></notes><sourceCredit>Credit text.</sourceCredit></subsection>
<note><section><content>Another quotation.</content></section></note></section></uscDoc>'''.encode()
    quoted, singular, outer = xml_rows(raw)
    assert quoted.context == singular.context == "notes-or-quoted-content"
    assert "Present body." in outer.body_text
    assert "Quoted former law." not in outer.body_text and "Another quotation." not in outer.body_text
    assert "Credit text." not in outer.body_text
    assert "Quoted former law." in outer.fields[0].text
    assert "Another quotation." in outer.native_text
