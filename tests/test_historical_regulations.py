"""Issue identity and native dated-snapshot scopes remain independent."""

import pytest

from spicy_docs.sources.cfr.models import CfrSourceError, EcfrSelection
from spicy_docs.sources.cfr.snapshots import read_ecfr_snapshot
from spicy_docs.sources.federal_register.issues import read_fr_issue
from spicy_docs.sources.govinfo.mods import GovInfoModsError

MODS = b"""<mods xmlns="http://www.loc.gov/mods/v3"><extension><collectionCode>FR</collectionCode>
<accessId>FR-1939-11-17</accessId><printPageRange first="1" last="4" offset="2"/></extension>
<originInfo><dateIssued>1939-11-17</dateIssued></originInfo><titleInfo><title>Federal Register</title></titleInfo>
<location><url displayLabel="PDF rendition">https://www.govinfo.gov/content/pkg/FR-1939-11-17/pdf/FR-1939-11-17.pdf</url></location></mods>"""
XML = b"""<ECFR><DIV1 TYPE="TITLE" N="1"><HEAD>Title 1</HEAD><DIV5 TYPE="PART" N="18">
<DIV8 TYPE="SECTION" N="18.1"><HEAD>Section A</HEAD><P>A <I>native</I> text</P></DIV8>
<DIV8 TYPE="SECTION" N="18.1"><HEAD>Repeated A</HEAD><P>Other text</P></DIV8>
</DIV5></DIV1></ECFR>"""
URL = "https://www.ecfr.gov/api/versioner/v1/full/2026-08-10/title-1.xml"


def test_issue_native_date_package_and_advertised_only():
    facts = read_fr_issue(MODS, package_id="FR-1939-11-17")
    assert facts["page_ranges"] == [{"first": "1", "last": "4", "offset": "2"}]
    assert len(facts["renditions"]) == 1 and "documents" not in facts
    with pytest.raises(GovInfoModsError, match="native package differs"):
        read_fr_issue(MODS, package_id="FR-1939-11-18")
    with pytest.raises(GovInfoModsError, match="date differs"):
        read_fr_issue(MODS.replace(b">1939-11-17<", b">1939-11-18<"), package_id="FR-1939-11-17")


def test_snapshot_duplicate_native_numbers_keep_positions_and_ancestry():
    snapshot, rows = read_ecfr_snapshot(XML, selection=EcfrSelection(1, "2026-08-10"), final_url=URL)
    assert snapshot["snapshot_date"] == "2026-08-10" and snapshot["content_nodes"] == 2
    assert [r["part"] for r in rows] == ["18", "18"]
    assert rows[0]["text"] == "Section AA native text"
    assert rows[0]["xml_position"] != rows[1]["xml_position"]
    assert XML[rows[0]["byte_start"] :].startswith(b'<DIV8 TYPE="SECTION"')
    assert snapshot["native_metadata"]["stated_date"] is None
    with pytest.raises(CfrSourceError, match="date and scope"):
        read_ecfr_snapshot(XML, selection=EcfrSelection(1, "2026-08-11"), final_url=URL)
    with pytest.raises(CfrSourceError, match="occurrence bound"):
        read_ecfr_snapshot(XML, selection=EcfrSelection(1, "2026-08-10"), final_url=URL, max_nodes=1)


def test_heading_keeps_inline_descendant_text():
    body = XML.replace(b"Section A</HEAD>", b"Section <I>A</I></HEAD>")
    _, rows = read_ecfr_snapshot(body, selection=EcfrSelection(1, "2026-08-10"), final_url=URL)
    assert rows[0]["heading"] == "Section A"


def test_snapshot_bulk_and_external_entities_refuse():
    with pytest.raises(CfrSourceError):
        read_ecfr_snapshot(b"<DLPSTEXTCLASS/>", selection=EcfrSelection(1, "2026-08-10"), final_url=URL)
    with pytest.raises(CfrSourceError):
        read_ecfr_snapshot(
            b'<!DOCTYPE ECFR [<!ENTITY x "boom">]>' + XML, selection=EcfrSelection(1, "2026-08-10"), final_url=URL
        )
