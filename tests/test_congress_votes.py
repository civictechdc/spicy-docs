"""House Clerk and Senate LIS roll-call vote XML: shape, identity proof, crosswalk and mocked acquisition.

``tests/fixtures/congress_votes/README.md`` documents where the two pinned
vote bodies came from. Minimal synthetic bodies below isolate one field or one
refusal at a time; the pinned fixtures prove the real publisher shapes,
including every field BillTrax's ``roll-call-votes.ts``/``sync-roll-call-votes.ts``
discarded (party totals, ``legis-num``, ``vote-type``, ``action-time``, the
Senate's long-form text fields, ``tie_breaker``, and every member's own
crosswalked bioguide -- BillTrax's ``upsertMemberVote`` was written but never
called, so no member-level vote ever reached its database).
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.congress import votes
from spicy_docs.sources.congress.votes import (
    CLERK_URL_RE,
    CLERK_VACATED,
    DEFAULT_MAX_BYTES,
    DEFAULT_MENU_MAX_BYTES,
    FIRST_NAME_ID_CONGRESS,
    MAX_VOTE_BYTES,
    SENATE_URL_RE,
    ClerkRollNotServedError,
    ClerkVoteIndex,
    RollCallVote,
    SenateVoteMenu,
    SenateVoteMenuEntry,
    VoteAcquirer,
    VoteBudget,
    VoteIdentityError,
    VoteLocator,
    VoteMenuIdentityError,
    VoteRefusedError,
    VoteSourceError,
    VoteUnavailableError,
    clerk_url,
    locator_from_index_entry,
    locator_from_menu_entry,
    locator_from_recorded_vote_url,
    normalize_vote,
    parse_clerk_vote,
    parse_senate_vote,
    parse_senate_vote_menu,
    senate_url,
    senate_vote_menu_url,
)
from spicy_docs.sources.legislators import parse_legislators
from spicy_docs.transport import retry
from spicy_docs.transport.credentials import CredentialRefusedError

FIXTURES = Path(__file__).parent / "fixtures" / "congress_votes"
CLERK_FIXTURE = (FIXTURES / "clerk-roll240.xml").read_bytes()
SENATE_FIXTURE = (FIXTURES / "senate-vote-119-1-00001.xml").read_bytes()
SENATE_MENU_FIXTURE = (FIXTURES / "senate-vote-menu-119-1.xml").read_bytes()
#: The Clerk's answer for a roll it does not serve, as captured for roll315.xml of 2026 (README provenance).
CLERK_NOT_SERVED_FIXTURE = (FIXTURES / "clerk-2026-roll315-not-served.xml").read_bytes()
#: A synthetic ``<xml>`` envelope naming no roll file: an outage or reworded page, never proof of absence (README).
CLERK_UNNAMED_ENVELOPE_FIXTURE = (FIXTURES / "clerk-unnamed-envelope.xml").read_bytes()

LEGISLATORS_FIXTURE = Path(__file__).parent / "fixtures" / "legislators" / "legislators-current-excerpt.json"
CURRENT_LEGISLATORS = parse_legislators(LEGISLATORS_FIXTURE.read_bytes(), max_bytes=DEFAULT_MAX_BYTES)

CLERK_LOCATOR = VoteLocator("house", 119, 1, 240)
SENATE_LOCATOR = VoteLocator("senate", 119, 1, 1)

CLERK_MINIMAL = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<!DOCTYPE rollcall-vote PUBLIC "-//US Congress//DTDs/vote v1.0 20031119 //EN" "../vote.dtd">'
    b"<rollcall-vote><vote-metadata>"
    b"<majority>R</majority><congress>119</congress><session>1st</session>"
    b"<chamber>U.S. House of Representatives</chamber><rollcall-num>1</rollcall-num>"
    b"<legis-num>H R 1</legis-num><vote-question>On Passage</vote-question>"
    b"<vote-type>YEA-AND-NAY</vote-type><vote-result>Passed</vote-result>"
    b'<action-date>3-Jan-2025</action-date><action-time time-etz="12:00">12:00 PM</action-time>'
    b"<vote-desc>Test Act</vote-desc>"
    b"<vote-totals>"
    b"<totals-by-party><party>Republican</party><yea-total>1</yea-total><nay-total>0</nay-total>"
    b"<present-total>0</present-total><not-voting-total>0</not-voting-total></totals-by-party>"
    b"<totals-by-vote><total-stub>Totals</total-stub><yea-total>1</yea-total><nay-total>0</nay-total>"
    b"<present-total>0</present-total><not-voting-total>0</not-voting-total></totals-by-vote>"
    b"</vote-totals>"
    b"</vote-metadata><vote-data>"
    b'<recorded-vote><legislator name-id="A000001" sort-field="Test" unaccented-name="Test" party="R" '
    b'state="TX" role="legislator">Test</legislator><vote>Yea</vote></recorded-vote>'
    b"</vote-data></rollcall-vote>"
)

SENATE_MINIMAL = (
    b'<?xml version="1.0" encoding="UTF-8"?><roll_call_vote>'
    b"<congress>119</congress><session>1</session><congress_year>2025</congress_year>"
    b"<vote_number>1</vote_number><vote_date>January 3, 2025,  12:00 PM</vote_date>"
    b"<modify_date>January 4, 2025,  12:00 PM</modify_date>"
    b"<vote_question_text>On Passage</vote_question_text>"
    b"<vote_document_text>A bill.</vote_document_text>"
    b"<vote_result_text>Passed (1-0)</vote_result_text>"
    b"<question>On Passage</question><vote_title>Test Vote</vote_title>"
    b"<majority_requirement>1/2</majority_requirement><vote_result>Passed</vote_result>"
    b"<count><yeas>1</yeas><nays>0</nays><present/><absent>0</absent></count>"
    b"<tie_breaker><by_whom/><tie_breaker_vote/></tie_breaker>"
    b"<members><member><member_full>Test (R-TX)</member_full><last_name>Test</last_name>"
    b"<first_name>Tex</first_name><party>R</party><state>TX</state><vote_cast>Yea</vote_cast>"
    b"<lis_member_id>S001</lis_member_id></member></members>"
    b"</roll_call_vote>"
)

SENATE_MENU_MINIMAL = (
    b'<?xml version="1.0" encoding="UTF-8"?><vote_summary>'
    b"<congress>119</congress><session>1</session><congress_year>2025</congress_year>"
    b"<votes><vote><vote_number>1</vote_number><vote_date>09-Jan</vote_date>"
    b"<issue>S. 5</issue><question>On Cloture on the Motion to Proceed</question>"
    b"<result>Agreed to</result><vote_tally><yeas>84</yeas><nays>9</nays></vote_tally>"
    b"<title>Motion to Invoke Cloture: Motion to Proceed to S. 5</title></vote></votes>"
    b"</vote_summary>"
)

MINIMAL_LOCATOR = VoteLocator("house", 119, 1, 1)
MINIMAL_SENATE_LOCATOR = VoteLocator("senate", 119, 1, 1)


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    """Remove retry backoff waits."""
    monkeypatch.setattr(retry.random, "uniform", lambda *_: 0)


# --- vote value normalization: every spelled value the fixtures contain, plus the wider vocabulary ---------


def test_the_fixtures_only_ever_spell_yea_nay_and_not_voting():
    """Both fixtures only ever spell the three canonical vote values."""
    clerk_values = {member.vote for member in parse_clerk_vote(CLERK_FIXTURE, CLERK_LOCATOR).member_votes}
    senate_values = {member.vote for member in parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR).member_votes}
    assert clerk_values == {"Yea", "Nay", "Not Voting"}
    assert senate_values == {"Yea", "Nay", "Not Voting"}


@pytest.mark.parametrize(
    "spelled,expected",
    [
        ("Yea", "yea"),
        ("yea", "yea"),
        ("Aye", "yea"),
        ("Nay", "nay"),
        ("No", "nay"),
        ("Present", "present"),
        ("Not Voting", "not_voting"),
        ("not   voting", "not_voting"),  # collapsed whitespace, still recognized
        ("Guilty", "yea"),
        ("Not Guilty", "nay"),
        ("Present, Giving Live Pair", "present"),
    ],
)
def test_normalize_vote_covers_the_full_clerk_and_senate_vocabulary(spelled, expected):
    """Every Clerk and Senate vote spelling normalizes to its canonical value."""
    assert normalize_vote(spelled) == expected


@pytest.mark.parametrize(
    "fixture,counted",
    [
        # An impeachment verdict: Guilty is counted in yeas, Not Guilty in nays.
        ("senate-vote-117-1-00059.xml", {"yeas": 57, "nays": 43, "present": 0, "absent": 0}),
        # A present senator's live pair is counted in present.
        ("senate-vote-108-2-00213.xml", {"yeas": 52, "nays": 44, "present": 1, "absent": 3}),
    ],
)
def test_the_senates_rarer_spellings_fold_where_its_own_count_counts_them(fixture, counted):
    """Each member's normalized position reconciles with the file's own ``<count>`` block."""
    congress, session, roll = (int(part) for part in fixture.removesuffix(".xml").split("-")[2:])
    vote = parse_senate_vote((FIXTURES / fixture).read_bytes(), VoteLocator("senate", congress, session, roll))
    assert dict(vote.tallies) == counted
    folded = Counter(member.vote_normalized for member in vote.member_votes)
    bucket = {"yeas": "yea", "nays": "nay", "present": "present", "absent": "not_voting"}
    assert {name: folded[bucket[name]] for name in counted} == counted


def test_normalize_vote_refuses_an_unrecognized_spelling():
    """An unrecognized vote spelling is refused."""
    with pytest.raises(VoteSourceError, match="unrecognized"):
        normalize_vote("Abstain")


# --- parsing the pinned Clerk fixture: nothing the file states is dropped -----------------------------------


def test_clerk_fixture_matches_the_measured_2026_09_18_shape():
    """The Clerk fixture matches the measured shape: identity, question, tallies, 430 member votes and party totals
    that sum to the tallies.
    """
    vote = parse_clerk_vote(CLERK_FIXTURE, CLERK_LOCATOR)
    assert vote.publisher == "clerk" and vote.chamber == "house"
    assert (vote.congress, vote.session, vote.roll_number) == (119, 1, 240)
    assert vote.source_url == "https://clerk.house.gov/evs/2025/roll240.xml"
    assert vote.majority == "R"
    assert vote.session_raw == "1st"
    assert vote.chamber_raw == "U.S. House of Representatives"
    assert vote.legis_num == "H R 3424"
    assert vote.question == "On Motion to Suspend the Rules and Pass"
    assert vote.vote_type == "2/3 YEA-AND-NAY"
    assert vote.result == "Passed"
    assert vote.date == "8-Sep-2025"
    assert vote.action_time == "6:56 PM" and vote.action_time_etz == "18:56"
    assert vote.vote_desc == "SPACE Act"
    assert dict(vote.tallies) == {"yea-total": 397, "nay-total": 1, "present-total": 0, "not-voting-total": 32}
    assert len(vote.member_votes) == 430
    parties = {party.party: dict(party.counts) for party in vote.party_totals}
    assert parties == {
        "Republican": {"yea-total": 202, "nay-total": 0, "present-total": 0, "not-voting-total": 16},
        "Democratic": {"yea-total": 195, "nay-total": 1, "present-total": 0, "not-voting-total": 16},
        "Independent": {"yea-total": 0, "nay-total": 0, "present-total": 0, "not-voting-total": 0},
    }
    # every totals-by-vote count equals the sum of the per-party rows
    for field in ("yea-total", "nay-total", "present-total", "not-voting-total"):
        assert sum(party.counts[field] for party in vote.party_totals) == vote.tallies[field]
    # Senate-only fields stay unset on a Clerk record
    assert vote.congress_year is None and vote.tie_breaker is None and vote.vote_title is None


def test_a_file_naming_its_body_in_committee_publishes_which_element():
    """From 2007 on the Clerk names the voting body in <committee>, not <chamber>, on 3,830 files, amendment votes and
    motions in committee; the text is the same and the Clerk calls none a Committee of the Whole vote, so the element
    is what roll_call_votes.clerk_body_element publishes. Reduced fixture: 118th 1-37, eight of its 440 members
    (tests/fixtures/congress_votes/README.md)."""
    from spicy_docs.schemas import ROLL_CALL_VOTES
    from spicy_docs.schemas.congress_activity_tables import shape_roll_call_vote

    body = (FIXTURES / "clerk-2023-roll037-committee.excerpt.xml").read_bytes()
    vote = parse_clerk_vote(body, VoteLocator("house", 118, 1, 37))
    assert (vote.chamber_raw, vote.committee_raw) == (None, "U.S. House of Representatives")
    assert [m.state for m in vote.member_votes].count("XX") == 6
    committee = ROLL_CALL_VOTES.checked(shape_roll_call_vote(vote, tally=vote.tallies, member_vote_count=8))
    chamber = parse_clerk_vote(CLERK_FIXTURE, CLERK_LOCATOR)
    assert (chamber.chamber_raw, chamber.committee_raw) == ("U.S. House of Representatives", None)
    plain = shape_roll_call_vote(chamber, tally=chamber.tallies, member_vote_count=len(chamber.member_votes))
    senate = parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR)
    other = shape_roll_call_vote(senate, tally=senate.tallies, member_vote_count=len(senate.member_votes))
    assert (committee["clerk_body_element"], plain["clerk_body_element"], other["clerk_body_element"]) == (
        "committee",
        "chamber",
        None,
    )


def test_a_file_from_before_2003_states_no_name_id_and_keys_its_members_by_name():
    """No Clerk file before 2003 carries a legislator name-id; such a file reads, each member keyed ``name:`` plus the
    Clerk's name, which must be unique. A file mixing the two forms refuses. Reduced fixture: 101st 2-1, three of 430."""
    from spicy_docs.schemas import MEMBER_VOTES
    from spicy_docs.schemas.congress_activity_tables import shape_member_vote

    body = (FIXTURES / "clerk-1990-roll001-no-name-id.excerpt.xml").read_bytes()
    vote = parse_clerk_vote(body, VoteLocator("house", 101, 2, 1))
    first_member = vote.member_votes[0]
    assert (first_member.bioguide_id, first_member.name, first_member.state) == (None, "Ackerman", "NY")
    rows = [MEMBER_VOTES.checked(shape_member_vote(m, vote=vote)) for m in vote.member_votes]
    assert [row["member_key"] for row in rows] == ["name:Ackerman", "name:Akaka", "name:Alexander"]
    assert all(row["bioguide_id"] is None for row in rows)
    first = body.index(b"<recorded-vote>")
    mixed = body.replace(b"<legislator ", b'<legislator name-id="A000022" ', 1)
    with pytest.raises(VoteSourceError, match="some legislators and not others"):
        parse_clerk_vote(mixed, VoteLocator("house", 101, 2, 1))
    item = body[first : body.index(b"</recorded-vote>", first) + len(b"</recorded-vote>")]
    with pytest.raises(VoteSourceError, match="names one member twice"):
        parse_clerk_vote(body.replace(item, item + item, 1), VoteLocator("house", 101, 2, 1))


