"""A GAO report's PDF front matter states who it is addressed to: the requester type, committees and members.

Every page text here is cut from a PDF fetched from ``files.gao.gov`` on 2026-10-05 (``tests/fixtures/
gao_report_requesters/``, provenance in its README); each expected value was read by hand from that page text. The
measurement against the R package and the hand checks are in ``corpora/gao-requesters-2026-10-05/``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spicy_docs.sources.gao.report_requesters import (
    CG_INITIATED,
    COLLECTIVE,
    CONGRESSIONAL_REQUEST,
    CORRESPONDENCE,
    COVER,
    LISTED,
    NAMED,
    NOT_READ,
    REFUSALS,
    REPORT_REQUESTERS_RULE,
    REQUESTER_TYPES,
    TESTIMONY,
    UNREAD,
    GaoReportRequesterError,
    read_pdf_requesters,
    read_requesters,
)

FIXTURES = Path(__file__).parent / "fixtures" / "gao_report_requesters"
ARMED_SERVICES = ("Committee on Armed Services (Senate)", "Committee on Armed Services (House)")


def pages(name: str) -> list[str]:
    """A fixture's page texts in place, a page the cut left out empty."""
    fixture = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return [fixture["pages"].get(str(number), "") for number in range(1, fixture["pdf_pages"] + 1)]


def read(name: str, product_id: str | None = None):
    return read_requesters(pages(name), product_id=product_id or name)


