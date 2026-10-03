"""GAO's outcome for a decision, read from its listing sentence through the closed table (round 5, DRY X1).

The forms are GAO's own, from the retained walk of 2026-09-28 (``interpretation/gao_decision_outcomes.json`` and
``tests/fixtures/gao_decisions/``); scout C's measurement of that walk is the expected split.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from importlib.resources import files
from pathlib import Path

import pytest

from spicy_docs.interpretation.gao_decisions import (
    GAO_DECISION_OUTCOMES,
    GAO_OUTCOME_RULE,
    GAO_OUTCOME_RULE_VERSION,
    OUTCOME_BY_SENTENCE,
    UNMAPPED_SENTENCES,
    decision_outcome,
    unmapped_sentences,
)

FIXTURES = Path(__file__).parent / "fixtures" / "gao_decisions"


def test_the_table_is_pinned_to_its_rule_version() -> None:
    """Editing the table moves its digest: move ``GAO_OUTCOME_RULE_VERSION`` with it, so a row read under the old table
    still names that table."""
    raw = files("spicy_docs.interpretation").joinpath("gao_decision_outcomes.json").read_bytes()
    assert (GAO_OUTCOME_RULE_VERSION, hashlib.sha256(raw).hexdigest()) == (
        "002",
        "3823a4d82ab0b714d32285f9d20dc715df5b5e3ba89a39fb198e954a8690ee28",
    )
    assert GAO_OUTCOME_RULE == "gao-decision-outcome/002"


def test_every_seen_form_is_read_or_deliberately_unread() -> None:
    """326 forms on the walk: 295 read into the six outcomes and 31 that state no outcome of a decision."""
    assert len(OUTCOME_BY_SENTENCE) == 295 and len(UNMAPPED_SENTENCES) == 31
    assert set(OUTCOME_BY_SENTENCE.values()) == set(GAO_DECISION_OUTCOMES)


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        ("We deny the protest.", "denied"),
        ("The protest is denied.", "denied"),
        ("We deny the protest", "denied"),
        ("We sustain the protest.", "sustained"),
        ("We sustain the protest in part and deny it in part.", "sustained_in_part"),
        ("We deny three of the protests, dismiss two of them, and sustain one.", "sustained_in_part"),
        ("We dismiss the protest as untimely.", "dismissed"),
        ("We deny the protest in part and dismiss it in part.", "denied_in_part_dismissed_in_part"),
        ("We dismiss in part and deny in part the protest.", "denied_in_part_dismissed_in_part"),
        ("We deny the request for reconsideration.", "request"),
        ("We deny and dismiss the requests.", "request"),
        # A sentence that decides the protest and a request reads the protest's outcome (rule 002).
        ("We grant the request for reconsideration and sustain the protest.", "sustained"),
        ("We deny the protest and the request for costs.", "denied"),
        (
            "We dismiss the protest in part, deny the protest in part, and deny the request for costs.",
            "denied_in_part_dismissed_in_part",
        ),
        (
            (
                "We dismiss the protest, as we conclude it, in essence, is an untimely request for reconsideration of "
                "our earlier decision."
            ),
            "dismissed",
        ),
        # A sentence that decides only a request stays a request, even where it names the protest it concerns.
        ("We deny the request for reconsideration and modification of the recommendation.", "request"),
        ("We grant the request and recommend that KWR be reimbursed its protest costs.", "request"),
        # A costs claim decides a request, not the protest.
        ("We deny the claim for costs.", "request"),
        ("We grant Federal Builder's claim in part and deny it in part.", "request"),
        # No outcome of a decision: a costs recommendation, an appropriations opinion.
        ("We recommend reimbursement at the higher rate.", None),
        ("Based on our review, we would have no basis to object to the agency's actions.", None),
        # A wording the table has not seen, and no sentence at all.
        ("We sustain the protest, sort of.", None),
        (None, None),
    ],
)
def test_a_sentence_reads_as_the_table_says_and_names_the_table(status, outcome) -> None:
    finding = decision_outcome(status)
    assert (finding.outcome, finding.status) == (outcome, status)
    assert finding.rule == (None if outcome is None else GAO_OUTCOME_RULE)


def test_the_fy2026_bid_protest_split_is_the_measured_one() -> None:
    """Every FY2026 bid protest decision states a sentence (264 of 264) and the table reads each: 11 sustained,
    4 sustained in part, 159 denied, 32 dismissed, 32 denied in part and dismissed in part, 26 requests."""
    fixture = json.loads((FIXTURES / "fy2026-bid-protest-statuses.json").read_text())
    split: Counter[str | None] = Counter()
    for status, count in fixture["statuses"]:
        split[decision_outcome(status).outcome] += count
    assert sum(split.values()) == fixture["decisions"] == 264
    assert split == {
        "sustained": 11,
        "sustained_in_part": 4,
        "denied": 159,
        "dismissed": 32,
        "denied_in_part_dismissed_in_part": 32,
        "request": 26,
    }


def test_an_unread_sentence_is_counted_not_dropped() -> None:
    statuses = ["We deny the protest.", "We recommend reimbursement at the higher rate.", None, "A new wording."]
    statuses += ["A new wording."]
    assert unmapped_sentences(statuses) == {"We recommend reimbursement at the higher rate.": 1, "A new wording.": 2}