def test_a_file_from_2003_on_names_every_legislator_by_bioguide_id_once():
    """Every Clerk file from the 108th Congress (2003) on carries a name-id for each legislator, so one without them
    refuses rather than reading its members by name, and one naming a bioguide id twice refuses even under two
    names. Synthetic edits of the reduced 118th 1-37 fixture."""
    import re

    body = (FIXTURES / "clerk-2023-roll037-committee.excerpt.xml").read_bytes()
    locator = VoteLocator("house", 118, 1, 37)
    with pytest.raises(VoteSourceError, match="states no name-id, which every file from the 108th on does"):
        parse_clerk_vote(re.sub(rb' name-id="[^"]*"', b"", body), locator)
    # The boundary itself: the 1990 file, which states no name-id, read as the 107th's reads and as the 108th's refuses.
    assert FIRST_NAME_ID_CONGRESS == 108
    early = (FIXTURES / "clerk-1990-roll001-no-name-id.excerpt.xml").read_bytes()
    assert early.count(b"<congress>101</congress>") == 1
    for congress, reads in ((107, True), (108, False)):
        renumbered = early.replace(b"<congress>101</congress>", f"<congress>{congress}</congress>".encode())
        if reads:
            assert (
                parse_clerk_vote(renumbered, VoteLocator("house", congress, 2, 1)).member_votes[0].bioguide_id is None
            )
        else:
            with pytest.raises(VoteSourceError, match="states no name-id"):
                parse_clerk_vote(renumbered, VoteLocator("house", congress, 2, 1))
    first, second = re.findall(rb'name-id="([^"]+)"', body)[:2]
    with pytest.raises(VoteSourceError, match="names one member twice"):
        parse_clerk_vote(body.replace(b'name-id="' + second + b'"', b'name-id="' + first + b'"', 1), locator)


