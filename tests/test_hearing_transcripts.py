"""A hearing transcript row carries what the package's own MODS states about the hearing: event id, held date, witnesses."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from spicy_docs.schemas.committee_report_tables import HEARING_TRANSCRIPTS, shape_hearing_transcript
from spicy_docs.sources.govinfo.bodies import package_mods_locator, parse_package_id, validate_package_mods

FIXTURES = Path(__file__).parent / "fixtures"
#: A Senate hearing whose MODS states an event id and no witness (2026-10-03).
SENATE = "CHRG-119shrg64451"
#: A House hearing whose MODS states four witnesses and the event id Congress.gov also pairs it with, wrongly.
HOUSE = "CHRG-118hhrg63377"
#: A Senate hearing published as two granules, whose MODS states its event id and witnesses only there.
GRANULES = "CHRG-118shrg63051"
#: A compiled volume: eleven distinct held dates.
COMPILED = "CHRG-117shrg56721"


def _mods(package: str):
    if package == COMPILED:
        raw = (FIXTURES / "govinfo_compiled_hearing" / f"{package}.mods.xml").read_bytes()
    else:
        raw = (FIXTURES / "hearing_transcripts" / f"mods-{package}.xml").read_bytes()
    return validate_package_mods(raw, package=package, final_url=package_mods_locator(package), max_bytes=1_000_000)


def _row(package: str, *, event_id: str | None = None) -> dict:
    """One row shaped from the package's own MODS; the capture facts are placeholders the tests do not read."""
    capture = SimpleNamespace(
        requested_url="u", resolved_url="u", byte_size=1, sha256="sha256:" + "0" * 64, observed_at="t"
    )
    body = SimpleNamespace(
        identity=parse_package_id(package),
        summary=SimpleNamespace(title="T", date_issued="2026-07-29", last_modified="2026-09-24T00:00:00Z"),
        body_capture=capture,
        format="htm",
        body=SimpleNamespace(media_type="text/html"),
        mods=_mods(package),
    )
    return shape_hearing_transcript(body, event_id=event_id)


def test_the_mods_event_id_and_held_date_reach_the_row() -> None:
    """RED before the reader: the Senate hearing's MODS states eventId 338685, which no column carried."""
    mods = _mods(SENATE)
    assert mods.event_ids == ("338685",)
    row = _row(SENATE)
    assert row["mods_event_id"] == "338685"
    assert row["held_date"] == "2026-07-29"
    # Congress.gov names no meeting here and the caller passed none: the MODS id fills its own column only.
    assert row["event_id"] is None


def test_a_mods_that_states_no_witness_publishes_null_not_an_empty_list() -> None:
    """MODS has no element for "no witnesses", so its silence is absence: NULL, never ``[]``."""
    assert _mods(SENATE).witnesses == ()
    assert _row(SENATE)["witnesses_json"] is None


def test_the_witnesses_are_the_mods_statements_verbatim_in_document_order() -> None:
    mods = _mods(HOUSE)
    expected = [
        "Curtis Legeyt, President and CEO, National Association of Broadcasters",
        "Grant B. Spellmeyer, President and CEO, America's Communications Association--ACA Connects",
        "David Gandler, Board Member and CEO, Fubotv INC",
        "Jonathan Schwantes, Senior Policy Counsel and Manager of Special Projects, Consumer Reports",
    ]
    assert list(mods.witnesses) == expected
    assert json.loads(_row(HOUSE)["witnesses_json"]) == expected


def test_a_congress_gov_event_id_is_never_overridden_and_a_misassignment_is_carried_as_stated() -> None:
    """63377 is "Lights, Camera, Subscriptions"; both publishers pair it with 116369, a different hearing that day.

    The MODS's subcommittee (Communications and Technology) is what tells the two apart, so it is read too.
    """
    mods = _mods(HOUSE)
    assert mods.event_ids == ("116369",)
    assert mods.subcommittees == ("Subcommittee on Communications and Technology",)
    row = _row(HOUSE, event_id="116369")
    assert row["event_id"] == row["mods_event_id"] == "116369"
    # A Congress.gov statement that differed would stay in event_id; the MODS one keeps its own column.
    other = _row(HOUSE, event_id="116330")
    assert other["event_id"] == "116330" and other["mods_event_id"] == "116369"


def test_a_hearing_published_as_granules_states_its_facts_in_them() -> None:
    """The root of a two-granule package states no eventId or witness; the transcript granule and its addendum do."""
    mods = _mods(GRANULES)
    assert mods.event_ids == ("336227", "336227")
    assert mods.witnesses == (
        "Abbate, Julie",
        "Bolar, Kelsey",
        "Hernandez, Bonnie",
        "James, Kenneth",
        "White, Brandy Moore",
        "Wingfield, Breane",
    )
    assert mods.subcommittees == ("Subcommittee on Criminal Justice and Counterterrorism",) * 2
    row = _row(GRANULES)
    assert row["mods_event_id"] == "336227" and len(json.loads(row["witnesses_json"])) == 6
    assert row["held_date"] == "2024-09-25"


def test_a_compiled_volume_keeps_its_first_held_date() -> None:
    """Eleven distinct dates: the row carries the first, while the bill-link scalar stays NULL for want of a pairing."""
    mods = _mods(COMPILED)
    assert len(set(mods.held_dates)) == 11 and mods.held_date is None
    assert _row(COMPILED)["held_date"] == mods.first_held_date == mods.held_dates[0] == "2021-03-09"
    # One date stated: both rules agree, so the two columns differ only on a compiled volume.
    assert _mods(SENATE).held_date == _mods(SENATE).first_held_date == "2026-07-29"


@pytest.mark.parametrize("column", ["witnesses_json", "held_date", "mods_event_id"])
def test_the_mods_columns_are_appended_after_every_existing_column(column: str) -> None:
    assert HEARING_TRANSCRIPTS.columns[-3:] == ("witnesses_json", "held_date", "mods_event_id")
    assert column in HEARING_TRANSCRIPTS.descriptions
