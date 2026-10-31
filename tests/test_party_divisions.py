"""House and Senate history pages: sessions, divisions and party control with effective dates.

Fixtures are the three whole pages as served on 2026-10-31 (gzip; the original sha256 of each is in
``fixtures/party_divisions/PROVENANCE.md``), so every count below is the page's own.
"""

from __future__ import annotations

import gzip
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.congress.party_divisions import (
    HOUSE_PARTY_DIVISIONS_URL,
    SENATE_PARTY_DIVISION_URL,
    PartyDivisionAcquirer,
    PartyDivisionBudget,
    PartyDivisionError,
    PartyDivisionRefusedError,
    PartyDivisionUnavailableError,
    parse_house_party_divisions,
    parse_house_session_dates,
    parse_senate_party_division,
    party_control,
    senate_sessions,
)

FIXTURES = Path(__file__).parent / "fixtures" / "party_divisions"
SESSIONS = gzip.decompress((FIXTURES / "house-session-dates-2026-10-31.html.gz").read_bytes())
HOUSE = gzip.decompress((FIXTURES / "house-party-divisions-2026-10-31.html.gz").read_bytes())
SENATE = gzip.decompress((FIXTURES / "senate-party-division-2026-10-31.html.gz").read_bytes())
BUDGET = PartyDivisionBudget(max_requests=3, max_bytes=4 * 1024**2, timeout_seconds=7, min_request_interval_seconds=0)


def test_house_sessions_continue_a_blank_congress_cell_and_leave_the_open_session_open():
    sessions = parse_house_session_dates(SESSIONS)
    assert len(sessions) == 264
    assert {s.congress for s in sessions} == set(range(1, 120))
    first, last = sessions[0], sessions[-1]
    assert (first.congress, first.session, first.begins, first.adjourned) == (
        1,
        "1",
        date(1789, 3, 4),
        date(1789, 9, 29),
    )
    assert (first.calendar_days, first.legislative_days) == (168, 168)
    assert (last.congress, last.session, last.begins, last.adjourned) == (119, "2", date(2026, 1, 3), None)
    # The page prints "Nov.17, 1800" without a space; the date still reads.
    assert any(s.begins == date(1800, 11, 17) for s in sessions)


def test_house_divisions_rename_their_party_columns_per_era_and_resolve_footnotes():
    divisions = parse_house_party_divisions(HOUSE)
    assert [d.congress for d in divisions] == list(range(1, 120))
    assert divisions[0].parties == (("Pro-Administration", 37), ("Anti-Administration", 28))
    seventy_second = divisions[71]
    assert seventy_second.parties == (("Democrats", 216), ("Republicans", 218))
    assert "Democrats organized with the majority" in seventy_second.footnotes[0]


def test_senate_footnotes_are_one_entry_per_numbered_note():
    notes = parse_senate_party_division(SENATE)[116].footnotes
    assert len(notes) == 2 and notes[1].startswith("2. Following runoff elections")


def test_a_marked_house_footnote_that_is_not_printed_refuses():
    body = HOUSE.replace(b"<p><sup>2</sup>", b"<p><sup>9</sup>")
    with pytest.raises(PartyDivisionError, match="footnote '2'"):
        parse_house_party_divisions(body)


def test_senate_division_keeps_each_dated_change_and_the_majority_listed_first():
    congresses = parse_senate_party_division(SENATE)
    assert [c.congress for c in congresses] == list(range(1, 120))
    c117 = congresses[116]
    assert (c117.term_begins, c117.term_ends, c117.majority) == (date(2021, 1, 3), date(2023, 1, 3), "48 Democrats")
    assert [(p.effective_from, p.parties[0][0]) for p in c117.periods] == [
        (date(2021, 1, 3), "Republicans"),
        (date(2021, 1, 20), "Democrats"),
        (date(2022, 1, 3), "Democrats"),
    ]
    # 118th, 2nd session: the page leaves the 1/3/2024 vacancy cell blank; it stays blank.
    assert congresses[117].periods[1].vacancies is None and congresses[117].periods[1].total == 100
    # A cell stating two dates holds from the later one; "--" opens the session.
    by_stated = {p.effective_stated: p for c in congresses for p in c.periods}
    assert by_stated["12/14/1819; 12/22/1819"].effective_from == date(1819, 12, 22)
    assert by_stated["6/23/1868–7/25/1868"].effective_from == date(1868, 7, 25)
    opened = next(p for p in congresses[41].periods if p.effective_stated == "--")
    assert opened.effective_from == opened.session_begins == date(1871, 3, 4)


def test_senate_sessions_merge_a_session_split_by_a_change():
    sessions = [s for s in senate_sessions(parse_senate_party_division(SENATE)) if s.congress == 117]
    assert [(s.session, s.begins, s.adjourned) for s in sessions] == [
        ("1", date(2021, 1, 3), date(2022, 1, 3)),
        ("2", date(2022, 1, 3), date(2023, 1, 3)),
    ]