def test_a_vote_vacated_by_unanimous_consent_is_a_roll_call_with_no_member_rows():
    """Five Clerk files of 2011-2016 list no recorded vote: the House vacated each by unanimous consent before any
    position was recorded, and the file says so in vote-desc, with zero totals. Each is a roll_call_votes row stating
    the Clerk's words, and has no member rows. Any other file listing none still refuses. Whole file: 114th 1-300."""
    from spicy_docs.schemas import ROLL_CALL_VOTES
    from spicy_docs.schemas.congress_activity_tables import shape_roll_call_vote

    body = (FIXTURES / "clerk-2015-roll300-vacated.xml").read_bytes()
    locator = VoteLocator("house", 114, 1, 300)
    vote = parse_clerk_vote(body, locator)
    assert vote.member_votes == () and set(vote.tallies.values()) == {0}
    assert vote.vote_desc == "This vote was vacated by unanimous consent on 4-Jun-2015."
    row = ROLL_CALL_VOTES.checked(shape_roll_call_vote(vote, tally=vote.tallies, member_vote_count=0))
    assert (row["vote_desc"], row["member_vote_count"], row["yea"], row["vote_day"]) == (
        "This vote was vacated by unanimous consent on 4-Jun-2015.",
        "0",
        "0",
        "2015-06-04",
    )
    assert shape_roll_call_vote(parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR))["vote_desc"] is None
    # A Clerk file with an empty <vote-desc> states it empty, not unread (the 1990 file's, and 118th 1-37's).
    for name, locator_ in (
        ("clerk-1990-roll001-no-name-id.excerpt.xml", VoteLocator("house", 101, 2, 1)),
        ("clerk-2023-roll037-committee.excerpt.xml", VoteLocator("house", 118, 1, 37)),
    ):
        stated = (FIXTURES / name).read_bytes()
        assert b"<vote-desc></vote-desc>" in stated
        assert shape_roll_call_vote(parse_clerk_vote(stated, locator_))["vote_desc"] == ""
    stub = b"<total-stub>Totals</total-stub>\r\n<yea-total>"
    counted = body.replace(stub + b"0", stub + b"1", 1)
    unstated = body.replace(b"vacated by unanimous consent", b"postponed", 1)
    # The Clerk's whole phrase, not the word: a vote "vacated" some other way is unmeasured and refuses.
    assert CLERK_VACATED == "vacated by unanimous consent"
    otherwise = body.replace(b"vacated by unanimous consent", b"vacated", 1)
    for other in (counted, unstated, otherwise):
        assert other != body
        with pytest.raises(VoteSourceError, match="lists no recorded votes"):
            parse_clerk_vote(other, locator)


def test_the_clerk_xx_state_is_kept_and_the_contract_says_what_it_marks():
    """The Clerk writes XX for the delegates and the Resident Commissioner on the roll calls they voted in (2,169 of
    22,512 of 1990-2026, receipt ``fork-execution-2026-09-21/cbo-112-113/clerk-all/body-element.json``); the reader
    keeps it verbatim. Synthetic edit: Adams's ``NC`` in the pinned 119th file becomes ``XX``."""
    from spicy_docs.schemas import MEMBER_VOTES

    stated = b'<legislator name-id="A000370" sort-field="Adams" unaccented-name="Adams" party="D" state="NC"'
    assert CLERK_FIXTURE.count(stated) == 1
    vote = parse_clerk_vote(CLERK_FIXTURE.replace(stated, stated.replace(b'"NC"', b'"XX"')), CLERK_LOCATOR)
    assert {member.bioguide_id: member.state for member in vote.member_votes}["A000370"] == "XX"
    description = MEMBER_VOTES.descriptions["state"]
    assert "`XX` is the Clerk's marking for the non-voting delegates and the Resident Commissioner" in description
    assert "2,169 of the Clerk's 22,512 of 1990-2026" in description and "Committee of the Whole" not in description


def test_clerk_fixture_members_carry_every_legislator_attribute():
    """Clerk members carry every legislator attribute, with a null LIS id and normalized vote counts that sum to the
    tallies.
    """
    vote = parse_clerk_vote(CLERK_FIXTURE, CLERK_LOCATOR)
    by_bioguide = {member.bioguide_id: member for member in vote.member_votes}
    adams = by_bioguide["A000370"]
    assert adams.name == "Adams" and adams.sort_field == "Adams" and adams.unaccented_name == "Adams"
    assert adams.party == "D" and adams.state == "NC" and adams.role == "legislator"
    assert adams.vote == "Yea" and adams.vote_normalized == "yea"
    assert adams.lis_id is None  # the Clerk file carries no LIS id at all

    amodei = by_bioguide["A000369"]
    assert amodei.name == "Amodei (NV)" and amodei.sort_field == "Amodei (NV)"  # a disambiguated display name

    zinke = by_bioguide["Z000018"]
    assert zinke.vote == "Not Voting" and zinke.vote_normalized == "not_voting"

    yeas = sum(1 for m in vote.member_votes if m.vote_normalized == "yea")
    nays = sum(1 for m in vote.member_votes if m.vote_normalized == "nay")
    not_voting = sum(1 for m in vote.member_votes if m.vote_normalized == "not_voting")
    assert (yeas, nays, not_voting) == (397, 1, 32)


# --- parsing the pinned Senate fixture: nothing the file states is dropped -----------------------------------


def test_senate_fixture_matches_the_measured_2026_09_18_shape():
    """The Senate fixture matches the measured shape: identity, text fields, tallies, 99 members and unset Clerk-only
    fields.
    """
    vote = parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR)
    assert vote.publisher == "senate-lis" and vote.chamber == "senate"
    assert (vote.congress, vote.session, vote.roll_number) == (119, 1, 1)
    assert vote.source_url == "https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00001.xml"
    assert vote.congress_year == 2025
    assert vote.date == "January 9, 2025,  02:54 PM"
    assert vote.modify_date == "January 10, 2025,  02:57 PM"
    assert vote.vote_question_text == "On Cloture on the Motion to Proceed S. 5"
    assert vote.vote_document_text.startswith("A bill to require the Secretary")
    assert vote.vote_result_text == "Cloture on the Motion to Proceed Agreed to (84-9, 3/5 majority required)"
    assert vote.question == "On Cloture on the Motion to Proceed"
    assert vote.vote_title == "Motion to Invoke Cloture: Motion to Proceed to S. 5"
    assert vote.majority_requirement == "3/5"
    assert vote.result == "Cloture on the Motion to Proceed Agreed to"
    assert dict(vote.tallies) == {"yeas": 84, "nays": 9, "present": 0, "absent": 6}
    assert len(vote.member_votes) == 99
    # Clerk-only fields stay unset on a Senate record
    assert vote.majority is None and vote.legis_num is None and vote.party_totals == ()


def test_senate_fixture_tie_breaker_is_present_but_empty_when_the_vote_was_not_tied():
    """An empty tie-breaker element reads as present with both fields None."""
    vote = parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR)
    assert vote.tie_breaker is not None
    assert vote.tie_breaker.by_whom is None and vote.tie_breaker.tie_breaker_vote is None


def test_senate_fixture_document_and_amendment_are_kept():
    """Senate document and amendment blocks are kept, including an empty short title and unset amendment fields;
    Clerk records carry neither block.
    """
    vote = parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR)
    assert vote.document is not None
    assert vote.document.congress == 119
    assert vote.document.type == "S."
    assert vote.document.number == "5"
    assert vote.document.name == "S. 5"
    assert vote.document.title.startswith("A bill to require the Secretary")
    assert vote.document.short_title is None  # <document_short_title/> is present but empty

    assert vote.amendment is not None
    assert vote.amendment.purpose == "No Statement of Purpose on File."
    # this vote carried no amendment, so every other amendment field is empty
    assert vote.amendment.number is None
    assert vote.amendment.to_amendment_number is None
    assert vote.amendment.to_amendment_to_amendment_number is None
    assert vote.amendment.to_document_number is None
    assert vote.amendment.to_document_short_title is None

    # Clerk records never carry either block
    clerk = parse_clerk_vote(CLERK_FIXTURE, CLERK_LOCATOR)
    assert clerk.document is None and clerk.amendment is None


def test_senate_fixture_members_carry_every_field_and_the_vote_totals_sum():
    """Senate members carry every field and their normalized votes sum to the tallies, whose absent bucket is the
    not-voting count.
    """
    vote = parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR)
    by_lis = {member.lis_id: member for member in vote.member_votes}
    alsobrooks = by_lis["S428"]
    assert alsobrooks.member_full == "Alsobrooks (D-MD)"
    assert alsobrooks.first_name == "Angela" and alsobrooks.last_name == "Alsobrooks"
    assert alsobrooks.party == "D" and alsobrooks.state == "MD"
    assert alsobrooks.vote == "Yea" and alsobrooks.vote_normalized == "yea"
    assert alsobrooks.name == "Alsobrooks (D-MD)"  # the shared "name" field mirrors member_full
    assert alsobrooks.bioguide_id is None  # not in the small legislators excerpt used elsewhere in this file

    yeas = sum(1 for m in vote.member_votes if m.vote_normalized == "yea")
    nays = sum(1 for m in vote.member_votes if m.vote_normalized == "nay")
    not_voting = sum(1 for m in vote.member_votes if m.vote_normalized == "not_voting")
    assert (yeas, nays, not_voting) == (84, 9, 6)
    assert not_voting == vote.tallies["absent"]  # the Senate calls its "not voting" bucket "absent"


