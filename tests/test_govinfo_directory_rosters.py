"""Printed committee rosters from Congressional Directory granules (fixtures: tests/fixtures/govinfo_directory)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from spicy_docs.sources.govinfo.directory_rosters import (
    DirectoryRosterError,
    normalize_role,
    parse_directory_granule,
    read_directory_mods,
    roster_granules,
)

FIXTURES = Path(__file__).parent / "fixtures" / "govinfo_directory"


def granule(name: str, chamber: str):
    return parse_directory_granule((FIXTURES / name).read_bytes(), name.removesuffix(".htm"), chamber)


def lists(parsed):
    return Counter((seat.committee, seat.subcommittee) for seat in parsed.seats)


def test_joint_committees_keep_each_list_its_chamber_and_its_wrapped_right_column():
    parsed = granule("CDIR-2014-02-18-HOUSECOMMITTEES-4.htm", "joint")
    # The Printing committee's office line is indented six; it still starts its own list (the prototype folded
    # Printing into the Library list).
    assert lists(parsed) == {
        ("Joint Economic Committee", None): 20,
        ("Joint Committee on the Library of Congress", None): 10,
        ("Joint Committee on Printing", None): 10,
        ("Joint Committee on Taxation", None): 9,
    }
    printing = [seat for seat in parsed.seats if seat.committee == "Joint Committee on Printing"]
    assert [(s.name, s.role, s.side, s.member_chamber) for s in printing[:2]] == [
        ("Charles E. Schumer", "Chair", "chair", "S"),
        ("Gregg Harper", "Vice Chair", "chair", "H"),
    ]
    # "Saxby Chambliss, of" / "Georgia." wraps to column 41 under a column at 45: one right-column entry.
    chambliss = next(s for s in printing if s.name == "Saxby Chambliss")
    assert (chambliss.state, chambliss.side, chambliss.member_chamber) == ("GA", "minority", "S")
    assert {s.member_chamber for s in printing if s.side != "chair"} == {"H", "S"}
    assert parsed.dispositions == []


def test_a_wrapped_subcommittee_title_and_every_appropriations_list():
    parsed = granule("CDIR-2018-10-29-SENATECOMMITTEES-appropriations.htm", "senate")
    subs = {sub for _, sub in lists(parsed)}
    # Printed over two lines with a blank line between them.
    assert "Transportation, Housing and Urban Development, and Related Agencies" in subs
    assert len(subs - {None}) == 12
    assert parsed.dispositions == []


def test_staff_indented_titles_untitled_offices_and_vacancies():
    parsed = granule("CDIR-2022-10-26-HOUSECOMMITTEES-2.htm", "house")
    found = lists(parsed)
    # Titled at indent 12 among staff lines, and with no office line: both are committees, not staff.
    assert found[("Select Committee on the Modernization of Congress", None)] == 12
    january_6 = "Select Committee to Investigate the January 6th Attack on the United States Capitol"
    assert found[(january_6, None)] == 9
    assert [(d.kind, d.line) for d in parsed.dispositions] == [("vacancy", 82)]


def test_an_entry_without_of_a_not_yet_named_chair_and_meeting_notes():
    hpsci = granule("CDIR-2016-02-12-HOUSECOMMITTEES-2.htm", "house")
    lobiondo = next(s for s in hpsci.seats if s.name == "Frank A. LoBiondo" and s.subcommittee)
    assert (lobiondo.state, lobiondo.role, lobiondo.subcommittee) == ("NJ", "Chair", "Central Intelligence Agency")
    # "Brad R. Wenstrup,  of Ohio." prints two spaces before "of".
    assert any(s.name == "Brad R. Wenstrup" and s.state == "OH" for s in hpsci.seats)

    small_business = granule("CDIR-2016-02-12-HOUSECOMMITTEES-small-business.htm", "house")
    assert [(d.kind, d.text) for d in small_business.dispositions] == [("vacancy", "TBD, Chair")]
    economic = [s for s in small_business.seats if s.subcommittee == "Economic Growth, Tax and Capital Access"]
    assert [s.side for s in economic] == ["majority"] * 4 + ["minority"]

    energy = granule("CDIR-2022-10-26-SENATECOMMITTEES-energy.htm", "senate")
    assert all("meets" not in (s.subcommittee or "") for s in energy.seats)
    assert lists(energy)[("Energy and Natural Resources", None)] == 20


def test_print_order_runs_chair_first_then_each_column():
    parsed = granule("CDIR-2014-02-18-HOUSECOMMITTEES-4.htm", "joint")
    taxation = [s for s in parsed.seats if s.committee == "Joint Committee on Taxation"]
    assert [s.order for s in taxation] == list(range(1, 10))
    assert [s.side for s in taxation[:3]] == ["chair", "majority", "majority"]


def test_mods_states_the_congress_issue_date_and_members():
    edition = read_directory_mods((FIXTURES / "CDIR-2014-02-18.mods.xml").read_bytes())
    assert (edition.package_id, edition.congress, edition.date_issued) == ("CDIR-2014-02-18", "113", "2014-02-18")
    harper = next(m for m in edition.members if m.bioguide_id == "H001045")
    assert (harper.chamber, harper.state, harper.party, harper.last_name) == ("H", "MS", "R", "harper")
    assert "gregg harper" in harper.names


def test_mods_naming_another_congress_for_a_member_is_refused():
    body = (FIXTURES / "CDIR-2014-02-18.mods.xml").read_bytes().replace(b'congress="113"', b'congress="112"', 1)
    with pytest.raises(DirectoryRosterError, match="members state Congresses"):
        read_directory_mods(body)


def test_roster_granules_are_chosen_by_title_not_suffix():
    listing = [
        {"granuleId": "CDIR-2018-10-29-SENATECOMMITTEES-3", "title": "OFFICERS AND OFFICIALS OF THE SENATE"},
        {"granuleId": "CDIR-2018-10-29-HOUSECOMMITTEES-4", "title": "JOINT COMMITTEES"},
        {"granuleId": "CDIR-2018-10-29-SENATECOMMITTEES-2", "title": "SELECT AND SPECIAL COMMITTEES OF THE SENATE"},
    ]
    assert roster_granules(listing) == {
        "CDIR-2018-10-29-HOUSECOMMITTEES-4": "joint",
        "CDIR-2018-10-29-SENATECOMMITTEES-2": "senate",
    }


@pytest.mark.parametrize(
    ("printed", "role"),
    [
        ("Chairman", "Chair"),
        ("Chairwoman", "Chair"),
        ("Vice-Chair", "Vice Chair"),
        ("Ranking Minority Member", "Ranking Member"),
        ("Democratic Whip", "Democratic Whip"),
        (None, None),
    ],
)
def test_role_labels_normalize_and_unknown_labels_stay_printed(printed, role):
    assert normalize_role(printed) == role


def test_a_directory_package_mods_is_acquired_without_its_body():
    import json

    import httpx

    from spicy_docs.sources.govinfo.bodies import GovInfoBodySourceError, package_mods_locator, package_summary_locator
    from spicy_docs.sources.govinfo.body_acquisition import GovInfoBodyAcquirer, GovInfoBodyBudget

    package = "CDIR-2014-02-18"
    summary = json.dumps({"packageId": package, "collectionCode": "CDIR", "dateIssued": "2014-02-18"}).encode()
    mods = (FIXTURES / "CDIR-2014-02-18.mods.xml").read_bytes()
    urls = []

    def respond(request):
        urls.append(str(request.url))
        return httpx.Response(200, stream=httpx.ByteStream(mods if request.url.path.endswith("/mods") else summary))

    budget = GovInfoBodyBudget(3, 1024, 64 * 1024, 10, 0)
    with GovInfoBodyAcquirer(budget=budget, api_key="test-key", transport=httpx.MockTransport(respond)) as source:
        _, captured, _ = source.acquire_package_metadata(package)
        with pytest.raises(GovInfoBodySourceError, match="requires one of BILLS, CDIR"):
            source.acquire_package_metadata("CRPT-119hrpt1")
        with pytest.raises(GovInfoBodySourceError, match="requires a BILLS printing"):
            source.acquire_bill_metadata(package)
    assert urls == [package_summary_locator(package), package_mods_locator(package), package_summary_locator(package)]
    assert read_directory_mods(captured.body).congress == "113"


def test_names_compare_without_apostrophes_or_a_dotless_i():
    from spicy_docs.sources.govinfo.directory_rosters import normalize_name

    assert normalize_name("Anthony D’Esposito") == normalize_name("Anthony D'Esposito") == "anthony desposito"
    assert normalize_name("Jesús G. ‘‘Chuy’’ Garcı́a") == "jesus g chuy garcia"


def test_a_vacancy_keeps_the_column_it_is_printed_in():
    parsed = granule("CDIR-2022-10-26-HOUSECOMMITTEES-2.htm", "house")
    assert [(d.kind, d.side) for d in parsed.dispositions] == [("vacancy", "minority")]


def test_an_archived_chamber_file_is_read_at_its_capture_and_nothing_else():
    from spicy_docs.sources.congress.committee_rosters import (
        HOUSE_MEMBER_DATA_URL,
        CommitteeRosterError,
        archived_url,
    )

    assert archived_url(HOUSE_MEMBER_DATA_URL, None) == HOUSE_MEMBER_DATA_URL
    assert archived_url(HOUSE_MEMBER_DATA_URL, "20240501161500") == (
        "https://web.archive.org/web/20240501161500id_/https://clerk.house.gov/xml/lists/MemberData.xml"
    )
    with pytest.raises(CommitteeRosterError, match="14-digit"):
        archived_url(HOUSE_MEMBER_DATA_URL, "2024/../evil")


def test_an_archived_chamber_file_served_gzip_encoded_is_read():
    import gzip

    import httpx

    from spicy_docs.sources.congress.committee_rosters import CommitteeRosterAcquirer, CommitteeRosterBudget

    xml = (Path(__file__).parent / "fixtures/congress_rosters/cvc-member-data-excerpt.xml").read_bytes()

    def respond(request):
        assert request.url.host == "web.archive.org"
        return httpx.Response(200, headers={"content-type": "text/xml", "content-encoding": "gzip"},
                              stream=httpx.ByteStream(gzip.compress(xml)))  # fmt: skip

    budget = CommitteeRosterBudget(
        max_requests=2, max_bytes=1 << 20, timeout_seconds=10, min_request_interval_seconds=0
    )
    with CommitteeRosterAcquirer(budget=budget, transport=httpx.MockTransport(respond)) as source:
        senate = source.acquire_senate(archived_at="20240911154349")
    assert senate.capture.content_encoding == "gzip" and senate.roster.senators
