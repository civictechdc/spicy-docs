"""Recovery retains both identities and never promotes valid syntax to complete source text."""

from hashlib import sha256
from pathlib import Path

import pytest

from spicy_docs.extraction.body_text import rendition_text
from spicy_docs.reading.markup import read_xml_events
from spicy_docs.reading.xml_recovery import recover_xml_candidate

pytest.importorskip("lxml")


def test_retained_cut_resolution_is_inspectable_but_remains_partial():
    original = (Path(__file__).parent / "fixtures/markup_compatibility/4cad751b9ec4.raw").read_bytes()
    result = recover_xml_candidate(original)
    assert result.status == "partial"
    assert result.source_sha256 == "4cad751b9ec4c7584d60e1d5059b70d29672853056fd789766b9decad7092498"
    assert result.candidate_sha256 == sha256(result.candidate_body).hexdigest() != result.source_sha256
    assert result.source_bytes == 3289 and result.candidate_bytes == len(result.candidate_body)
    assert result.byte_positions_address == "candidate" and result.qualification == "not_qualified_for_selection"
    assert {entry.code for entry in result.diagnostics} >= {"ERR_ATTRIBUTE_NOT_FINISHED", "ERR_GT_REQUIRED"}
    assert original.endswith(b'idref="H6B5E73D72EE34C31809458EB3A057A3')
    assert result.candidate_body.endswith(b"</resolution>")
    text = rendition_text(result.candidate_body, rendition="xml").text
    assert "S. CON. RES. 5" in text and "TITLE II—Reconciliation" in text
    assert "Sec. 1202. Postal Service discretionary administrative expenses in the Senate." in text
    assert "fiscal years 2022 through 2030" in text
    assert result.reason == "recovery_cannot_establish_content_completeness"


@pytest.mark.parametrize(
    "original",
    [
        b"<r>source</r>",
        b'<!DOCTYPE r SYSTEM "never-fetch.dtd" []><r>source</r>',
    ],
)
def test_well_formed_original_is_returned_without_rewriting(original):
    result = recover_xml_candidate(original)
    assert result.status == "unchanged"
    assert result.candidate_body is original
    assert result.candidate_sha256 == result.source_sha256
    assert not result.diagnostics and not result.transformations
    assert result.lxml_version is None and result.byte_positions_address == "original"


@pytest.mark.parametrize("original", [b"<r><p>retained</r>", b"<r><p>retained</p>", b"<r>A & B</r>"])
def test_syntactic_repair_stays_partial_even_when_retained_words_survive(original):
    result = recover_xml_candidate(original)
    assert result.status == "partial" and result.diagnostics
    assert result.candidate_body != original
    read_xml_events(result.candidate_body)
    assert result.qualification == "not_qualified_for_selection"


@pytest.mark.parametrize(
    "original",
    [
        b'<!DOCTYPE r [<!ENTITY x "changed">]><r>&x;',
        b'<!DOCTYPE r SYSTEM "never-fetch.dtd" [<!ENTITY x SYSTEM "file:///never-read">]><r>&x;',
        b'<!DOCTYPE r SYSTEM "never-fetch.dtd" [<!ATTLIST r altered CDATA "injected">]><r>',
        b'<!DOCTYPE r SYSTEM "never-fetch.dtd" [%undefined;]><r>',
        b'<?xml version="1.0" encoding="unknown"?><r>',
    ],
)
def test_recovery_does_not_override_safety_or_encoding_refusals(original):
    result = recover_xml_candidate(original)
    assert result.status == "refused"
    assert result.candidate_body is None


def test_recovery_never_loads_external_dtd_defaults_or_entities(tmp_path):
    path = tmp_path / "forbidden.dtd"
    path.write_text('<!ENTITY x "MUST NOT APPEAR"><!ATTLIST r altered CDATA "injected">')
    original = f'<!DOCTYPE r SYSTEM "{path.as_uri()}"><r>retained'.encode()
    result = recover_xml_candidate(original)
    assert result.status == "partial"
    assert b"MUST NOT APPEAR" not in result.candidate_body and b"altered=" not in result.candidate_body
    unresolved = recover_xml_candidate(f'<!DOCTYPE r SYSTEM "{path.as_uri()}"><r>&x;'.encode())
    assert unresolved.status == "refused"


def test_irrecoverable_bytes_keep_an_explicit_unresolved_reason():
    result = recover_xml_candidate(b"not an XML document")
    assert result.status == "refused" and result.reason == "no_recoverable_document"
    assert result.source_error and result.candidate_body is None


def test_candidate_byte_and_parser_bounds_are_not_lifted():
    assert recover_xml_candidate(b"<r><p>source</r>", max_candidate_bytes=10).reason == "candidate_exceeds_byte_bound"
    assert recover_xml_candidate(b"<r><p>source</r>", max_events=1).status == "refused"
    assert recover_xml_candidate(b"<r><p>source</r>", max_depth=1).status == "refused"
    with pytest.raises(ValueError, match="within max_bytes"):
        recover_xml_candidate(b"<r><p>source</r>", max_bytes=5)


def test_unchanged_original_also_obeys_the_candidate_byte_bound():
    body = b"<r>A short valid input</r>"
    refused = recover_xml_candidate(body, max_candidate_bytes=len(body) - 1)
    assert refused.status == "refused" and refused.reason == "candidate_exceeds_byte_bound"
    assert refused.candidate_body is None and refused.candidate_bytes == 0
    assert refused.source_sha256 == sha256(body).hexdigest() and refused.source_bytes == len(body)
    exact = recover_xml_candidate(body, max_candidate_bytes=len(body))
    assert exact.status == "unchanged" and exact.candidate_body == body


@pytest.mark.parametrize("name", ["max_candidate_bytes", "max_events", "max_depth"])
@pytest.mark.parametrize("value", [0, -1, True, 1.5])
def test_invalid_recovery_bounds_refuse(name, value):
    with pytest.raises(ValueError, match=name):
        recover_xml_candidate(b"<r>", **{name: value})
