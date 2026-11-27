"""Complete retained law and Statutes at Large references keep distinct scopes, spans and bounded failures."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from spicy_docs.interpretation.native_legal_references import interpret_native_references
from spicy_docs.reading.xml_text import TEXT_OFFSET_UNIT, USLM_RENDITION, read_xml_text_index
from spicy_docs.schemas.native_reference_rows import (
    NATIVE_LEGAL_REFERENCE_RULE,
    shape_legislative_reference,
    shape_native_reference_read,
)
from spicy_docs.sources.govinfo.native_references import scan_law_references, scan_statute_references
from spicy_docs.sources.govinfo.uslm import (
    StatutesAtLargeSelection,
    statutes_at_large_xml_locator,
    validate_statutes_at_large_xml,
)

FIXTURES = Path(__file__).parent / "fixtures/uslm"


def _resolve_xpath(root: ET.Element, xpath: str) -> ET.Element:
    steps = [int(step.strip("[]")) for step in xpath.split("/*")[1:]]
    assert steps[0] == 1
    node = root
    for index in steps[1:]:
        node = list(node)[index - 1]
    return node


def test_complete_law_literal_reference_rows():
    rows = []
    body = (FIXTURES / "plaw-119publ77.xml").read_bytes()
    text_index = read_xml_text_index(body, source_family="law")
    result = scan_law_references(body, on_reference=rows.append)
    assert result.references == len(rows) and rows
    assert any(o.element.tag == "{http://schemas.gpo.gov/xml/uslm}ref" for o in rows)
    shaped = shape_legislative_reference(
        rows[0],
        source_family="law",
        source_record_key="119-public-77",
        occurrence_index=0,
        input_sha256="sha256:" + "a" * 64,
        source_locator="synthetic:control",
        text_span=text_index.span_for_xpath(rows[0].element.source_xpath),
    )
    assert shaped["source_family"] == "law" and shaped["edition"] is None
    assert shaped["text_rendition"] == USLM_RENDITION
    assert shaped["text_offset_unit"] == TEXT_OFFSET_UNIT
    assert shaped["text_span_start"] is not None and shaped["text_span_end"] is not None
    assert shaped["span_text"] == text_index.text[int(shaped["text_span_start"]) : int(shaped["text_span_end"])]


def test_law_failures_and_successful_empty():
    assert scan_law_references(b"<pLaw/>").references == 0
    with pytest.raises(ValueError):
        scan_law_references(b"<pLaw><ref/></broken>")
    with pytest.raises(ValueError):
        scan_law_references(b"<pLaw><ref/><ref/></pLaw>", max_observations=1)


@pytest.mark.parametrize(
    ("fixture", "volume", "expected_count", "expected_statuses"),
    [
        (
            "statute-65-excerpt.xml",
            65,
            6,
            {"native_statute_href", "native_section_href", "unsupported_href"},
        ),
        (
            "statute-137-excerpt.xml",
            137,
            28,
            {"native_statute_href", "native_section_href", "native_public_law_href", "unsupported_href"},
        ),
    ],
)
def test_statute_excerpts_validate_extract_spans_and_match_independent_xpath_oracle(
    fixture: str, volume: int, expected_count: int, expected_statuses: set[str]
) -> None:
    body = (FIXTURES / fixture).read_bytes()
    selection = StatutesAtLargeSelection(volume)
    locator = statutes_at_large_xml_locator(selection)
    metadata = validate_statutes_at_large_xml(body, selection=selection, final_url=locator)
    assert metadata.source == "statutes-at-large" and metadata.volume == str(volume)

    text_index = read_xml_text_index(body, source_family="statute")
    refs = []
    scan = scan_statute_references(body, on_reference=refs.append)
    assert scan.references == len(refs) == expected_count

    sha = "sha256:" + hashlib.sha256(body).hexdigest()
    shaped = [
        shape_legislative_reference(
            obs,
            source_family="statute",
            source_record_key=f"STATUTE-{volume}",
            input_sha256=sha,
            occurrence_index=i,
            source_locator=locator,
            text_span=text_index.span_for_xpath(obs.element.source_xpath),
        )
        for i, obs in enumerate(refs)
    ]
    scope_id = shaped[0]["scope_id"]
    assert scope_id is not None
    completed = interpret_native_references(
        shaped,
        resolve=lambda candidates, _texts: [{**c, "target_status": "not_checked"} for c in candidates],
        text_indexes={(scope_id, sha): text_index},
    )
    read = shape_native_reference_read(
        source_family="statute",
        source_record_key=f"STATUTE-{volume}",
        edition=None,
        input_sha256=sha,
        source_locator=locator,
        source_bytes=len(body),
        occurrence_count=len(completed),
        manifest_sha256="sha256:" + "b" * 64,
        text_rendition=text_index.rendition,
        text_offset_unit=text_index.offset_unit,
        text_rendition_sha256=text_index.rendition_sha256,
    )
    assert read["source_family"] == "statute" and read["rule_version"] == NATIVE_LEGAL_REFERENCE_RULE
    assert read["text_rendition"] == USLM_RENDITION and read["text_offset_unit"] == TEXT_OFFSET_UNIT
    assert read["text_rendition_sha256"] == text_index.rendition_sha256
    assert {row["interpretation_status"] for row in completed} == expected_statuses

    root = ET.fromstring(body)
    for row in completed:
        xpath = row["source_path"]
        assert xpath is not None
        elem = _resolve_xpath(root, xpath)
        assert elem.tag == row["element_tag"]
        assert row["attributes_json"] is not None
        assert dict(elem.attrib) == json.loads(row["attributes_json"])
        assert row["text_span_start"] is not None and row["text_span_end"] is not None
        start, end = int(row["text_span_start"]), int(row["text_span_end"])
        assert text_index.text[start:end] == row["span_text"] == "".join(elem.itertext())
        assert row["text_rendition_sha256"] == text_index.rendition_sha256
        assert row["target_candidates_json"] is not None
        for candidate in json.loads(row["target_candidates_json"]):
            assert (candidate["rendition_span_start"], candidate["rendition_span_end"]) == (start, end)
            assert (
                text_index.text[candidate["rendition_span_start"] : candidate["rendition_span_end"]] == row["span_text"]
            )


def test_statute_scanner_handles_empty_footnote_without_href_and_refusals() -> None:
    empty = b'<statutesAtLarge xmlns="http://schemas.gpo.gov/xml/uslm"><meta><volume>1</volume></meta><main><p>No refs.</p></main></statutesAtLarge>'
    assert scan_statute_references(empty).references == 0

    footnote_only = (
        b'<statutesAtLarge xmlns="http://schemas.gpo.gov/xml/uslm"><meta><volume>1</volume></meta>'
        b'<main><content>Text<ref class="footnoteRef" idref="fn1"><i>(a)</i></ref>.</content></main></statutesAtLarge>'
    )
    refs = []
    scan_statute_references(footnote_only, on_reference=refs.append)
    assert len(refs) == 1 and refs[0].href is None
    idx = read_xml_text_index(footnote_only, source_family="statute")
    row = shape_legislative_reference(
        refs[0],
        source_family="statute",
        source_record_key="STATUTE-1",
        input_sha256="sha256:" + hashlib.sha256(footnote_only).hexdigest(),
        occurrence_index=0,
        source_locator=statutes_at_large_xml_locator(StatutesAtLargeSelection(1)),
        text_span=idx.span_for_xpath(refs[0].element.source_xpath),
    )
    assert row["href"] is None and row["span_text"] == "(a)"
    completed = interpret_native_references([row], resolve=lambda c, _: c)
    assert completed[0]["interpretation_status"] == "unsupported_href"

    with pytest.raises(ValueError):
        scan_statute_references(b"<statutesAtLarge><ref/></broken>")
    with pytest.raises(ValueError):
        scan_statute_references(b"<statutesAtLarge><ref/><ref/></statutesAtLarge>", max_observations=1)
    with pytest.raises(ValueError):
        scan_statute_references(b"<statutesAtLarge/>", max_bytes=1)
    with pytest.raises(ValueError):
        scan_statute_references(b'<!DOCTYPE statutesAtLarge [<!ENTITY e "x">]><statutesAtLarge>&e;</statutesAtLarge>')