@pytest.mark.parametrize(
    ("name", "kind", "addressees", "committees", "members"),
    [
        (
            "gao-15-74",
            CONGRESSIONAL_REQUEST,
            NAMED,
            ("Committee on Ways and Means (House)",),
            ("Sander Levin, Ranking Member",),
        ),
        (
            "gao-16-313",
            CONGRESSIONAL_REQUEST,
            NAMED,
            ("Committee on Appropriations (House)",),
            ("Ken Calvert, Chairman", "Betty McCollum, Ranking Member"),
        ),
        (
            "gao-23-106042",
            CONGRESSIONAL_REQUEST,
            LISTED,
            (
                "Committee on Armed Services (Senate)",
                "Committee on Appropriations (Senate)",
                "Committee on Armed Services (House)",
                "Committee on Appropriations (House)",
            ),
            (
                "Jack Reed, Chairman",
                "James M. Inhofe, Ranking Member",
                "Jon Tester, Chair",
                "Richard Shelby, Ranking Member",
                "Adam Smith, Chairman",
                "Mike Rogers, Ranking Member",
                "Betty McCollum, Chair",
                "Ken Calvert, Ranking Member",
            ),
        ),
        (
            "gao-26-107779",
            CONGRESSIONAL_REQUEST,
            LISTED,
            (
                "Committee on Health, Education, Labor and Pensions (Senate)",
                "Committee on Appropriations (Senate)",
                "Committee on Oversight and Government Reform (House)",
                "Committee on Appropriations (House)",
            ),
            (
                "Bill Cassidy, M.D., Chair",
                "Bernard Sanders, Ranking Member",
                "John Hoeven, Chair",
                "Jeanne Shaheen, Ranking Member",
                "James Comer, Chairman",
                "Andy Harris, Chairman",
                "Sanford Bishop, Jr., Ranking Member",
            ),
        ),
        ("gao-15-332t", TESTIMONY, NOT_READ, (), ()),
        ("gao-17-313sp", CG_INITIATED, NOT_READ, (), ()),
        ("gao-20-287pr", CG_INITIATED, NOT_READ, (), ()),
        (
            "gao-15-601r",
            CORRESPONDENCE,
            NAMED,
            ("Committee on Health, Education, Labor, and Pensions (Senate)",),
            ("Bernard Sanders, Ranking Member",),
        ),
        (
            "gao-20-447r",
            CORRESPONDENCE,
            NAMED,
            ("Committee on Appropriations (Senate)",),
            ("Brian Schatz, Ranking Member", "Elizabeth Warren (Senate)"),
        ),
        ("gao-15-341r", CORRESPONDENCE, NOT_READ, (), ()),
        ("gao-26-109183", CONGRESSIONAL_REQUEST, UNREAD, (), ()),
        ("gao-18-472", CONGRESSIONAL_REQUEST, UNREAD, (), ()),
        ("gao-20-16", CONGRESSIONAL_REQUEST, COVER, ("Committee on Transportation and Infrastructure (House)",), ()),
        (
            "gao-21-223r",
            CORRESPONDENCE,
            NAMED,
            ("Committee on Small Business and Entrepreneurship (Senate)", "Committee on Small Business (House)"),
            ("Nydia Velázquez, Chairwoman", "Blaine Luetkemeyer, Ranking Member"),
        ),
        (
            "gao-21-78",
            CONGRESSIONAL_REQUEST,
            NAMED,
            ("Energy and Commerce Committee (House)",),
            ("Frank Pallone, Chairman", "Paul D. Tonko, Chairman", "Rosa L. DeLauro (House)", "Mike Quigley (House)"),
        ),
        (
            "gao-24-107254",
            CONGRESSIONAL_REQUEST,
            NAMED,
            ("Committee on Rules and Administration (Senate)",),
            (
                "Patty Murray, President Pro Tempore of the Senate",
                "Charles E. Schumer, Majority Leader",
                "Mitch McConnell, Minority Leader",
                "Amy Klobuchar, Chairwoman",
                "Deb Fischer, Ranking Member",
            ),
        ),
        (
            "gao-18-371sp",
            CONGRESSIONAL_REQUEST,
            LISTED,
            (
                "Committee on Appropriations (Senate)",
                "Committee on the Budget (Senate)",
                "Committee on Homeland Security and Governmental Affairs (Senate)",
                "Committee on Appropriations (House)",
                "Committee on the Budget (House)",
                "Committee on Oversight and Government Reform (House)",
            ),
            (
                "Richard Shelby, Chairman",
                "Patrick Leahy, Vice Chairman",
                "Mike Enzi, Chairman",
                "Bernie Sanders, Ranking Minority Member",
                "Ron Johnson, Chairman",
                "Claire McCaskill, Ranking Member",
                "Rodney Frelinghuysen, Chairman",
                "Nita M. Lowey, Ranking Member",
                "Steve Womack, Chairman",
                "John Yarmuth, Ranking Member",
                "Trey Gowdy, Chairman",
                "Elijah E. Cummings, Ranking Member",
                "Mark R. Warner (Senate)",
            ),
        ),
        (
            # Patty Murray is addressed twice, for a committee and for a subcommittee of another: one member.
            "gao-20-534",
            CONGRESSIONAL_REQUEST,
            LISTED,
            (
                "Committee on Health, Education, Labor, and Pensions (Senate)",
                "Committee on the Judiciary (Senate)",
                "Committee on Appropriations (Senate)",
                "Committee on Energy and Commerce (House)",
                "Committee on Ways and Means (House)",
                "Committee on Appropriations (House)",
            ),
            (
                "Lamar Alexander, Chairman",
                "Patty Murray, Ranking Member",
                "Lindsey Graham, Chairman",
                "Dianne Feinstein, Ranking Member",
                "Roy Blunt, Chairman",
                "Frank Pallone Jr., Chairman",
                "Greg Walden, Republican Leader",
                "Richard E. Neal, Chairman",
                "Kevin Brady, Republican Leader",
                "Rosa DeLauro, Chairwoman",
                "Tom Cole, Ranking Member",
            ),
        ),
        (
            # The package states "Subcommittee on Social Security (House)"; the block names its committee.
            "gao-22-103815",
            CONGRESSIONAL_REQUEST,
            NAMED,
            ("Committee on Ways and Means (House)",),
            ("John B. Larson, Chairman", "Tom Reed, Ranking Member"),
        ),
        (
            "gao-21-90",
            CONGRESSIONAL_REQUEST,
            NAMED,
            ("Special Committee on Aging (Senate)",),
            ("Susan M. Collins, Chairman", "Robert P. Casey, Jr., Ranking Member"),
        ),
    ],
)
def test_the_front_matter_states_the_type_committees_and_members(name, kind, addressees, committees, members):
    found = read(name)

    assert (found.requester_type, found.addressees) == (kind, addressees)
    assert found.committees == committees
    assert found.members == members
    assert (found.product_id, found.rule) == (name, REPORT_REQUESTERS_RULE)


def test_each_value_keeps_the_statement_it_was_read_from_and_its_page():
    evidence = {item.kind: item for item in read("gao-15-74").evidence}

    assert list(evidence) == ["number", "cover", "letter"]
    assert (evidence["number"].page, evidence["number"].text) == (1, "GAO-15-74")
    assert (
        evidence["cover"].text
        == "Report to the Ranking Member,\nCommittee on Ways and Means,\nHouse of Representatives"
    )
    assert evidence["letter"].page == 6
    assert evidence["letter"].text == (
        "The Honorable Sander Levin\nRanking Member\nCommittee on Ways and Means\nHouse of Representatives"
    )


