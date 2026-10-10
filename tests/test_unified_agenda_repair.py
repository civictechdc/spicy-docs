"""Historical repair requires exact approved bytes; other XML stays strict."""

import hashlib

import pytest

from spicy_docs.sources.unified_agenda import (
    UnifiedAgendaEdition,
    repair,
    unified_agenda_xml_locator,
    validate_unified_agenda_xml,
)
from spicy_docs.sources.unified_agenda.records import UnifiedAgendaSourceError, scan_unified_agenda_records


def body(edition="200404", control=b"\x19"):
    return (
        b"<REGINFO_RIN_DATA><RIN_INFO><RIN>1084-AA00</RIN><PUBLICATION><PUBLICATION_ID>"
        + edition.encode()
        + b"</PUBLICATION_ID></PUBLICATION><ABSTRACT>Department"
        + control
        + b"s</ABSTRACT></RIN_INFO></REGINFO_RIN_DATA>"
    )


def test_modified_2004_original_is_not_repaired():
    with pytest.raises(UnifiedAgendaSourceError, match="exact approved original"):
        repair.prepare_unified_agenda_xml(body(), publication_id="200404")


def test_approved_test_input_keeps_original_and_exposes_repair(monkeypatch):
    original = body()
    monkeypatch.setitem(
        repair._REPAIRS,
        "200404",
        (hashlib.sha256(original).hexdigest(), len(original), original.index(b"\x19"), "1084-AA00"),
    )
    selected = UnifiedAgendaEdition("200404")
    metadata = validate_unified_agenda_xml(
        original, edition=selected, final_url=unified_agenda_xml_locator(selected), max_bytes=len(original)
    )
    readable, receipt = repair.prepare_unified_agenda_xml(original, publication_id="200404")
    assert metadata.repair == receipt
    assert receipt.input_sha256 == hashlib.sha256(original).hexdigest()
    assert receipt.parsed_sha256 == hashlib.sha256(readable).hexdigest()
    assert receipt.parsed_bytes == receipt.input_bytes + 2
    assert b"\x19" in original and b"\xe2\x80\x99" in readable
    with pytest.raises(UnifiedAgendaSourceError, match="malformed"):
        scan_unified_agenda_records(original, on_record=lambda _: None)


@pytest.mark.parametrize("edition,control", [("202510", b"\x19"), ("200404", b"\x01"), ("200410", b"\x0b")])
def test_other_invalid_xml_is_strict(edition, control):
    selected = UnifiedAgendaEdition(edition)
    with pytest.raises(UnifiedAgendaSourceError):
        validate_unified_agenda_xml(
            body(edition, control), edition=selected, final_url=unified_agenda_xml_locator(selected)
        )


def test_well_formed_revised_2004_needs_no_repair():
    selected = UnifiedAgendaEdition("200404")
    metadata = validate_unified_agenda_xml(
        body(control=b"'"), edition=selected, final_url=unified_agenda_xml_locator(selected)
    )
    assert metadata.repair is None
