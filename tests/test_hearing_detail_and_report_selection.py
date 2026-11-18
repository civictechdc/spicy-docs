"""Two publisher-record reads a host used to restate: a hearing's meeting event id, and the Senate's expenditure report."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spicy_docs.reading.paged_json import PagedJsonSourceError
from spicy_docs.sources.congress.listing import hearing_detail_event_id
from spicy_docs.sources.govinfo.senate_expenditure_reports import is_senate_expenditure_report

#: hearing/119/house/64431, measured 2026-09-19 (tests/fixtures/listings/README.md): associatedMeeting 119003.
HEARING = json.loads((Path(__file__).parent / "fixtures/listings/congress-hearing-detail.json").read_text())["hearing"]


def test_the_hearing_detail_names_its_meeting() -> None:
    assert hearing_detail_event_id([HEARING], congress=119, jacket="64431") == "119003"
    # The package id spells the jacket with leading zeros; the record states the integer.
    assert hearing_detail_event_id([HEARING], congress="119", jacket="064431") == "119003"


def test_a_hearing_that_names_no_meeting_is_none_not_a_refusal() -> None:
    record = {key: value for key, value in HEARING.items() if key != "associatedMeeting"}
    assert hearing_detail_event_id([record], congress=119, jacket=64431) is None


@pytest.mark.parametrize(
    ("records", "congress", "jacket", "refusal"),
    [
        ([HEARING, HEARING], 119, 64431, "2 records"),
        ([], 119, 64431, "0 records"),
        ([HEARING], 119, 64432, "identity differs"),
        ([HEARING], 118, 64431, "identity differs"),
        ([{"associatedMeeting": {"eventId": "1"}}], 119, 64431, "identity differs"),
    ],
)
def test_an_answer_for_another_hearing_or_several_is_refused(records, congress, jacket, refusal) -> None:
    with pytest.raises(PagedJsonSourceError, match=refusal):
        hearing_detail_event_id(records, congress=congress, jacket=jacket)


#: The five titles the live ``published`` CDOC window 2024-01-01..2026-09-20 served under a ``GPO-CDOC-`` id, and
#: titles from the same walk that are not the report (spicy-regs tests/test_senate_expenditures.py, 2026-09-20).
REPORTS = (
    "Report of the Secretary of the Senate: October 1, 2025 to March 31, 2026",
    "Report of the Secretary of the Senate: April 1, 2025 to September 30, 2025",
    "Report of the Secretary of the Senate: October 1, 2024 to March 31, 2025",
    "Report of the Secretary of the Senate: April 1, 2024 to September 30, 2024",
    "Report of the Secretary of the Senate: October 1, 2023 to March 31, 2024",
)
OTHERS = (
    "Report of the Secretary of the Treasury on the State of the Finances",
    "Senate Manual Containing the Standing Rules",
    "Memorial Addresses and Other Tributes",
)


@pytest.mark.parametrize("title", REPORTS)
def test_every_real_report_is_selected_by_its_id_and_title(title: str) -> None:
    assert is_senate_expenditure_report("GPO-CDOC-119sdoc6", title)
    assert not is_senate_expenditure_report("CDOC-119sdoc6", title)  # the reprint carries the GPO- prefix


@pytest.mark.parametrize("title", OTHERS)
def test_the_rest_of_the_collection_is_not(title: str) -> None:
    assert not is_senate_expenditure_report("GPO-CDOC-119sdoc6", title)


def test_a_row_missing_a_field_is_skipped_not_an_error() -> None:
    assert not is_senate_expenditure_report(None, REPORTS[0])
    assert not is_senate_expenditure_report("GPO-CDOC-119sdoc6", None)


@pytest.mark.parametrize("meeting", [[], "119003", {"eventId": True}, {"eventId": ""}, {"eventId": "1.0"}])
def test_malformed_meeting_fields_refuse_instead_of_claiming_no_meeting(meeting):
    with pytest.raises(PagedJsonSourceError):
        hearing_detail_event_id([dict(HEARING, associatedMeeting=meeting)], congress=119, jacket=64431)