# --- the LIS crosswalk, resolved through the existing legislators fixture -------------------------------------


def test_the_lis_crosswalk_resolves_senate_members_sharing_the_legislators_excerpt():
    """The LIS crosswalk resolves members present in the shared legislators excerpt and leaves absent ones None."""
    vote = parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR, CURRENT_LEGISLATORS)
    by_lis = {member.lis_id: member for member in vote.member_votes}
    # Cantwell, Sanders and Warner are all in both the 119th Congress vote and
    # tests/fixtures/legislators/legislators-current-excerpt.json (reused, not duplicated).
    assert by_lis["S275"].bioguide_id == "C000127"  # Cantwell
    assert by_lis["S313"].bioguide_id == "S000033"  # Sanders
    assert by_lis["S327"].bioguide_id == "W000805"  # Warner
    # A voter whose LIS id the small excerpt does not carry resolves to None, not a refusal.
    assert by_lis["S428"].bioguide_id is None


def test_no_crosswalk_leaves_every_bioguide_id_unset():
    """Without a crosswalk every bioguide id stays None."""
    vote = parse_senate_vote(SENATE_FIXTURE, SENATE_LOCATOR, crosswalk=None)
    assert all(member.bioguide_id is None for member in vote.member_votes)


# --- identity proof: the parsed congress/session/roll number must equal the locator's ----------------------


def test_clerk_identity_refusal_on_a_mismatched_locator():
    """A Clerk identity mismatching its locator is refused with both sides carried."""
    wrong = VoteLocator("house", 119, 1, 999)
    with pytest.raises(VoteIdentityError) as raised:
        parse_clerk_vote(CLERK_FIXTURE, wrong)
    assert raised.value.locator == wrong
    assert raised.value.parsed == (119, 1, 240)


def test_senate_identity_refusal_on_a_mismatched_locator():
    """A Senate identity mismatching its locator is refused with both sides carried."""
    wrong = VoteLocator("senate", 119, 2, 1)
    with pytest.raises(VoteIdentityError) as raised:
        parse_senate_vote(SENATE_FIXTURE, wrong)
    assert raised.value.locator == wrong
    assert raised.value.parsed == (119, 1, 1)


def test_parse_clerk_vote_refuses_a_senate_locator_and_vice_versa():
    """Each parser refuses the other chamber's locator."""
    with pytest.raises(VoteSourceError, match="'house' locator"):
        parse_clerk_vote(CLERK_FIXTURE, SENATE_LOCATOR)
    with pytest.raises(VoteSourceError, match="'senate' locator"):
        parse_senate_vote(SENATE_FIXTURE, CLERK_LOCATOR)


# --- locator round trip from measured recordedVotes urls -----------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://clerk.house.gov/evs/2025/roll240.xml",  # this fixture's own url
        "https://clerk.house.gov/evs/2025/roll190.xml",  # data map "bill->clerk-xml" edge, legis-num 'H R 1'
        "https://clerk.house.gov/evs/2025/roll050.xml",  # a real sub-100 roll (billtrax-raw-data sidecar), zero-padded
    ],
)
def test_clerk_locator_round_trips_from_a_measured_recorded_vote_url(url):
    """A measured Clerk recorded-vote URL round-trips to its locator and back."""
    locator = locator_from_recorded_vote_url(url)
    assert locator.chamber == "house" and locator.congress == 119 and locator.session == 1
    assert clerk_url(locator) == url == locator.url()


@pytest.mark.parametrize(
    "url",
    [
        "https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00001.xml",  # this fixture
        "https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00372.xml",  # data map edge
    ],
)
def test_senate_locator_round_trips_from_a_measured_recorded_vote_url(url):
    """A measured Senate recorded-vote URL round-trips to its locator and back."""
    locator = locator_from_recorded_vote_url(url)
    assert locator.chamber == "senate" and locator.congress == 119 and locator.session == 1
    assert senate_url(locator) == url == locator.url()


def test_locator_from_url_refuses_an_unrecognized_shape():
    """An unrecognized URL shape is refused."""
    with pytest.raises(VoteSourceError, match="not a recognized"):
        locator_from_recorded_vote_url("https://example.com/vote.xml")


def test_clerk_url_refuses_a_congress_before_the_fixed_session_calendar():
    """A Clerk congress predating the fixed session calendar is refused."""
    with pytest.raises(VoteSourceError, match="predates the fixed session calendar"):
        clerk_url(VoteLocator("house", 50, 1, 1))


def test_senate_url_refuses_a_congress_before_the_lis_archive_floor():
    """Measured 2026-09-19: vote_menu_101_1.xml serves real content; 100 and 099 both redirect to
    roll-call-vote-not-available.htm. Below this floor every real congress is two digits, so a build
    that reached the interpolation would silently break the 3-digit `SENATE_URL_RE` round trip; refusing
    first means `senate_url` never has to zero-pad a congress it has no evidence the publisher folds."""
    with pytest.raises(VoteSourceError, match="predates the Senate LIS archive"):
        senate_url(VoteLocator("senate", 99, 1, 1))


def test_locator_from_url_refuses_a_senate_url_predating_the_archive_floor():
    """A Senate URL predating the LIS archive floor is refused."""
    with pytest.raises(VoteSourceError, match="predates the LIS archive"):
        locator_from_recorded_vote_url(
            "https://www.senate.gov/legislative/LIS/roll_call_votes/vote0991/vote_099_1_00001.xml"
        )


def test_clerk_url_and_senate_url_each_require_their_own_chamber():
    """Each URL builder refuses the other chamber's locator."""
    with pytest.raises(VoteSourceError, match="'house' locator"):
        clerk_url(SENATE_LOCATOR)
    with pytest.raises(VoteSourceError, match="'senate' locator"):
        senate_url(CLERK_LOCATOR)


# --- VoteLocator shape ------------------------------------------------------------------------------------


def test_vote_locator_is_frozen_and_matches_congress_gov_url_grammars():
    """The locator is frozen and its URLs match the Congress.gov grammars."""
    with pytest.raises(AttributeError):
        CLERK_LOCATOR.congress = 118  # type: ignore[misc]
    assert CLERK_URL_RE.match(CLERK_LOCATOR.url())
    assert SENATE_URL_RE.match(SENATE_LOCATOR.url())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"chamber": "senate2"},
        {"congress": -1},
        {"session": True},
        {"roll_number": "240"},
    ],
)
def test_vote_locator_validates_its_fields(kwargs):
    """Invalid locator fields are refused."""
    base = {"chamber": "house", "congress": 119, "session": 1, "roll_number": 240}
    with pytest.raises(VoteSourceError):
        VoteLocator(**{**base, **kwargs})


def test_vote_locator_as_vote_key_matches_vote_matching():
    """as_vote_key equals the VoteKey vote matching uses."""
    from spicy_docs.interpretation.vote_matching import VoteKey

    assert CLERK_LOCATOR.as_vote_key() == VoteKey(congress=119, chamber="house", session=1, roll_number=240)


# --- malformed bodies: a handful of shape refusals, one field at a time ---------------------------------------


@pytest.mark.parametrize(
    "body,message",
    [
        (b"<not-a-vote/>", "root must be"),
        (
            CLERK_MINIMAL.replace(b"<vote-metadata>", b"<other>").replace(b"</vote-metadata>", b"</other>"),
            "vote-metadata",
        ),
        (CLERK_MINIMAL.replace(b'party="R" ', b""), "missing party"),
        (CLERK_MINIMAL.replace(b'name-id="A000001"', b'name-id=""'), "missing party, state"),
        (CLERK_MINIMAL.replace(b"<chamber>U.S. House of Representatives</chamber>", b""), "voting body"),
        (
            CLERK_MINIMAL.replace(
                b"<chamber>U.S. House of Representatives</chamber>",
                b"<chamber>U.S. House of Representatives</chamber><committee>U.S. House of Representatives</committee>",
            ),
            "voting body",
        ),
        (CLERK_MINIMAL.replace(b"<vote>Yea</vote>", b"<vote></vote>"), "empty"),
        (CLERK_MINIMAL.replace(b"<congress>119</congress>", b"<congress>abc</congress>"), "integer"),
        (CLERK_MINIMAL.replace(b"<session>1st</session>", b"<session>first</session>"), "ordinal"),
    ],
)
def test_clerk_shape_refusals_name_the_failed_check(body, message):
    """Clerk shape refusals name the failed check."""
    with pytest.raises(VoteSourceError, match=message):
        parse_clerk_vote(body, MINIMAL_LOCATOR)


