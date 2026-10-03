"""The Clerk's totals by party reach ``roll_call_votes.party_totals_json`` as the file states them.

Checked against the file's own member rows aggregated by party, a different part of the same file than the
``totals-by-party`` block the column copies; roll 163 is also the round-4 audit's publisher-checked vote.
"""

import json
from collections import Counter
from pathlib import Path

import pytest

from spicy_docs.schemas.congress_activity_tables import ROLL_CALL_VOTES, shape_roll_call_vote
from spicy_docs.sources.congress.votes import VoteLocator, normalize_vote, parse_clerk_vote, parse_senate_vote

FIXTURES = Path(__file__).parent / "fixtures" / "congress_votes"
CLERK_PARTY_LETTERS = {"Republican": "R", "Democratic": "D", "Independent": "I"}
COUNT_NAMES = {"yea": "yea-total", "nay": "nay-total", "present": "present-total", "not_voting": "not-voting-total"}


def shaped(name: str, locator: VoteLocator, parse=parse_clerk_vote):
    vote = parse((FIXTURES / name).read_bytes(), locator)
    return vote, shape_roll_call_vote(vote, tally=vote.tallies, member_vote_count=len(vote.member_votes))


def test_the_column_is_appended_last():
    assert ROLL_CALL_VOTES.columns[-1] == "party_totals_json"


@pytest.mark.parametrize(
    ("name", "locator"),
    [
        ("clerk-roll240.xml", VoteLocator("house", 119, 1, 240)),
        ("clerk-2026-roll163.xml", VoteLocator("house", 119, 2, 163)),
    ],
)
def test_party_totals_equal_the_members_rows_aggregated_by_party(name, locator):
    """Each party's four counts are what its members' recorded positions add up to, in the file's party order."""
    vote, row = shaped(name, locator)
    stated = json.loads(row["party_totals_json"])
    assert [entry["party"] for entry in stated] == ["Republican", "Democratic", "Independent"]
    counted = Counter((member.party, normalize_vote(member.vote)) for member in vote.member_votes)
    for entry in stated:
        letter = CLERK_PARTY_LETTERS[entry["party"]]
        assert {key: entry[COUNT_NAMES[key]] for key in COUNT_NAMES} == {
            key: counted[(letter, key)] for key in COUNT_NAMES
        }, entry["party"]
    # Canonical JSON sorts each object's keys; the array keeps the file's party order.
    assert set(stated[0]) == {"party", *COUNT_NAMES.values()}


def test_roll_163_states_the_split_the_audit_read_at_the_clerk():
    """Republican 34/179/0/4, Democratic 78/129/0/5, Independent 0/1/0/0 (round-4 Emeka audit, 07:36Z)."""
    _, row = shaped("clerk-2026-roll163.xml", VoteLocator("house", 119, 2, 163))
    stated = {entry["party"]: entry for entry in json.loads(row["party_totals_json"])}
    assert [stated[party][field] for party in ("Republican", "Democratic") for field in COUNT_NAMES.values()] == [
        34,
        179,
        0,
        4,
        78,
        129,
        0,
        5,
    ]


def test_a_clerk_file_stating_no_party_totals_reads_empty_and_a_senate_row_null():
    """A Speaker election states candidate totals and no party totals: []; the Senate's files state none: NULL."""
    _, speaker = shaped("clerk-speaker-119-1-2.xml", VoteLocator("house", 119, 1, 2))
    assert speaker["party_totals_json"] == "[]"
    _, senate = shaped("senate-vote-119-1-00001.xml", VoteLocator("senate", 119, 1, 1), parse=parse_senate_vote)
    assert senate["party_totals_json"] is None


def test_a_linkage_only_row_has_no_party_totals():
    from spicy_docs.interpretation.vote_matching import VoteKey

    row = shape_roll_call_vote(VoteKey(119, "house", 1, 240))
    assert row["party_totals_json"] is None
