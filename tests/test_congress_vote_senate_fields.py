"""The Senate's own title, question, majority requirement, modify date and tie-breaker reach ``roll_call_votes``."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from spicy_docs.interpretation.vote_matching import VoteKey, VoteMatch
from spicy_docs.schemas.congress_activity_tables import ROLL_CALL_VOTES, shape_roll_call_vote
from spicy_docs.sources.congress.votes import TieBreaker, VoteLocator, parse_clerk_vote, parse_senate_vote

FIXTURES = Path(__file__).parent / "fixtures" / "congress_votes"
SENATE_ONLY = (
    "vote_question_text",
    "vote_title",
    "majority_requirement",
    "modify_date",
    "tie_breaker_by_whom",
    "tie_breaker_vote",
)


def senate(name: str, locator: VoteLocator):
    return parse_senate_vote((FIXTURES / name).read_bytes(), locator)


def row(vote):
    return shape_roll_call_vote(vote, tally=vote.tallies, member_vote_count=len(vote.member_votes))


def test_the_contract_appends_the_six_senate_fields_after_the_clerk_fields():
    start = ROLL_CALL_VOTES.columns.index("legis_num")
    assert ROLL_CALL_VOTES.columns[start : start + 9] == ("legis_num", "clerk_body_element", "vote_desc", *SENATE_ONLY)


def test_a_tied_vote_publishes_who_broke_it_and_the_senates_title_question_and_requirement():
    """119-1-371: 50-50 on S.Amdt. 2360 to H.R. 1, agreed to on the Vice President's Yea; the amendment block is
    full here, but 2-180 and 2-182 name their amendment only in the title and question text."""
    vote = senate("senate-vote-119-1-00371.xml", VoteLocator("senate", 119, 1, 371))
    assert vote.tie_breaker == TieBreaker("Vice President of the United States", "Yea")
    assert vote.vote_title == "Amdt. No. 2360, as Amended"
    assert vote.vote_question_text == "On the Amendment S.Amdt. 2360 to H.R. 1 (No short title on file)"
    assert vote.majority_requirement == "1/2"
    assert dict(vote.tallies) == {"yeas": 50, "nays": 50, "present": 0, "absent": 0}
    shaped = row(vote)
    assert (shaped["yea"], shaped["nay"], shaped["result"]) == ("50", "50", "Amendment Agreed to")
    assert (shaped["tie_breaker_by_whom"], shaped["tie_breaker_vote"]) == ("Vice President of the United States", "Yea")
    assert shaped["vote_title"] == "Amdt. No. 2360, as Amended"
    assert shaped["vote_question_text"] == "On the Amendment S.Amdt. 2360 to H.R. 1 (No short title on file)"
    assert shaped["majority_requirement"] == "1/2"
    assert shaped["modify_date"] == "July 1, 2025,  12:57 PM"
    assert json.loads(shaped["amendments_json"])[0]["number"] == "S.Amdt. 2360"
    assert ROLL_CALL_VOTES.checked(shaped) is shaped


@pytest.mark.parametrize(
    ("name", "locator", "majority", "modify_date"),
    [
        # The 108th's files state no <modify_date>: a captured file that states none publishes "", not NULL.
        ("senate-vote-108-2-00172.xml", VoteLocator("senate", 108, 2, 172), "1/2", ""),
        ("senate-vote-109-1-00244.xml", VoteLocator("senate", 109, 1, 244), "2/3", "January 8, 2010,  12:23 PM"),
        ("senate-vote-119-1-00001.xml", VoteLocator("senate", 119, 1, 1), "3/5", "January 10, 2025,  02:57 PM"),
    ],
)
def test_an_untied_vote_states_its_requirement_and_no_tie_breaker(name, locator, majority, modify_date):
    """An empty ``<tie_breaker>`` block (both children empty) is NULL in both columns, not an empty string."""
    shaped = row(senate(name, locator))
    assert shaped["majority_requirement"] == majority
    assert shaped["tie_breaker_by_whom"] is None and shaped["tie_breaker_vote"] is None
    assert shaped["vote_title"] and shaped["vote_question_text"]
    assert shaped["modify_date"] == modify_date


def test_the_senate_fields_are_null_on_clerk_and_linkage_only_rows():
    clerk = parse_clerk_vote((FIXTURES / "clerk-roll240.xml").read_bytes(), VoteLocator("house", 119, 1, 240))
    assert all(row(clerk)[column] is None for column in SENATE_ONLY)
    key = VoteKey(congress=119, chamber="senate", session=1, roll_number=371)
    linkage = shape_roll_call_vote(key, match=VoteMatch(vote=key, bill=None, rule="unmatched"))
    assert all(linkage[column] is None for column in SENATE_ONLY)