def test_a_list_keeps_its_heading_and_a_cover_without_a_statement_gives_none():
    listed = {item.kind: item for item in read("gao-23-106042").evidence}
    assert listed["letter"].text == "Congressional Committees"
    assert listed["list"].page == 5
    assert listed["list"].text.startswith("List of Committees\nThe Honorable Jack Reed\nChairman\n")
    assert listed["list"].text.endswith(
        "Subcommittee on Defense\nCommittee on Appropriations\nHouse of Representatives"
    )
    # gao-16-313's cover prints its addressee without "Report to": the letter's head is the statement read.
    assert [item.kind for item in read("gao-16-313").evidence] == ["number", "letter"]


def test_a_testimony_is_read_from_its_cover_and_its_committee_is_not_listed():
    found = read("gao-15-332t")

    assert found.evidence[-1].text == "Testimony Before the Committee on\nVeterans’ Affairs, House of\nRepresentatives"
    assert (found.committees, found.members) == ((), ())


def test_the_comptroller_generals_own_products_are_read_from_the_cover_or_the_letterhead():
    cover = read("gao-17-313sp").evidence[-1]
    assert (cover.kind, cover.text) == ("cover", "By the Comptroller General of the\nUnited States")
    letter = read("gao-20-287pr").evidence[-1]
    assert letter.kind == "letter"
    assert letter.text == (
        "441 G St. N.W.\nWashington, DC 20548\nComptroller General\nof the United States\nApril 28, 2020\n"
        "The Honorable Andrew Wheeler"
    )


def test_a_long_list_prints_a_member_and_the_chamber_on_one_line():
    found = read("gao-26-109087")
    printed = [
        " ".join(line.split())
        for page in pages("gao-26-109087")
        for line in page.split("\n")
        if " ".join(line.split()).startswith("The Honorable ")
    ]

    assert found.addressees == LISTED
    assert found.committees == (
        "Committee on Agriculture, Nutrition, and Forestry (Senate)",
        "Committee on Natural Resources (House)",
    )
    assert len(found.members) == len(printed) == 109
    assert found.members[:3] == (
        "Amy Klobuchar, Ranking Member",
        "Jared Huffman, Ranking Member",
        "Yassamin Ansari (House)",
    )
    assert found.members[-1] == "Nikema Williams (House)"
    # One line wraps inside the chamber's name: "..., Jr., House of" / "Representatives".
    assert "The Honorable Johnny “Johnny O” Olszewski, Jr., House of" in printed
    assert "Johnny “Johnny O” Olszewski, Jr. (House)" in found.members


def test_a_prefix_of_the_pages_reads_and_says_the_list_is_not_in_it():
    whole = pages("gao-23-106042")

    found = read_requesters(whole[:4], product_id="gao-23-106042")

    assert (found.requester_type, found.addressees) == (CONGRESSIONAL_REQUEST, COLLECTIVE)
    assert (found.committees, found.members) == ((), ())


@pytest.mark.parametrize(
    ("name", "reason", "states"),
    [
        ("gao-19-113", "addressee-not-congressional", "'The Honorable Steven T. Mnuchin'"),
        ("gao-21-336", "not-this-report", "['GAO-21-322'], not gao-21-336's"),
        ("gao-26-109300", "no-addressee-read", "no cover statement"),
    ],
)
def test_a_front_matter_that_states_no_addressee_in_congress_refuses(name, reason, states):
    with pytest.raises(GaoReportRequesterError) as refused:
        read(name)

    assert refused.value.reason == reason
    assert reason in REFUSALS
    assert states in str(refused.value)


def test_pages_without_text_refuse():
    with pytest.raises(GaoReportRequesterError) as refused:
        read_requesters(["", " \n "], product_id="gao-15-74")

    assert refused.value.reason == "no-text"


def test_a_cover_addressed_outside_congress_refuses_where_no_letter_head_is_in_the_pages():
    cover_only = pages("gao-19-113")[:1]

    with pytest.raises(GaoReportRequesterError) as refused:
        read_requesters(cover_only, product_id="gao-19-113")

    assert refused.value.reason == "addressee-not-congressional"
    assert "'Report to the Secretary of the Treasury'" in str(refused.value)


def test_the_number_names_the_page_as_a_listing_names_it():
    # Drupal's twin of a page is the same product (gao-16-75sp-0); another number's page is not.
    assert read("gao-15-74", "gao-15-74-0").members == ("Sander Levin, Ranking Member",)
    with pytest.raises(GaoReportRequesterError) as refused:
        read("gao-15-74", "gao-15-741")
    assert refused.value.reason == "not-this-report"