@pytest.mark.parametrize(
    "body,message",
    [
        (b"<not-a-vote/>", "root must be"),
        (SENATE_MINIMAL.replace(b"<lis_member_id>S001</lis_member_id>", b""), "lis_member_id"),
        (SENATE_MINIMAL.replace(b"<vote_cast>Yea</vote_cast>", b"<vote_cast>Maybe</vote_cast>"), "unrecognized"),
        (SENATE_MINIMAL.replace(b"<vote_number>1</vote_number>", b""), "vote_number"),
    ],
)
def test_senate_shape_refusals_name_the_failed_check(body, message):
    """Senate shape refusals name the failed check."""
    with pytest.raises(VoteSourceError, match=message):
        parse_senate_vote(body, MINIMAL_SENATE_LOCATOR)


def test_minimal_bodies_parse_cleanly():
    """Minimal synthetic bodies parse cleanly with normalized votes."""
    clerk = parse_clerk_vote(CLERK_MINIMAL, MINIMAL_LOCATOR)
    assert clerk.member_votes[0].vote_normalized == "yea"
    senate = parse_senate_vote(SENATE_MINIMAL, MINIMAL_SENATE_LOCATOR)
    assert senate.member_votes[0].vote_normalized == "yea"


# --- empty roster: a well-formed file with zero recorded-vote/member children is a refusal, not a success ----

CLERK_EMPTY_ROSTER = CLERK_MINIMAL.replace(
    b'<recorded-vote><legislator name-id="A000001" sort-field="Test" unaccented-name="Test" party="R" '
    b'state="TX" role="legislator">Test</legislator><vote>Yea</vote></recorded-vote>',
    b"",
)
SENATE_EMPTY_ROSTER = SENATE_MINIMAL.replace(
    b"<member><member_full>Test (R-TX)</member_full><last_name>Test</last_name>"
    b"<first_name>Tex</first_name><party>R</party><state>TX</state><vote_cast>Yea</vote_cast>"
    b"<lis_member_id>S001</lis_member_id></member>",
    b"",
)


def test_clerk_vote_with_no_recorded_votes_is_a_refusal_not_an_empty_success():
    """A Clerk file with zero recorded votes refuses rather than succeeding empty."""
    assert b"<recorded-vote>" not in CLERK_EMPTY_ROSTER  # the mutation actually emptied vote-data
    with pytest.raises(VoteSourceError, match="lists no recorded votes"):
        parse_clerk_vote(CLERK_EMPTY_ROSTER, MINIMAL_LOCATOR)


def test_senate_vote_with_no_members_is_a_refusal_not_an_empty_success():
    """A Senate file with zero members refuses rather than succeeding empty."""
    assert b"<member>" not in SENATE_EMPTY_ROSTER  # the mutation actually emptied members
    with pytest.raises(VoteSourceError, match="lists no members"):
        parse_senate_vote(SENATE_EMPTY_ROSTER, MINIMAL_SENATE_LOCATOR)


# --- the Senate LIS vote menu: the session index gap A4 adds -------------------------------------------------


def test_senate_vote_menu_fixture_matches_the_measured_2026_09_19_shape():
    """``tests/fixtures/congress_votes/README.md`` documents this fixture's head-plus-tail excerpt."""
    menu = parse_senate_vote_menu(SENATE_MENU_FIXTURE, congress=119, session=1)
    assert isinstance(menu, SenateVoteMenu)
    assert (menu.congress, menu.session, menu.congress_year) == (119, 1, 2025)
    assert len(menu.votes) == 10
    assert all(isinstance(entry, SenateVoteMenuEntry) for entry in menu.votes)


def test_senate_vote_menu_first_and_last_entries_carry_every_field():
    """The menu's first and last entries carry every field, including matters empty and full titles."""
    menu = parse_senate_vote_menu(SENATE_MENU_FIXTURE, congress=119, session=1)
    first, last = menu.votes[0], menu.votes[-1]

    assert first.vote_number == 659
    assert first.vote_date == "18-Dec"
    assert first.issue == "PN373"
    assert first.question == "On the Cloture Motion"
    assert first.question_measures == ()
    assert first.result == "Agreed to"
    assert dict(first.tallies) == {"yeas": 51, "nays": 42}
    assert first.title == "Motion to Invoke Cloture: Sara Bailey to be Director of National Drug Control Policy"
    assert first.matters == ()

    assert last.vote_number == 1
    assert last.vote_date == "09-Jan"
    assert last.issue == "S. 5"
    assert last.question == "On Cloture on the Motion to Proceed"
    assert last.question_measures == ()
    assert last.result == "Agreed to"
    assert dict(last.tallies) == {"yeas": 84, "nays": 9}
    assert last.title == (
        "Motion to Invoke Cloture: Motion to Proceed to S. 5; A bill to require the Secretary of "
        "Homeland Security to take into custody aliens who have been charged in the United States "
        "with theft, and for other purposes."
    )
    assert last.matters == ()


def test_senate_vote_menu_en_bloc_entry_carries_matters_instead_of_a_top_level_issue():
    """An en-bloc menu entry carries 97 matters instead of top-level issue, question or result."""
    menu = parse_senate_vote_menu(SENATE_MENU_FIXTURE, congress=119, session=1)
    by_number = {entry.vote_number: entry for entry in menu.votes}
    en_bloc = by_number[655]
    assert en_bloc.issue is None and en_bloc.question is None and en_bloc.result is None
    assert en_bloc.title == "Confirmation: En Bloc Nominations as Provided for Under the Provisions of S. Res. 532"
    assert len(en_bloc.matters) == 97
    assert en_bloc.matters[0].issue == "PN416-9"
    assert en_bloc.matters[0].question == "On the Nomination"
    assert en_bloc.matters[0].result == "Confirmed"


def test_senate_vote_menu_question_measure_is_kept_when_the_question_names_an_amendment():
    """A question naming an amendment keeps its measure string."""
    menu = parse_senate_vote_menu(SENATE_MENU_FIXTURE, congress=119, session=1)
    by_number = {entry.vote_number: entry for entry in menu.votes}
    assert by_number[4].question_measures == ("S.Amdt. 23",)
    assert by_number[3].question_measures == ("S.Amdt. 14",)


SENATE_MENU_QUESTION_WITH_MEASURE_TAIL = SENATE_MENU_MINIMAL.replace(
    b"<question>On Cloture on the Motion to Proceed</question>",
    b"<question>On the Amendment<measure>S.Amdt. 99</measure> to the bill</question>",
)


# 110-1-335 as published (senate.gov vote_menu_110_1.xml): one motion tables three amendments.
SENATE_MENU_QUESTION_WITH_THREE_MEASURES = SENATE_MENU_MINIMAL.replace(
    b"<question>On Cloture on the Motion to Proceed</question>",
    b"<question>On the Motion to Table\n        <measure>S.Amdt. 2812</measure>\n"
    b"        <measure>S.Amdt. 2813</measure>\n        <measure>S.Amdt. 2814</measure>\n      </question>",
)


def test_senate_vote_menu_keeps_every_measure_a_question_names_in_order():
    """A question naming several amendments keeps all of them, in the menu's order."""
    (entry,) = parse_senate_vote_menu(SENATE_MENU_QUESTION_WITH_THREE_MEASURES, congress=119, session=1).votes
    assert entry.question == "On the Motion to Table"
    assert entry.question_measures == ("S.Amdt. 2812", "S.Amdt. 2813", "S.Amdt. 2814")


def test_senate_vote_menu_refuses_text_after_a_question_measure():
    """Every measured `<measure>` (113 of 650 non-en_bloc votes, 119th Congress 1st session) carries no tail
    text; a `<question>` that states more prose after `</measure>` is an unmeasured shape this module has no
    rule for keeping, so it refuses rather than silently drop that text."""
    with pytest.raises(VoteSourceError, match="text after <measure>"):
        parse_senate_vote_menu(SENATE_MENU_QUESTION_WITH_MEASURE_TAIL, congress=119, session=1)


def test_senate_vote_menu_identity_refusal_on_a_mismatched_session():
    """A menu identity mismatching the requested session is refused with both sides carried."""
    with pytest.raises(VoteMenuIdentityError) as raised:
        parse_senate_vote_menu(SENATE_MENU_FIXTURE, congress=119, session=2)
    assert raised.value.requested == (119, 2)
    assert raised.value.parsed == (119, 1)