def test_party_control_is_one_row_per_change_with_effective_dates():
    rows = party_control(parse_house_party_divisions(HOUSE), parse_senate_party_division(SENATE))
    senate_117 = [r for r in rows if r.chamber == "senate" and r.congress == 117]
    # The 2nd session states the same division as the end of the 1st, so it is no change.
    assert [(r.effective_from, r.effective_to, r.majority_party) for r in senate_117] == [
        (date(2021, 1, 3), date(2021, 1, 19), "Republicans"),
        (date(2021, 1, 20), date(2023, 1, 3), "Democrats"),
    ]
    house_72 = next(r for r in rows if r.chamber == "house" and r.congress == 72)
    assert (house_72.majority_party, house_72.majority_seats, house_72.majority_basis) == (
        "Democrats",
        216,
        "house-footnote-organized",
    )
    assert house_72.source_url == HOUSE_PARTY_DIVISIONS_URL
    # The current Congress's rows run open-ended in both chambers.
    current = [r for r in rows if r.congress == 119]
    assert {r.chamber for r in current} == {"house", "senate"} and all(r.effective_to is None for r in current)
    # The 83rd Congress's Republicans kept the majority with fewer seats after July 1953: the page lists them first.
    senate_83 = [
        r for r in rows if r.chamber == "senate" and r.congress == 83 and r.effective_from >= date(1953, 7, 31)
    ]
    assert senate_83 and all(
        r.majority_party == "Republicans" and r.source_url == SENATE_PARTY_DIVISION_URL for r in senate_83
    )
    # Seven Congresses' larger party held no more than half the House: marked, never called the majority caucus.
    plurality = {r.congress for r in rows if r.majority_basis == "house-seats-plurality"}
    assert plurality == {18, 31, 34, 36, 38, 46, 65}
    # The page's one truncated header ("Pro-Admi", 2nd Congress) carries its era's spelling.
    assert "Pro-Admi" not in {r.majority_party for r in rows}


def test_each_change_ends_the_day_before_the_next_and_the_last_on_the_congress_end():
    """Closed day intervals: within a Congress and chamber every day has exactly one row (ss-e9qj review).

    The rows used to end on the next row's first day inside a Congress but on the printed last day at its end, so
    one rule shared a day and the other did not.  The 107th Senate changed hands three times in 2001.
    """
    rows = party_control(parse_house_party_divisions(HOUSE), parse_senate_party_division(SENATE))
    senate = parse_senate_party_division(SENATE)
    terms = {congress.congress: congress.term_ends for congress in senate}
    current = max(terms)
    by_congress: dict[tuple[str, int], list] = {}
    for row in rows:
        by_congress.setdefault((row.chamber, row.congress), []).append(row)
    for (_, congress), changes in by_congress.items():
        for earlier, later in pairwise(changes):
            assert earlier.effective_to == later.effective_from - timedelta(days=1)
        assert changes[-1].effective_to == (None if congress == current else terms[congress])
        assert all(row.effective_to is None or row.effective_from <= row.effective_to for row in changes)
    senate_107 = [(r.effective_from, r.effective_to) for r in by_congress[("senate", 107)]]
    assert len(senate_107) > 1 and senate_107[-1][1] == date(2003, 1, 3)
    # A mid-Congress change: the 117th's 50-50 Senate passed to the Democrats on 1/20/2021.
    first_117 = by_congress[("senate", 117)][0]
    assert (first_117.effective_to, first_117.majority_party) == (
        date(2021, 1, 19),
        "Republicans",
    )


class Transport(httpx.MockTransport):
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append(request)
        return next(self.responses)


def html_response(body: bytes, status: int = 200):
    return httpx.Response(status, stream=httpx.ByteStream(body), headers={"content-type": "text/html; charset=utf-8"})


def test_the_acquirer_captures_each_page_once_and_parses_it_before_returning():
    transport = Transport(html_response(SESSIONS), html_response(HOUSE), html_response(SENATE))
    with PartyDivisionAcquirer(budget=BUDGET, transport=transport) as source:
        sessions = source.acquire_house_session_dates()
        house = source.acquire_house_divisions()
        senate = source.acquire_senate_division()
    assert len(sessions.parsed) == 264 and len(house.parsed) == 119 and len(senate.parsed) == 119
    assert senate.capture.byte_size == len(SENATE) and senate.capture.requested_url == SENATE_PARTY_DIVISION_URL
    assert len(transport.calls) == 3


def test_the_acquirer_names_a_bot_wall_and_keeps_an_unavailable_answer():
    transport = Transport(html_response(b"<html>Unauthorized</html>", 403), html_response(b"", 404))
    with PartyDivisionAcquirer(budget=BUDGET, transport=transport) as source:
        with pytest.raises(PartyDivisionRefusedError):
            source.acquire_senate_division()
        with pytest.raises(PartyDivisionUnavailableError) as unavailable:
            source.acquire_house_divisions()
    assert unavailable.value.capture.status_code == 404