def rewritten(name: str, old: str, new: str) -> list[str]:
    """A fixture's pages with one printed line changed: synthetic, for a spelling seen only in a PDF not kept here."""
    texts = pages(name)
    assert sum(text.count(old) for text in texts) == 1
    return [text.replace(old, new) for text in texts]


def test_spellings_seen_in_reports_not_kept_here_read():
    # Synthetic: gao-15-74's letter head with gao-26-108061's stray bar and gao-26-107939's "Interim Chair".
    barred = rewritten(
        "gao-15-74",
        "Committee on Ways and Means \nHouse of Representatives",
        "Committee on Ways and Means \n|House of Representatives",
    )
    interim = rewritten(
        "gao-15-74", "The Honorable Sander Levin \nRanking Member", "The Honorable Sander Levin \nInterim Chair"
    )

    assert read_requesters(barred, product_id="gao-15-74").committees == ("Committee on Ways and Means (House)",)
    assert read_requesters(interim, product_id="gao-15-74").members == ("Sander Levin, Interim Chair",)


def test_a_line_the_reader_does_not_know_leaves_the_lists_unread_and_no_chamber_is_outside_congress():
    # Synthetic: gao-16-313's head with a line that names no body under its members, and with its chamber line gone.
    unknown = rewritten(
        "gao-16-313",
        "Ranking Member \nSubcommittee on Interior",
        "Ranking Member \nOffice of Something \nSubcommittee on Interior",
    )
    no_chamber = rewritten(
        "gao-16-313",
        "Committee on Appropriations \nHouse of Representatives \nThe Department",
        "Committee on Appropriations \nThe Department",
    )

    unread = read_requesters(unknown, product_id="gao-16-313")
    assert (unread.requester_type, unread.addressees) == (CONGRESSIONAL_REQUEST, UNREAD)
    assert (unread.committees, unread.members) == ((), ())
    assert unread.evidence[-1].text.startswith("The Honorable Ken Calvert\nChairman\n")
    # A run that states no chamber is not taken for Congress's: an agency's head chairs a commission too.
    with pytest.raises(GaoReportRequesterError) as refused:
        read_requesters(no_chamber, product_id="gao-16-313")
    assert refused.value.reason == "addressee-not-congressional"


def test_gaos_address_alone_is_no_letter_head():
    # Synthetic: gao-25-107981 prints the address over its copyright notice; here those lines stand before the letter.
    texts = pages("gao-15-74")
    texts[1] = "441 G St. N.W.\nWashington, DC 20548\nThis is a work of the U.S. government and is not subject to\n"

    found = read_requesters(texts, product_id="gao-15-74")

    assert (found.addressees, found.members) == (NAMED, ("Sander Levin, Ranking Member",))
    # At the very end of the pages given it is no head either, and nothing after it is looked for.
    cover_and_address = [pages("gao-15-74")[0], "441 G St. N.W.\nWashington, DC 20548"]
    assert read_requesters(cover_and_address, product_id="gao-15-74").addressees == COVER


def test_a_cover_alone_gives_its_committee_where_the_name_reads():
    # Only the cover's page given, so no letter: the statement names the committee and no member.
    aging = read_requesters(pages("gao-21-90")[:1], product_id="gao-21-90")
    assert (aging.addressees, aging.committees, aging.members) == (COVER, ("Special Committee on Aging (Senate)",), ())
    # "Committee on Ways and Means, Subcommittee on Social Security, House of Representatives" holds two bodies.
    two = read_requesters(pages("gao-22-103815")[:1], product_id="gao-22-103815")
    assert (two.requester_type, two.addressees, two.committees) == (CONGRESSIONAL_REQUEST, COVER, ())


def test_a_collective_letters_list_is_read_only_under_its_heading():
    # Synthetic: gao-23-106042 with its "List of Committees" heading changed to a line that is none.
    unheaded = rewritten("gao-23-106042", "List of Committees", "Enclosure")

    found = read_requesters(unheaded, product_id="gao-23-106042")

    assert (found.addressees, found.committees, found.members) == (COLLECTIVE, (), ())