def test_senate_vote_menu_minimal_body_parses_cleanly():
    """A minimal menu body parses to one vote."""
    menu = parse_senate_vote_menu(SENATE_MENU_MINIMAL, congress=119, session=1)
    assert len(menu.votes) == 1 and menu.votes[0].vote_number == 1


# The 116th Congress 2nd session menu's one withheld vote (senate.gov vote_menu_116_2.xml, digest
# 5f624154..., unchanged 2026-09-26), spelled as published.
SENATE_MENU_SECRET_SESSION = SENATE_MENU_MINIMAL.replace(
    b"<vote><vote_number>1</vote_number>",
    b'<vote data_available="no"><vote_number>00216</vote_number><vote_date>23-Oct</vote_date>'
    b"<issue /><question /><result /><vote_tally><yeas /><nays /></vote_tally>"
    b"<title>Vote data is unavailable due to secret session.</title></vote>"
    b"<vote><vote_number>1</vote_number>",
)


def test_senate_vote_menu_lists_a_vote_whose_data_it_states_is_unavailable():
    """A `data_available="no"` entry states only its number, date and title; it is listed, not refused."""
    menu = parse_senate_vote_menu(SENATE_MENU_SECRET_SESSION, congress=119, session=1)
    withheld, ordinary = menu.votes
    assert (withheld.vote_number, withheld.vote_date, withheld.data_available) == (216, "23-Oct", False)
    assert (withheld.issue, withheld.question, withheld.result, withheld.question_measures) == (None, None, None, ())
    assert withheld.tallies == {} and withheld.title == "Vote data is unavailable due to secret session."
    assert ordinary.data_available and ordinary.tallies == {"yeas": 84, "nays": 9}


@pytest.mark.parametrize(
    ("mutation", "match"),
    [
        ((b"<yeas />", b"<yeas>3</yeas>"), "carries \\['yeas'\\]"),
        ((b"<issue />", b"<issue>S. 5</issue>"), "carries \\['issue'\\]"),
        ((b'data_available="no"', b'data_available="partial"'), "unmeasured data_available='partial'"),
    ],
)
def test_senate_vote_menu_refuses_an_unavailable_entry_that_states_data_or_an_unmeasured_marker(mutation, match):
    """An entry saying it holds no data but stating some, or an availability marker never measured, refuses."""
    body = SENATE_MENU_SECRET_SESSION.replace(*mutation)
    assert body != SENATE_MENU_SECRET_SESSION
    with pytest.raises(VoteSourceError, match=match):
        parse_senate_vote_menu(body, congress=119, session=1)


SENATE_MENU_EMPTY_ROSTER = SENATE_MENU_MINIMAL.replace(
    b"<vote><vote_number>1</vote_number><vote_date>09-Jan</vote_date>"
    b"<issue>S. 5</issue><question>On Cloture on the Motion to Proceed</question>"
    b"<result>Agreed to</result><vote_tally><yeas>84</yeas><nays>9</nays></vote_tally>"
    b"<title>Motion to Invoke Cloture: Motion to Proceed to S. 5</title></vote>",
    b"",
)


def test_senate_vote_menu_with_no_votes_is_a_refusal_not_an_empty_success():
    """A menu listing no votes refuses rather than succeeding empty."""
    assert b"<vote>" not in SENATE_MENU_EMPTY_ROSTER  # the mutation actually emptied votes
    with pytest.raises(VoteSourceError, match="lists no votes"):
        parse_senate_vote_menu(SENATE_MENU_EMPTY_ROSTER, congress=119, session=1)


def test_senate_vote_menu_url_matches_the_grammar_and_shares_the_archive_floor():
    """The menu URL matches its grammar and shares the LIS archive floor."""
    url = senate_vote_menu_url(119, 1)
    assert url == "https://www.senate.gov/legislative/LIS/roll_call_lists/vote_menu_119_1.xml"
    with pytest.raises(VoteSourceError, match="predates the Senate LIS archive"):
        senate_vote_menu_url(99, 1)


def test_locator_from_menu_entry_round_trips_to_the_already_fixtured_vote():
    """Vote 1 on the menu is the same vote ``senate-vote-119-1-00001.xml`` carries in full."""
    menu = parse_senate_vote_menu(SENATE_MENU_FIXTURE, congress=119, session=1)
    last_entry = menu.votes[-1]
    assert last_entry.vote_number == 1

    locator = locator_from_menu_entry(menu, last_entry)
    assert locator == SENATE_LOCATOR
    assert locator.url() == "https://www.senate.gov/legislative/LIS/roll_call_votes/vote1191/vote_119_1_00001.xml"

    # proof, not just url arithmetic: the locator this menu entry built actually resolves the pinned fixture.
    vote = parse_senate_vote(SENATE_FIXTURE, locator)
    assert vote.roll_number == 1 and vote.congress == 119 and vote.session == 1


def test_locator_from_menu_entry_requires_the_right_types():
    """Building a locator requires a SenateVoteMenu and a SenateVoteMenuEntry."""
    menu = parse_senate_vote_menu(SENATE_MENU_FIXTURE, congress=119, session=1)
    with pytest.raises(TypeError, match="SenateVoteMenu"):
        locator_from_menu_entry("not-a-menu", menu.votes[0])  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="SenateVoteMenuEntry"):
        locator_from_menu_entry(menu, "not-an-entry")  # type: ignore[arg-type]


# --- the Clerk's not-served envelope -----------------------------------------------------------------------


def clerk_not_served(roll: int) -> bytes:
    """The envelope the Clerk answers for an unserved roll file, naming the file requested (zero-padded to three)."""
    return f'<xml>Error sanitizing file "roll{roll:03d}.xml". Please try again.</xml>'.encode()


def clerk_roll(congress: int, session: int, roll: int) -> bytes:
    """``CLERK_MINIMAL`` restated as the given roll of the given session, so a probe proves each identity it reads."""
    ordinal = {1: "1st", 2: "2nd"}[session]
    return (
        CLERK_MINIMAL.replace(b"<congress>119</congress>", f"<congress>{congress}</congress>".encode())
        .replace(b"<session>1st</session>", f"<session>{ordinal}</session>".encode())
        .replace(b"<rollcall-num>1</rollcall-num>", f"<rollcall-num>{roll}</rollcall-num>".encode())
    )


def test_the_captured_not_served_envelope_is_the_one_this_helper_builds():
    """The fixture is the publisher's exact answer for roll315.xml of 2026; the helper reproduces it byte for byte."""
    assert hashlib.sha256(CLERK_NOT_SERVED_FIXTURE).hexdigest().startswith("6ac9298d6cd017c7")
    assert clerk_not_served(315) == CLERK_NOT_SERVED_FIXTURE


def test_the_not_served_envelope_is_read_by_content_as_an_unavailable_roll():
    """The envelope for the requested roll is ``ClerkRollNotServedError``, an unavailable vote, never a malformed one."""
    with pytest.raises(ClerkRollNotServedError) as raised:
        parse_clerk_vote(CLERK_NOT_SERVED_FIXTURE, VoteLocator("house", 119, 2, 315))
    assert isinstance(raised.value, VoteUnavailableError)
    assert raised.value.statement == 'Error sanitizing file "roll315.xml". Please try again.'
    assert raised.value.locator == VoteLocator("house", 119, 2, 315)


def test_a_re_spaced_envelope_naming_the_roll_is_not_served():
    """Classified by its content, not its 65 bytes: a re-spaced envelope naming this roll still proves it unserved."""
    body = b'\n  <xml>Error sanitizing file "roll315.xml".\n Please try again.</xml>\n'
    with pytest.raises(ClerkRollNotServedError):
        parse_clerk_vote(body, VoteLocator("house", 119, 2, 315))


@pytest.mark.parametrize("body", [CLERK_UNNAMED_ENVELOPE_FIXTURE, b'<?xml version="1.0"?><xml/>'])
def test_an_envelope_naming_no_roll_refuses_rather_than_proving_it_unserved(body):
    """An ``<xml>`` envelope that names no file (an outage page) is a refusal, never this roll's absence."""
    with pytest.raises(VoteSourceError, match="does not name the requested file") as raised:
        parse_clerk_vote(body, VoteLocator("house", 119, 2, 315))
    assert not isinstance(raised.value, VoteUnavailableError)


def test_an_envelope_naming_another_roll_is_an_identity_refusal():
    """The envelope names its file; one for roll 316 answering a request for 315 proves nothing about 315."""
    with pytest.raises(VoteIdentityError, match="roll=315 states a different identity.*roll=316") as raised:
        parse_clerk_vote(clerk_not_served(316), VoteLocator("house", 119, 2, 315))
    assert not isinstance(raised.value, VoteUnavailableError)


# --- acquisition, mocked ----------------------------------------------------------------------------------


