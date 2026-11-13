"""GovInfo's annual CFR package and granule ids read back by the grammar that builds them, and one CFR key spelling."""

from __future__ import annotations

from dataclasses import asdict

import pytest

from spicy_docs.interpretation import citation_grammar
from spicy_docs.interpretation.citation_grammar import cfr_key
from spicy_docs.interpretation.citations import _cfr_section_hits
from spicy_docs.sources.cfr import (
    AnnualCfrSelection,
    CfrSourceError,
    annual_cfr_granule_token,
    annual_cfr_xml_locator,
    compound_part,
    split_annual_cfr_granule_id,
)

PACKAGE = "CFR-2024-title48-vol5"


@pytest.mark.parametrize("selection", [AnnualCfrSelection(2024, 48, 5), AnnualCfrSelection(2026, 14, 0)])
def test_a_package_id_round_trips_through_its_volume(selection: AnnualCfrSelection) -> None:
    assert AnnualCfrSelection.from_package_id(selection.package_id) == selection
    assert annual_cfr_xml_locator(selection).endswith(f"/{selection.package_id}.xml")


@pytest.mark.parametrize("package_id", ["GPO-CFR-INDEX-2025", PACKAGE + "-part700", "CFR-2024-title48", None, 48])
def test_anything_but_a_volume_package_names_no_volume(package_id: object) -> None:
    assert AnnualCfrSelection.from_package_id(package_id) is None


def test_a_well_formed_id_for_an_impossible_volume_refuses_as_construction_does() -> None:
    with pytest.raises(CfrSourceError, match="title 35"):
        AnnualCfrSelection.from_package_id("CFR-2025-title35-vol1")


@pytest.mark.parametrize(("printed", "token"), [("716.2", "716-2"), ("§ 1.1(h)-1", "1-1h-1"), ("Sec. 1-1", "Sec-1-1")])
def test_a_section_granule_built_from_a_printed_number_reads_back_its_token(printed: str, token: str) -> None:
    """The builder spells a printed number into the granule id; the split reads the same token back as the scan's key."""
    selection = AnnualCfrSelection(2025, 30, 3)
    granule = f"{selection.package_id}-sec{annual_cfr_granule_token(printed)}"
    split = split_annual_cfr_granule_id(granule, package_id=selection.package_id)
    assert split.section_token == token
    assert (split.edition_year, split.title) == ("2025", "30")
    located = annual_cfr_xml_locator(AnnualCfrSelection(2025, 30, 3, "716.2")).rsplit("/", 1)[1]
    assert split_annual_cfr_granule_id(located.removesuffix(".xml")).section_token == "716-2"


@pytest.mark.parametrize(
    ("suffix", "part", "section", "token", "host", "part_granule"),
    [
        ("-chap7-appA", None, None, None, None, None),
        ("-part700", "700", None, None, None, "700"),
        ("-part1203a", "1203a", None, None, None, "1203a"),  # a letter suffix is the publisher's part
        ("-part60-id334", "60", None, None, None, "60"),
        ("-part60-id334-subpartA", "60", None, None, None, None),  # nested under the part granule, not it
        ("-sec60-1", None, "60-1", "60-1", None, None),
        ("-sec849-504-id915", None, "849-504-id915", "849-504", None, None),  # -idN: GovInfo's duplicate suffix
        ("-sec746-10-app1", "746", "10-app1", "746-10-app1", "746-10", None),  # a section's appendix
        ("-sec1002-31-toc-id1699", "1002", "31-toc-id1699", "1002-31-toc", "1002-31", None),
    ],
)
def test_a_granule_id_splits_into_the_tokens_it_spells(suffix, part, section, token, host, part_granule) -> None:
    split = split_annual_cfr_granule_id(PACKAGE + suffix, package_id=PACKAGE)
    assert (split.part, split.section, split.section_token, split.host_section, split.part_granule) == (
        part,
        section,
        token,
        host,
        part_granule,
    )
    assert (split.edition_year, split.title) == ("2024", "48")


def test_title_41_part_granules_state_their_compound_part_in_the_heading() -> None:
    assert compound_part("60", "2-AFFIRMATIVE ACTION PROGRAMS") == "60-2"
    assert compound_part("50", "201-GENERAL REGULATIONS") == "50-201"
    assert compound_part("60", "Reserved") is None
    assert compound_part("60", None) is None


def test_one_cfr_key_spelling() -> None:
    assert cfr_key(40, "60") == "40-60"
    assert cfr_key("40", "60", "1") == "40-60.1"
    assert cfr_key("43", "1600", "1601.0-1") == "43-1600.1601.0-1"
    assert cfr_key(None, "60") is None and cfr_key("40", None, "1") is None
    assert cfr_key("40", "60", "") == "40-60"


@pytest.mark.parametrize(
    "text",
    ["40 CFR 60.5 and 40 CFR part 63", "under 46 CFR 1.01-15", "7 CFR parts 210 and 220", "41 CFR 60-1.4"],
)
def test_the_cfr_section_citation_rule_writes_the_cfr_key_spelling(text: str) -> None:
    """Every key the rule writes is ``cfr_key`` of the grammar's own endpoint, the spelling a CFR table joins on."""
    keys = [key for _, _, key, _ in _cfr_section_hits(text)]
    expected = [
        cfr_key(endpoint.cfr_title, endpoint.cfr_part, endpoint.cfr_section)
        for occurrence in citation_grammar.find_cfr_citations(text, expand_qualifiers=False)
        for endpoint in (
            (occurrence.citation.start, occurrence.citation.end)
            if isinstance(occurrence.citation, citation_grammar.CfrCitationRange)
            else (occurrence.citation,)
        )
        if endpoint.cfr_part is not None
    ]
    assert keys == expected and keys


@pytest.mark.parametrize("package", ["CFR-2026-title2-vol01", "CFR-2026-title2-vol1", "CFR-2026-title14-vol0"])
def test_native_package_spelling_survives_numeric_interpretation(package):
    selection = AnnualCfrSelection.from_package_id(package)
    assert selection.package_id == package
    assert annual_cfr_xml_locator(selection).endswith(f"/{package}.xml")
    assert AnnualCfrSelection(**asdict(selection)) == selection


@pytest.mark.parametrize(
    "native",
    [
        "CFR-2026-title2-vol02",
        "CFR-2025-title2-vol01",
        "CFR-2026-title3-vol01",
        "../CFR-2026-title2-vol01",
        "CFR-2026-title2-vol01?other",
        1,
    ],
)
def test_native_package_spelling_cannot_change_selected_coordinates(native):
    with pytest.raises(CfrSourceError, match="numeric coordinates"):
        AnnualCfrSelection(2026, 2, 1, native_package_id=native)