def test_a_block_naming_only_a_subcommittee_gives_it_and_a_committee_needs_its_chamber():
    # Synthetic: gao-16-313's head without its committee line; gao-23-106042's list with one chamber line gone.
    alone = rewritten(
        "gao-16-313", "and Related Agencies \nCommittee on Appropriations \nHouse", "and Related Agencies \nHouse"
    )
    no_chamber = rewritten(
        "gao-23-106042",
        "Committee on Armed Services \nUnited States Senate \n \nThe Honorable Jon Tester",
        "Committee on Armed Services \n \nThe Honorable Jon Tester",
    )

    assert read_requesters(alone, product_id="gao-16-313").committees == (
        "Subcommittee on Interior, Environment, and Related Agencies (House)",
    )
    assert read_requesters(no_chamber, product_id="gao-23-106042").addressees == UNREAD


def test_the_reader_never_gives_the_packages_statutory_mandate():
    # gao-26-107779 and gao-18-371sp are "Report to Congressional Addressees"; the package calls both statutory_mandate.
    assert "statutory_mandate" not in REQUESTER_TYPES
    assert read("gao-18-371sp").evidence[1].text == "Report to Congressional Addressees"
    assert read("gao-18-371sp").requester_type == read("gao-26-107779").requester_type == CONGRESSIONAL_REQUEST


def test_a_pdfs_bytes_read_through_its_own_text_layer():
    pytest.importorskip("pymupdf")
    body = (FIXTURES / "gao-26-108544.pdf").read_bytes()

    found = read_pdf_requesters(body, product_id="gao-26-108544")

    assert (found.requester_type, found.addressees) == (CONGRESSIONAL_REQUEST, NAMED)
    assert found.committees == ("Committee on Rules and Administration (Senate)",)
    assert found.members == ("Mitch McConnell, Chair", "Alex Padilla, Ranking Member")
    assert [(item.kind, item.page) for item in found.evidence] == [("number", 1), ("letter", 1)]


@pytest.mark.parametrize(
    "raw_product_id",
    [
        "gao-23-106156",
        "GAO-23-106156",
        "  gao-23-106156  ",
        "/products/gao-23-106156",
        "/products/GAO-23-106156/",
        "products/gao-23-106156",
        "https://www.gao.gov/products/gao-23-106156",
        "https://www.gao.gov/products/GAO-23-106156",
        "https://files.gao.gov/reports/GAO-23-106156/index.html",
        "/assets/gao-23-106156.pdf",
        "/assets/gao-23-106156.pdf#page=2",
        "/products/gao-23-106156?utm_source=congress",
        "GAO-23-106156.pdf",
        "gao-23-106156.pdf#page=1",
    ],
)
def test_lowercase_uppercase_and_url_slug_product_ids_normalize_cleanly(raw_product_id: str) -> None:
    from spicy_docs.sources.gao.report_requesters import normalize_gao_product_id

    assert normalize_gao_product_id(raw_product_id) == "gao-23-106156"
    sample_pages = [
        "GAO-23-106156\nReport to Congressional Requesters\nUnited States Government Accountability Office",
        (
            "441 G St. N.W.\nWashington, DC 20548\nSeptember 12, 2023\n"
            "The Honorable Ron Wyden\nChair\nCommittee on Finance\nUnited States Senate"
        ),
    ]
    found = read_requesters(sample_pages, product_id=raw_product_id)
    assert found.product_id == "gao-23-106156"
    assert found.requester_type == CONGRESSIONAL_REQUEST
    assert found.committees == ("Committee on Finance (Senate)",)
    assert found.members == ("Ron Wyden, Chair",)


def test_lowercase_printed_cover_number_matches_even_when_letter_cites_uppercase_prior_report() -> None:
    sample_pages = [
        "gao-23-106156\nReport to Congressional Requesters",
        (
            "441 G St. N.W.\nWashington, DC 20548\nSeptember 12, 2023\n"
            "The Honorable Ron Wyden\nChair\nCommittee on Finance\nUnited States Senate\n\n"
            "As we previously reported in GAO-22-105000, oversight continues."
        ),
    ]
    found = read_requesters(sample_pages, product_id="gao-23-106156")
    assert found.product_id == "gao-23-106156"
    assert found.members == ("Ron Wyden, Chair",)


@pytest.mark.parametrize(
    "bad_product_id",
    [
        "",
        "   ",
        "../gao-23-106156",
        "https://evil.example.com/products/gao-23-106156",
        "https://www.gao.gov/",
        "not a product id",
    ],
)
def test_invalid_or_traversal_product_ids_still_raise(bad_product_id: str) -> None:
    from spicy_docs.sources.gao.native import GaoProductSourceError

    with pytest.raises(GaoProductSourceError):
        read_requesters(["GAO-23-106156\nReport to Congressional Requesters"], product_id=bad_product_id)