class Transport(httpx.MockTransport):
    """A mock transport that records calls and serves queued responses."""

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append(request)
        return next(self.responses)


def response(body, status=200, *, content_type="text/xml; charset=UTF-8"):
    """An HTTPX response over the given vote bytes."""
    return httpx.Response(status, stream=httpx.ByteStream(body), headers={"content-type": content_type})


BUDGET = VoteBudget(3, DEFAULT_MAX_BYTES, 7, 0)


def test_acquirer_captures_exact_clerk_bytes_keyless():
    """The acquirer captures exact Clerk bytes keyless with 430 members and no key header."""
    transport = Transport(response(CLERK_FIXTURE))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire(CLERK_LOCATOR)
    assert result.capture.body == CLERK_FIXTURE
    assert result.capture.requested_url == CLERK_LOCATOR.url()
    assert isinstance(result.vote, RollCallVote) and len(result.vote.member_votes) == 430
    assert result.request_count == 1 and result.budget == BUDGET
    assert transport.calls[0].headers["accept-encoding"] == "identity"
    assert "x-api-key" not in transport.calls[0].headers


def test_acquirer_captures_exact_senate_bytes_and_resolves_the_crosswalk():
    """The acquirer captures exact Senate bytes and resolves the LIS crosswalk."""
    transport = Transport(response(SENATE_FIXTURE))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.acquire(SENATE_LOCATOR, crosswalk=CURRENT_LEGISLATORS)
    assert result.capture.body == SENATE_FIXTURE
    by_lis = {member.lis_id: member for member in result.vote.member_votes}
    assert by_lis["S275"].bioguide_id == "C000127"


MENU_BUDGET = VoteBudget(3, DEFAULT_MENU_MAX_BYTES, 7, 0)


def test_list_senate_votes_captures_the_menu_keyless():
    """list_senate_votes captures the menu keyless with 10 votes and identity encoding."""
    transport = Transport(response(SENATE_MENU_FIXTURE))
    with VoteAcquirer(budget=MENU_BUDGET, transport=transport) as source:
        result = source.list_senate_votes(119, 1)
    assert result.capture.body == SENATE_MENU_FIXTURE
    assert result.capture.requested_url == senate_vote_menu_url(119, 1)
    assert isinstance(result.menu, SenateVoteMenu)
    assert (result.menu.congress, result.menu.session) == (119, 1)
    assert len(result.menu.votes) == 10
    assert result.request_count == 1 and result.budget == MENU_BUDGET
    assert transport.calls[0].headers["accept-encoding"] == "identity"
    assert "x-api-key" not in transport.calls[0].headers


def test_list_senate_votes_identity_refusal_retains_the_fetched_bytes_as_evidence():
    """The acquirer-level identity refusal: a real menu fetched for the wrong session."""
    transport = Transport(response(SENATE_MENU_FIXTURE))
    with (
        VoteAcquirer(budget=MENU_BUDGET, transport=transport) as source,
        pytest.raises(VoteMenuIdentityError) as raised,
    ):
        source.list_senate_votes(119, 2)
    assert raised.value.capture.body == SENATE_MENU_FIXTURE
    assert raised.value.refused_response.response_bytes == SENATE_MENU_FIXTURE


@pytest.mark.parametrize("status", [401, 403])
def test_list_senate_votes_refusal_on_a_keyless_route_is_named_not_a_credential_refusal(status):
    """A 401/403 on the keyless menu route is named as a public refusal with the body retained."""
    body = b"rate limited"
    transport = Transport(response(body, status, content_type="text/plain"))
    with VoteAcquirer(budget=MENU_BUDGET, transport=transport) as source, pytest.raises(VoteRefusedError) as raised:
        source.list_senate_votes(119, 1)
    assert raised.value.url == senate_vote_menu_url(119, 1)
    assert raised.value.refused_response.response_bytes == body


XML = "application/xml; charset=UTF-8"


class ClerkSession(httpx.MockTransport):
    """The Clerk as answered on 2026-10-03: every EVS index page 404, a served roll its file, any other the envelope.

    ``answers`` overrides one roll's response, for a 404 or an envelope naming another file.
    """

    def __init__(self, congress: int, session: int, served, answers=None):
        self.congress, self.session, self.served = congress, session, set(served)
        self.answers = dict(answers or {})
        self.calls = []
        super().__init__(self.handle)

    def handle(self, request):
        self.calls.append(request)
        match = CLERK_URL_RE.fullmatch(str(request.url))
        if match is None:
            return response(b"<html>Page Not Found</html>", 404, content_type="text/html; charset=utf-8")
        roll = int(match["roll"])
        if roll in self.answers:
            return self.answers[roll]
        if roll in self.served:
            return response(clerk_roll(self.congress, self.session, roll), content_type=XML)
        return response(clerk_not_served(roll), content_type=XML)

    def rolls(self):
        return [int(CLERK_URL_RE.fullmatch(str(call.url))["roll"]) for call in self.calls]


def listed(result):
    return [entry.roll_number for entry in result.index.votes]


def test_list_house_votes_needs_no_index_page():
    """With every index page 404 (the Clerk since 2026-10-02), a session lists 1..N from its roll files alone."""
    transport = ClerkSession(119, 2, served=range(1, 315))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.list_house_votes(119, 2)
    assert listed(result) == list(range(314, 0, -1))
    assert isinstance(result.index, ClerkVoteIndex)
    assert (result.index.congress, result.index.session, result.index.year) == (119, 2, 2026)
    newest = locator_from_index_entry(result.index, result.index.votes[0])
    assert newest.url() == "https://clerk.house.gov/evs/2026/roll314.xml"
    assert transport.rolls() == list(range(1, 318)), "1..314 served, then the closing run of three"
    assert result.request_count == len(result.captures) == 317
    assert result.captures[-1].body == clerk_not_served(317)
    assert "x-api-key" not in transport.calls[0].headers


def test_list_house_votes_starts_at_the_roll_the_caller_holds():
    """A caller holding through roll 312 pays one re-read, the two new rolls and the closing run: six requests."""
    transport = ClerkSession(119, 2, served=range(1, 315))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.list_house_votes(119, 2, start_roll=312)
    assert transport.rolls() == [312, 313, 314, 315, 316, 317]
    assert listed(result) == list(range(314, 0, -1))


@pytest.mark.parametrize("unserved", [{200}, {200, 201}])
def test_unserved_rolls_between_served_ones_never_truncate_the_session(unserved):
    """One or two unserved rolls mid-session (late dissemination) stay listed; their own reads are retried later."""
    transport = ClerkSession(119, 2, served=set(range(1, 315)) - unserved)
    with VoteAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.list_house_votes(119, 2, start_roll=198)
    assert listed(result) == list(range(314, 0, -1))


def test_three_unserved_rolls_in_a_row_end_the_walk():
    """The closing run is three: a gap that long reads as the session's end, and the next walk finds what follows."""
    transport = ClerkSession(119, 2, served=set(range(1, 315)) - {200, 201, 202})
    with VoteAcquirer(budget=BUDGET, transport=transport) as source:
        result = source.list_house_votes(119, 2, start_roll=198)
    assert transport.rolls() == [198, 199, 200, 201, 202]
    assert listed(result)[0] == 199


@pytest.mark.parametrize("start_roll", [1, 312])
def test_a_session_serving_nothing_from_the_first_probe_refuses_rather_than_reading_empty(start_roll):
    """Roll 1 unserved (a session not yet voting) or the caller's held roll unserved refuses after one request."""
    transport = ClerkSession(119, 2, served=())
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(ClerkRollNotServedError) as raised:
        source.list_house_votes(119, 2, start_roll=start_roll)
    assert transport.rolls() == [start_roll]
    assert raised.value.capture.body == clerk_not_served(start_roll)


@pytest.mark.parametrize(
    "answer,error",
    [
        (response(b"gone", 404, content_type="text/html"), VoteUnavailableError),
        (response(clerk_not_served(9), content_type=XML), VoteIdentityError),
        (response(CLERK_UNNAMED_ENVELOPE_FIXTURE, content_type=XML), VoteSourceError),
    ],
)
def test_any_other_failure_mid_walk_propagates(answer, error):
    """A 404 or an envelope naming another file is not the session's end: the walk refuses on it."""
    transport = ClerkSession(119, 2, served=range(1, 315), answers={5: answer})
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(error) as raised:
        source.list_house_votes(119, 2)
    assert not isinstance(raised.value, ClerkRollNotServedError)
    assert transport.rolls() == [1, 2, 3, 4, 5]


def test_unnamed_envelopes_past_the_last_roll_never_end_the_session():
    """Outage pages where the closing run would be refuse on the first one; they are not counted as unserved rolls."""
    unnamed = response(CLERK_UNNAMED_ENVELOPE_FIXTURE, content_type=XML)
    transport = ClerkSession(119, 2, served=range(1, 315), answers={roll: unnamed for roll in (315, 316, 317)})
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(VoteSourceError) as raised:
        source.list_house_votes(119, 2, start_roll=314)
    assert not isinstance(raised.value, ClerkRollNotServedError)
    assert transport.rolls() == [314, 315]


def test_a_walk_past_the_session_cap_refuses(monkeypatch):
    """The walk is bounded: a session still served past ``CLERK_SESSION_ROLL_CAP`` refuses instead of probing on."""
    monkeypatch.setattr(votes, "CLERK_SESSION_ROLL_CAP", 5)
    transport = ClerkSession(119, 2, served=range(1, 100))
    with (
        VoteAcquirer(budget=BUDGET, transport=transport) as source,
        pytest.raises(VoteSourceError, match="past roll 5"),
    ):
        source.list_house_votes(119, 2)
    assert transport.rolls() == [1, 2, 3, 4, 5]


@pytest.mark.parametrize("start_roll", [0, -1, True, "1"])
def test_start_roll_must_be_a_positive_roll_number(start_roll):
    """``start_roll`` is a roll number; nothing is requested for anything else."""
    transport = ClerkSession(119, 2, served=range(1, 315))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(ValueError):
        source.list_house_votes(119, 2, start_roll=start_roll)  # type: ignore[arg-type]
    assert transport.calls == []


def test_acquire_on_the_not_served_envelope_retains_its_capture():
    """The acquirer attaches the envelope's bytes as it does to every refusal, so a caller can journal the answer."""
    transport = Transport(response(CLERK_NOT_SERVED_FIXTURE, content_type=XML))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(ClerkRollNotServedError) as raised:
        source.acquire(VoteLocator("house", 119, 2, 315))
    assert raised.value.capture.body == CLERK_NOT_SERVED_FIXTURE
    assert raised.value.vote_acquisition["chamber"] == "house"


@pytest.mark.parametrize(
    "answer,error,message",
    [
        (response(b"gone", 404, content_type="text/html"), VoteUnavailableError, "HTTP 404"),
        (response(b"", 410), VoteUnavailableError, "HTTP 410"),
        (response(b"<html>blocked</html>", content_type="text/html"), VoteSourceError, "Content-Type"),
    ],
)
def test_wrong_shape_or_unavailable_vote_never_succeeds(answer, error, message):
    """A wrong-shape or unavailable vote fails after one request with the chamber in the acquisition context."""
    transport = Transport(answer)
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(error, match=message) as raised:
        source.acquire(CLERK_LOCATOR)
    assert raised.value.vote_acquisition["chamber"] == "house"
    assert len(transport.calls) == 1


def test_a_mismatched_locator_refuses_and_retains_the_fetched_bytes_as_evidence():
    """The acquirer-level identity refusal: a real file fetched for the wrong roll number."""
    wrong = VoteLocator("house", 119, 1, 1)  # roll240.xml actually states roll 240
    transport = Transport(response(CLERK_FIXTURE))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(VoteIdentityError) as raised:
        source.acquire(wrong)
    assert raised.value.capture.body == CLERK_FIXTURE
    assert raised.value.refused_response.response_bytes == CLERK_FIXTURE


@pytest.mark.parametrize("status", [401, 403])
def test_a_public_access_refusal_on_a_keyless_route_is_named_not_a_credential_refusal(status):
    """A 401/403 on a keyless vote route is named as a public refusal with the body retained, not a credential
    refusal.
    """
    body = b"rate limited"
    transport = Transport(response(body, status, content_type="text/plain"))
    with VoteAcquirer(budget=BUDGET, transport=transport) as source, pytest.raises(VoteRefusedError) as raised:
        source.acquire(SENATE_LOCATOR)
    assert isinstance(raised.value, VoteSourceError)
    assert not isinstance(raised.value, CredentialRefusedError)
    assert raised.value.url == SENATE_LOCATOR.url()
    refusal = raised.value.refused_response
    assert refusal.response_bytes == body and refusal.request_key == SENATE_LOCATOR.url()


def test_acquire_requires_a_vote_locator():
    """acquire requires a VoteLocator."""
    with VoteAcquirer(budget=BUDGET, transport=Transport()) as source, pytest.raises(TypeError):
        source.acquire("roll240")  # type: ignore[arg-type]


def test_budget_and_client_configuration_are_explicit():
    """Invalid budget values raise ValueError and a wrong transport type raises TypeError."""
    for fields in ({"max_requests": 0}, {"max_bytes": MAX_VOTE_BYTES + 1}, {"timeout_seconds": 0}):
        with pytest.raises(ValueError):
            VoteBudget(
                **{
                    "max_requests": 3,
                    "max_bytes": 4096,
                    "timeout_seconds": 7,
                    "min_request_interval_seconds": 0,
                    **fields,
                }
            )
    with pytest.raises(TypeError):
        VoteAcquirer(budget=(3, 4096, 7, 0), transport=Transport())  # type: ignore[arg-type]


# --- live, keyless, bounded to one request per publisher -----------------------------------------------------


@pytest.mark.integration
def test_live_clerk_vote_meets_the_2026_09_18_measured_floor():
    """Live: the Clerk vote meets the measured floor with at least 400 members, a digest and one request."""
    budget = VoteBudget(2, DEFAULT_MAX_BYTES, 30, 1.0)
    with VoteAcquirer(budget=budget) as source:
        result = source.acquire(CLERK_LOCATOR)
    assert result.vote.roll_number == 240 and len(result.vote.member_votes) >= 400
    assert result.capture.sha256.startswith("sha256:")
    assert result.request_count == 1


@pytest.mark.integration
def test_live_senate_vote_meets_the_2026_09_18_measured_floor():
    """Live: the Senate vote meets the measured floor with at least 90 members, a digest and one request."""
    budget = VoteBudget(2, DEFAULT_MAX_BYTES, 30, 1.0)
    with VoteAcquirer(budget=budget) as source:
        result = source.acquire(SENATE_LOCATOR)
    assert result.vote.roll_number == 1 and len(result.vote.member_votes) >= 90
    assert result.capture.sha256.startswith("sha256:")
    assert result.request_count == 1


@pytest.mark.integration
def test_live_closed_house_session_lists_its_253_rolls_from_the_roll_files():
    """The 116th Congress's 2nd session is closed at 253 rolls (the retired index's count, 2026-09-26), forever."""
    budget = VoteBudget(2, DEFAULT_MAX_BYTES, 30, 1.0)
    with VoteAcquirer(budget=budget) as source:
        result = source.list_house_votes(116, 2, start_roll=250)
    assert listed(result) == list(range(253, 0, -1))
    assert len(result.captures) == 7, "250-253 served, then 254-256 not served"


@pytest.mark.integration
def test_live_house_session_listing_matches_the_clerks_own_vote_list():
    """The 119th's 1st session lists 362 rolls, and the Clerk's /Votes/MemberVotes page, another route, agrees."""
    budget = VoteBudget(2, DEFAULT_MAX_BYTES, 30, 1.0)
    with VoteAcquirer(budget=budget) as source:
        result = source.list_house_votes(119, 1, start_roll=360)
    page = httpx.get("https://clerk.house.gov/Votes/MemberVotes?CongressNum=119&Session=1st", timeout=30)
    page.raise_for_status()
    newest_on_page = max(int(roll) for roll in re.findall(r"/Votes/2025(\d{3,})", page.text))
    assert listed(result)[0] == newest_on_page == 362


@pytest.mark.integration
def test_live_senate_vote_menu_meets_the_2026_09_19_measured_floor():
    """The real ``vote_menu_119_1.xml`` is 419,112 B as of 2026-09-19 (README provenance); it only grows."""
    budget = VoteBudget(2, 2 * 1024 * 1024, 30, 1.0)
    with VoteAcquirer(budget=budget) as source:
        result = source.list_senate_votes(119, 1)
    assert (result.menu.congress, result.menu.session) == (119, 1)
    assert len(result.menu.votes) >= 659
    assert result.menu.votes[-1].vote_number == 1  # the oldest listed vote never changes
    assert result.capture.sha256.startswith("sha256:")
    assert result.request_count == 1


def test_the_tally_columns_say_a_blank_senate_count_reads_zero():
    """Round 5 (DRY B4): the `_optional_int` rule belongs in the contract text of the columns it fills."""
    from spicy_docs.schemas.congress_activity_tables import ROLL_CALL_VOTES

    for column in ("yea", "nay", "present", "not_voting"):
        assert "reads 0" in ROLL_CALL_VOTES.descriptions[column], column
    assert "`<present/>`" in ROLL_CALL_VOTES.descriptions["present"]
