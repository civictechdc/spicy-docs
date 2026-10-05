"""Legislative events, independent source cases, and display-progress boundaries."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.interpretation.bill_stage import (
    OUTCOME_STAGES,
    STAGE_KEYS,
    STAGE_RULES,
    STAGES,
    StageFinding,
    infer_stage,
    infer_stage_from_action,
    infer_stage_from_text,
    listed_enrolled_text,
    signed_date,
    stage_index,
    stage_progress,
)
from spicy_docs.sources.congress.bill_status import BillAction, BillIdentity, BillTextVersion, parse_bill_status

# Cases originally ported from BillTrax/src/lib/congress-api.test.ts. Failed
# passage, enrollment and reprinting now follow the observed event rather than
# preserve the original false success labels; see docs/sources/bill-stage.md.
# "Resolving differences" is the Library of Congress's category for every exchange of amendments (codes 19500/20500),
# not a conference: BillTrax read it as `conference`; since round 6 the category alone classifies nothing.
PORTED_CASES = [
    (None, "introduced"),
    ("", "introduced"),
    ("Became Public Law No: 119-12.", "law"),
    ("Presented to President.", "presented"),
    ("Resolving differences -- House actions: agreed to House amendment.", "introduced"),
    ("Received in the Senate and read twice.", "other_chamber"),
    ("Passed/agreed to in House: On passage agreed to.", "passed_chamber"),
    ("Passed House by recorded vote: 217-212.", "passed_chamber"),
    ("Reported by the Committee on Appropriations. H. Rept. 119-101.", "committee"),
    ("Introduced in House", "introduced"),
    ("Became Public Law; previously engrossed", "law"),
    ("Conference report H. Rept. 119-200 filed.", "conference"),
    ("Message on Senate action sent to the House. (Enrolled.)", "passed_chamber"),
    ("Message on House action received in Senate and at desk: House requests a conference.", "conference"),
    ("Returned to House from Senate with amendments.", "conference"),
    ("Senate insisted on its amendment.", "conference"),
    ("Failed of passage in House.", "failed"),
    ("Agreed to in House without objection.", "passed_chamber"),
    ("Passed by recorded vote: 240 - 190.", "passed_chamber"),
    ("Star Print ordered on the bill.", "introduced"),
    ("Approved by President.", "law"),
    ("Became Public Law No: 119-86.", "law"),
]


@pytest.mark.parametrize(("text", "expected"), PORTED_CASES)
def test_ported_stage_cases(text: str | None, expected: str) -> None:
    """Each ported action or version-type text infers its pinned stage."""
    assert infer_stage_from_text(text).stage == expected


# Calendar and floor steps happen in both chambers. BillTrax pinned each of these as `other_chamber` whatever the
# bill; 659 of the 119th's 1,453 `other_chamber` bills read it from their own chamber that way (round 4). Each case:
# the action as the publisher's system entered it, then a bill of the other chamber and one of its own.
CHAMBER_CASES = [
    ("Held at the desk.", "House floor actions", "s", "hr", "held at the desk"),
    (
        "Read the second time. Placed on Senate Legislative Calendar under General Orders. Calendar No. 140.",
        "Senate",
        "hr",
        "s",
        "placed on senate legislative calendar",
    ),
    (
        "Placed on the Union Calendar, Calendar No. 548.",
        "House floor actions",
        "s",
        "hr",
        "placed on the union calendar",
    ),
    ("Placed on the House Calendar, Calendar No. 12.", "House floor actions", "sres", "hres", "calendar"),
    ("Motion to proceed to consideration of measure made in Senate.", "Senate", "hr", "s", "motion to proceed"),
    (
        "Cloture on the motion to proceed to the measure not invoked in Senate by Yea-Nay Vote. 54 - 45.",
        "Senate",
        "hjres",
        "sjres",
        "motion to proceed",
    ),
    ("Cloture motion on the measure filed in Senate.", "Senate", "hconres", "sconres", "cloture"),
]


#: The own-chamber reading of each case since round 5: a named calendar (Union, House, Senate Legislative) is the
#: `calendared` rung there; the desk, a motion to proceed and cloture still classify nothing in the bill's own chamber.
OWN_CHAMBER_CALENDARS = {
    "Read the second time. Placed on Senate Legislative Calendar under General Orders. Calendar No. 140.": (
        "placed on senate legislative calendar"
    ),
    "Placed on the Union Calendar, Calendar No. 548.": "placed on the union calendar",
    "Placed on the House Calendar, Calendar No. 12.": "placed on the house calendar",
}


@pytest.mark.parametrize(("text", "system", "other", "own", "matcher"), CHAMBER_CASES)
def test_a_calendar_or_floor_step_is_the_other_chamber_only_outside_the_bills_own(text, system, other, own, matcher):
    """In the other chamber it reads `other_chamber`; in the bill's own a named calendar reads `calendared` and any
    other step classifies nothing, so the earlier rung stands; with no bill type, or no chamber for a source-system
    matcher, it claims nothing either."""
    action = {"text": text, "source_system_name": system}
    finding = infer_stage_from_action(action, bill_type=other)
    assert (finding.stage, finding.rule, finding.matcher) == ("other_chamber", "other_chamber", matcher)
    own_finding = infer_stage_from_action(action, bill_type=own)
    if text in OWN_CHAMBER_CALENDARS:
        assert (own_finding.stage, own_finding.matcher) == ("calendared", OWN_CHAMBER_CALENDARS[text])
    else:
        assert own_finding.rule is None
    assert infer_stage_from_action(action).rule is None
    assert infer_stage_from_text(text).rule is None


def test_a_named_calendar_supplies_the_chamber_a_chamberless_system_does_not():
    """A Library of Congress action names no chamber; text naming a House calendar still places it in the House."""
    action = {
        "text": "Assigned to the Discharge Calendar, Calendar No. 9.",
        "source_system_name": "Library of Congress",
    }
    finding = infer_stage_from_action(action, bill_type="s")
    assert (finding.stage, finding.matcher) == ("other_chamber", "discharge calendar")
    assert infer_stage_from_action(action, bill_type="hr").rule is None
    # The bare matcher has no chamber of its own here, so it waits for one that does.
    assert infer_stage_from_action({**action, "text": "Placed on the Private Calendar."}, bill_type="s").rule is None


def test_receipt_is_the_other_chamber_whatever_is_known():
    """A measure is received only by the chamber it did not originate in, so receipt needs no chamber to read."""
    assert infer_stage_from_text("Received in the House.").stage == "other_chamber"
    assert infer_stage_from_action({"text": "Received in the Senate."}, bill_type="hr").stage == "other_chamber"


def test_calendar_days_are_not_a_calendar_placement():
    """A span of calendar days, a calendar year or a calendar number is no placement, wherever it is entered."""
    house_bill_in_senate = {"source_system_name": "Senate"}
    for text in (
        "Referred to the Committee on Finance for a period not to exceed 30 calendar days.",
        "Considered under a rule in order at any time through the calendar day of March 1, 2026.",
        "Senate agreed to proceed to the consideration of nominations with a calendar number.",
    ):
        finding = infer_stage_from_action({**house_bill_in_senate, "text": text}, bill_type="hr")
        assert finding.matcher != "calendar", text
    placed = infer_stage_from_action({**house_bill_in_senate, "text": "Returned to the Calendar."}, bill_type="hr")
    assert (placed.stage, placed.matcher) == ("other_chamber", "calendar")


def test_a_senate_referral_naming_its_own_calendar_reads_committee():
    """119-s-1602's sequential referral also says "placed on the calendar"; in the Senate, for a Senate bill, the
    committee rule classifies it (its matcher is the "reported" in "if not reported"), where it read `other_chamber`."""
    text = (
        "Referred sequentially to the Committee on Commerce, Science, and Transportation, pursuant to the order of "
        "March 3, 1988, for 30 calendar days excluding any day on which the Senate is not in session, and if not "
        "reported by that day, the Committee be discharged from further consideration thereof, and the bill be "
        "placed on the calendar."
    )
    finding = infer_stage_from_action({"text": text, "source_system_name": "Senate"}, bill_type="s")
    assert (finding.stage, finding.matcher) == ("committee", "reported")


def test_ladder_order_and_progress() -> None:
    """The ladder keeps its order and ``stage_progress`` runs 0.0 to 1.0; an unknown stage raises ``ValueError``."""
    assert [stage.key for stage in STAGES] == [
        "introduced",
        "committee",
        "calendared",
        "passed_chamber",
        "other_chamber",
        "passed_both",
        "conference",
        "cleared",
        "presented",
        "law",
    ]
    assert stage_index("law") == 9
    assert stage_progress("introduced") == 0.0
    assert stage_progress("law") == 1.0
    with pytest.raises(ValueError, match="unknown stage"):
        stage_progress("vetoed")


def test_rule_order_is_the_published_order() -> None:
    """``STAGE_RULES`` is read in the published order, law through introduced."""
    assert [rule.stage for rule in STAGE_RULES] == [
        "law",
        "presented",
        "cleared",
        "cleared",
        "conference",
        "passed_chamber",
        "other_chamber",
        "other_chamber",
        "calendared",
        "committee",
        "introduced",
    ]
    assert [rule.chambers is not None for rule in STAGE_RULES if rule.stage == "other_chamber"] == [False, True]
    # The second `cleared` rule is the other chamber's passage of the measure as it arrived.
    assert [rule.chambers is not None for rule in STAGE_RULES if rule.stage == "cleared"] == [False, True]
    # passed_both is a bill's state, read from both chambers' passages, never one action's rule.
    assert [rule.own_chamber for rule in STAGE_RULES if rule.chambers is not None] == [False, False, True]


def test_every_chamber_scoped_matcher_names_its_chamber() -> None:
    """A scoped rule states a chamber for each matcher it holds, and only one of the three it may say."""
    from spicy_docs.interpretation.bill_stage import HOUSE, SENATE, SOURCE_SYSTEM

    for rule in STAGE_RULES:
        if rule.chambers is not None:
            assert set(rule.chambers) == set(rule.matchers)
            assert set(rule.chambers.values()) <= {HOUSE, SENATE, SOURCE_SYSTEM}


def test_origin_chamber_is_read_from_every_bill_type() -> None:
    """The eight BILLSTATUS types each originate in one chamber, by the letter they begin with."""
    from spicy_docs.interpretation.bill_stage import ORIGIN_CHAMBERS
    from spicy_docs.sources.congress.bill_status import BILL_TYPES

    assert set(ORIGIN_CHAMBERS) == BILL_TYPES
    assert all(chamber == {"h": "House", "s": "Senate"}[kind[0]] for kind, chamber in ORIGIN_CHAMBERS.items())


def test_finding_names_the_rule_and_the_matcher() -> None:
    """A finding names the rule and matcher that fired and echoes the source text."""
    finding = infer_stage_from_text("Became Public Law No: 119-12.")
    assert (finding.rule, finding.matcher) == ("law", "became public law")
    assert finding.source_text == "Became Public Law No: 119-12."


def test_no_rule_fires_leaves_the_default_unattributed() -> None:
    """Text no rule matches falls to ``introduced`` with no rule or matcher attributed."""
    finding = infer_stage_from_text("Sponsor withdrew the measure.")
    assert (finding.stage, finding.rule, finding.matcher) == ("introduced", None, None)


# --- Correction 1: untruncated action text (fix ledger item 1) ---

# A real NDAA-class conference action whose only stage word sits past character
# 100, which is where sync-govinfo.ts:248 cut the status before inferring.
LONG_ACTION = (
    "Message on House action received in Senate and at desk: House amendment to Senate amendment "
    "to the bill, with an amendment in the nature of a substitute, agreed to by the Yeas and Nays, "
    "and the bill was then presented to President."
)


def test_truncating_to_100_characters_would_change_the_stage() -> None:
    """The long action reads as ``presented`` whole, but the same text cut at 100 characters falls to ``introduced``."""
    assert len(LONG_ACTION) > 100
    assert infer_stage_from_text(LONG_ACTION).stage == "presented"
    # The behaviour being corrected, shown rather than asserted about in prose:
    # cutting at 100 characters loses every stage word and falls to the floor.
    assert infer_stage_from_text(LONG_ACTION[:100]).stage == "introduced"


def test_infer_stage_reads_actions_whole_and_names_the_action() -> None:
    """``infer_stage`` reads whole action text and reports the matched action's index, date and text."""
    actions = (
        BillAction("Introduced in House", "2025-01-03", None, "Intro-H", None, None, None),
        BillAction(LONG_ACTION, "2025-07-01", None, None, None, None, None),
    )
    finding = infer_stage(actions)
    assert finding.stage == "presented"
    assert finding.action_index == 1
    assert finding.action_date == "2025-07-01"
    assert finding.source_text == LONG_ACTION


# The fold is the stage of the latest classified action. Referrals establish
# committee consideration, not a transition to the other chamber.
REFERRAL = "Referred to the House Committee on Ways and Means."
FOLD_CASES = [
    (("Introduced in House", REFERRAL, "Reported by the Committee on Ways and Means. H. Rept. 119-101."), "committee"),
    (("Introduced in House", REFERRAL, "Passed House by recorded vote: 217-212."), "passed_chamber"),
    (("Introduced in House", REFERRAL), "committee"),
]


@pytest.mark.parametrize(("actions", "expected"), FOLD_CASES)
def test_the_fold_takes_the_latest_classified_action(actions: tuple[str, ...], expected: str) -> None:
    """The fold returns the stage of the latest classified action, not the highest display stage."""
    assert infer_stage(actions).stage == expected


def test_display_order_is_not_progress_order() -> None:
    """``other_chamber`` outranks ``committee`` and ``passed_chamber`` in display order,
    while a referral alone establishes committee consideration.
    """
    # The disagreement the fold must not read as a ladder.
    assert stage_index("other_chamber") > stage_index("committee")
    assert stage_index("other_chamber") > stage_index("passed_chamber")
    assert infer_stage_from_text(REFERRAL).stage == "committee"


def test_an_unclassified_action_leaves_the_stage_alone() -> None:
    """An action no rule matches does not change the stage set by earlier classified actions."""
    actions = ("Introduced in House", REFERRAL, "Sponsor's remarks inserted in the Record.")
    assert infer_stage(actions).stage == "committee"


def test_enactment_is_terminal_and_a_later_star_print_does_not_demote_it() -> None:
    """A public law stays enacted; a later reprint supplies no new legislative stage."""
    assert infer_stage_from_text("Star Print ordered on the bill.").rule is None
    actions = (
        {"text": "Introduced in House", "actionDate": "2025-01-03"},
        {"text": "Became Public Law No: 119-21.", "actionDate": "2025-07-04"},
        {"text": "Star Print ordered on the bill.", "actionDate": "2025-07-09"},
    )
    finding = infer_stage(actions)
    assert (finding.stage, finding.action_index, finding.action_date) == ("law", 1, "2025-07-04")


def test_a_newest_first_list_reads_the_same_as_a_chronological_one() -> None:
    """The same actions in reversed order infer the same stage."""
    chronological = (
        {"text": "Introduced in House", "actionDate": "2025-01-03"},
        {"text": REFERRAL, "actionDate": "2025-01-04"},
        {"text": "Reported by the Committee on Ways and Means.", "actionDate": "2025-03-01"},
    )
    assert infer_stage(chronological).stage == "committee"
    assert infer_stage(tuple(reversed(chronological))).stage == "committee"


def test_an_undated_action_never_outranks_a_dated_one() -> None:
    """An action with no date cannot displace the stage of a dated action."""
    actions = (
        {"text": "Reported by the Committee on Ways and Means.", "actionDate": "2025-03-01"},
        {"text": REFERRAL},
    )
    assert infer_stage(actions).stage == "committee"


def test_bare_strings_and_an_action_without_text_are_both_accepted() -> None:
    """Bare strings and textless ``BillAction`` records are accepted, and an empty action list yields no rule."""
    assert infer_stage(("Introduced in House", "Reported by Committee")).stage == "committee"
    assert infer_stage((BillAction(None, "2025-01-03", None, None, None, None, None),)).stage == "introduced"
    assert infer_stage(()).rule is None


# --- Correction 2: one signed-date derivation (fix ledger item 2) ---

LAW_ACTIONS = (
    {"text": "Introduced in House", "actionDate": "2025-01-03", "actionCode": "Intro-H"},
    {"text": "Signed by President.", "actionDate": "2025-07-04", "actionCode": "E30000", "type": "President"},
    {"text": "Became Public Law No: 119-21.", "actionDate": "2025-07-04", "actionCode": "36000", "type": "BecameLaw"},
    {"text": "Star Print ordered on the bill.", "actionDate": "2025-07-09"},
)


def test_signed_date_comes_from_the_laws_field_and_the_coded_action() -> None:
    """The signed date comes from the laws entry and the coded became-law action, with rule and action code named."""
    finding = signed_date({"laws": [{"type": "Public Law", "number": "119-21"}], "actions": LAW_ACTIONS})
    assert finding.signed_date == "2025-07-04"
    assert finding.public_law_number == "119-21"
    assert finding.rule == "public_law_and_became_law_action"
    assert (finding.action_index, finding.action_code) == (2, "36000")


def test_a_later_action_does_not_suppress_the_signing_date() -> None:
    """The latest action being an unrelated star print does not suppress the signing date."""
    # congress-api.ts:245-252 keyed on latestAction, so the Star Print action
    # above -- the latest one -- returned no signed date at all.
    assert LAW_ACTIONS[-1]["text"] == "Star Print ordered on the bill."
    finding = signed_date({"laws": [{"type": "Public Law", "number": "119-21"}], "actions": LAW_ACTIONS})
    assert finding.signed_date == "2025-07-04"


def test_the_executive_became_law_code_is_accepted_too() -> None:
    """The executive ``E40000`` code also yields the signing date."""
    actions = ({"text": "Became Public Law No: 119-21.", "actionDate": "2025-07-04", "actionCode": "E40000"},)
    finding = signed_date({"laws": [{"type": "Public Law", "number": "119-21"}], "actions": actions})
    assert (finding.signed_date, finding.action_code) == ("2025-07-04", "E40000")


def test_no_public_law_entry_means_no_signing_date() -> None:
    """Without a public-law entry, the rule is ``no_public_law`` and no date or number is reported."""
    finding = signed_date({"laws": [], "actions": LAW_ACTIONS})
    assert (finding.signed_date, finding.public_law_number, finding.rule) == (None, None, "no_public_law")


def test_a_private_law_is_signed_too_but_has_no_public_law_number() -> None:
    """A private law's coded became-law action dates its signing as a public law's does; its number is not a public
    law number. BillTrax read only public-law numbers and the port kept that gate with no reason given, leaving all 16
    private laws of the 108th-119th undated (round 6)."""
    finding = signed_date({"laws": [{"type": "Private Law", "number": "119-3"}], "actions": LAW_ACTIONS})
    assert (finding.signed_date, finding.public_law_number, finding.rule) == (
        "2025-07-04",
        None,
        "private_law_and_became_law_action",
    )
    assert (finding.action_index, finding.action_code) == (2, "36000")


def test_a_private_law_without_a_coded_action_has_no_date() -> None:
    actions = ({"text": "Became Private Law No: 119-3.", "actionDate": "2026-03-26"},)
    finding = signed_date({"laws": [{"type": "Private Law", "number": "119-3"}], "actions": actions})
    assert (finding.signed_date, finding.public_law_number, finding.rule) == (None, None, "no_public_law")


def test_a_private_laws_signing_date_reads_the_publishers_document():
    """H.R. 3377 (119th) became Private Law 119-1 on 2026-03-26 (E40000 and the Library of Congress's 41000)."""
    from spicy_docs.interpretation.bill_stage import SIGNED_DATE_RULES

    status = parse_bill_status(
        (_SOURCE_CASES / "BILLSTATUS-119hr3377.xml").read_bytes(), identity=BillIdentity(119, "hr", 3377)
    )
    finding = signed_date(status)
    assert (finding.signed_date, finding.public_law_number, finding.rule) == (
        "2026-03-26",
        None,
        "private_law_and_became_law_action",
    )
    assert finding.rule in SIGNED_DATE_RULES


def test_a_public_law_without_a_coded_action_keeps_the_number_and_names_the_outcome() -> None:
    """A public law without a coded action keeps its number, reports no date, and names that outcome."""
    # Deliberately no fallback to a prose keyword scan: the count of this rule
    # is what would say a fallback is needed.
    actions = ({"text": "Became Public Law No: 119-21.", "actionDate": "2025-07-04"},)
    finding = signed_date({"laws": [{"type": "Public Law", "number": "119-21"}], "actions": actions})
    assert finding.signed_date is None
    assert finding.public_law_number == "119-21"
    assert finding.rule == "public_law_without_became_law_action"


@pytest.mark.parametrize(
    "text",
    [
        "Public Print",
        "Star Print ordered on the bill.",
        "Rule H. Res. 456 passed House.",
        "On motion to recommit Failed by the Yeas and Nays: 210 - 218.",
        "DEBATE - The House proceeded with one hour of debate on the question on passage.",
        "A report discussing Public Law 118-5 and signed by President statements.",
    ],
)
def test_printing_other_bills_and_procedural_votes_do_not_establish_success(text):
    assert infer_stage_from_text(text).rule is None


def test_an_executive_code_does_not_turn_a_real_veto_into_enactment():
    finding = infer_stage_from_action({"text": "Vetoed by President.", "actionCode": "E30000"})
    assert finding.stage == "vetoed"


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ({"actionCode": "36000"}, ("law", "became_law_code", "36000")),
        ({"actionCode": "E40000"}, ("law", "became_law_code", "E40000")),
        ({"type": "BecameLaw"}, ("law", "became_law_code", "BecameLaw")),
        ({"actionCode": "8000"}, ("passed_chamber", "action_code", "8000")),
        ({"actionCode": "17000"}, ("passed_chamber", "action_code", "17000")),
        ({"actionCode": "28000"}, ("presented", "action_code", "28000")),
        ({"actionCode": "E20000"}, ("presented", "action_code", "E20000")),
        # An unknown code manufactures nothing; the text decides.
        ({"actionCode": "H11100", "text": REFERRAL}, ("committee", "committee", "referred")),
        ({"actionCode": "H8D000"}, ("introduced", None, None)),
    ],
)
def test_only_qualified_publisher_codes_supply_an_event(action, expected):
    """The guide's enactment, passage and presentation codes stand on their own; other codes defer to text."""
    finding = infer_stage_from_action({"text": "Recorded action.", **action})
    assert (finding.stage, finding.rule, finding.matcher) == expected


@pytest.mark.parametrize(
    ("text", "stage"),
    [
        (
            "On motion to suspend the rules and pass the bill, as amended Agreed to by the Yeas and Nays: 400 - 20.",
            "passed_chamber",
        ),
        (
            "On motion to suspend the rules and agree to the resolution Failed by the Yeas and Nays: 250 - 170.",
            "failed",
        ),
        ("On passage Passed by recorded vote: 220 - 207 (Roll no. 123).", "passed_chamber"),
        ("On agreeing to the resolution Agreed to by voice vote.", "passed_chamber"),
        ("Failed of passage in Senate over veto by Yea-Nay Vote. 54 - 45.", "vetoed"),
    ],
)
def test_explicit_vote_results_decide_passage(text, stage):
    """A passage vote is read by its stated result, suspension votes included."""
    assert infer_stage_from_text(text).stage == stage


@pytest.mark.parametrize("text", ["Vetoed by President.", "Pocket Vetoed by President."])
def test_a_veto_names_the_phrase_it_matched(text):
    finding = infer_stage_from_text(text)
    assert (finding.stage, finding.matcher) == ("vetoed", text.lower().rstrip("."))


def test_failure_can_be_reconsidered_but_an_incomplete_override_keeps_the_veto():
    failed = {
        "text": "On motion to suspend the rules and pass the bill Failed by the Yeas and Nays: 200 - 230.",
        "actionDate": "2023-09-18",
    }
    assert infer_stage([failed]).stage == "failed"
    assert (
        infer_stage([failed, {"text": "Passed House by voice vote.", "actionDate": "2023-12-11"}]).stage
        == "passed_chamber"
    )
    actions = [
        {"text": "Vetoed by President.", "actionDate": "2020-12-23"},
        {"text": "Passed House over veto.", "actionDate": "2020-12-28"},
    ]
    assert infer_stage(actions).stage == "vetoed"
    actions.append({"text": "Became Public Law No: 116-283.", "actionDate": "2021-01-01"})
    assert infer_stage(actions).stage == "law"


SAME_DAY_CASES = [
    # Introduction and referral share a date and neither states a time.
    (("Introduced in House", REFERRAL), "committee"),
    # A timed House vote, then the untimed Senate receipt that followed it.
    (
        (
            {"text": "Passed House by recorded vote: 217-212.", "actionTime": "14:10:59"},
            {"text": "Received in the Senate."},
        ),
        "other_chamber",
    ),
    # An untimed introduction, then a timed agreement.
    (
        (
            {"text": "Introduced in House"},
            {"text": "On agreeing to the resolution Agreed to by voice vote.", "actionTime": "19:08:48"},
        ),
        "passed_chamber",
    ),
]


@pytest.mark.parametrize(("chronological", "expected"), SAME_DAY_CASES)
def test_one_days_actions_follow_the_list_order_the_caller_declares(chronological, expected):
    """The same day's actions are ordered by the list, read in the direction the caller states."""
    actions = [
        {"actionDate": "2023-01-09", **action}
        if isinstance(action, dict)
        else {"text": action, "actionDate": "2023-01-09"}
        for action in chronological
    ]
    assert infer_stage(actions).stage == expected
    assert infer_stage(actions[::-1], newest_first=True).stage == expected
    wrong_way_round = infer_stage(actions[::-1]).stage
    if expected == "passed_chamber":
        # Once passed, the stage holds: the introduction read as the later step cannot move it back.
        assert wrong_way_round == expected
    else:
        # Read the wrong way round, the earliest action wins: the direction is the caller's to state.
        assert wrong_way_round != expected


@pytest.mark.parametrize("stage", ["failed", "vetoed"])
def test_non_progress_outcomes_have_labels_but_no_false_progress_percentage(stage):
    assert stage in {item.key for item in OUTCOME_STAGES}
    assert stage not in STAGE_KEYS
    assert stage_index(stage) == -1
    with pytest.raises(ValueError, match="unknown stage"):
        stage_progress(stage)


def test_explicit_failure_beats_a_contradictory_passage_code():
    finding = infer_stage_from_action({"text": "Failed of passage in House.", "actionCode": "8000"})
    assert finding.stage == "failed"


_SOURCE_CASES = Path(__file__).parent / "fixtures" / "bill_stage"


@pytest.mark.parametrize("case", json.loads((_SOURCE_CASES / "provenance.json").read_text())["files"])
def test_official_billstatus_event_histories(case):
    """Each document reads its expected stage as ``bill_family`` reads it: its actions and its listed text versions."""
    status = parse_bill_status(
        (_SOURCE_CASES / case["file"]).read_bytes(),
        identity=BillIdentity(case["congress"], case["bill_type"], case["number"]),
    )
    bill_type, versions = case["bill_type"], status.text_versions
    for finding in (
        infer_stage(status.actions, newest_first=True, bill_type=bill_type, text_versions=versions),
        infer_stage(reversed(status.actions), bill_type=bill_type, text_versions=versions),
    ):
        assert finding.stage == case["expected_stage"]


def test_a_reported_senate_bill_on_its_own_calendar_reads_calendared():
    """S. 3062 (reported 2026-05-11, placed on the Senate calendar that day): `committee` under round 4's scope, which
    read no own-chamber placement; `calendared` since the owner added the rung (round 5)."""
    status = parse_bill_status(
        (_SOURCE_CASES / "BILLSTATUS-119s3062.xml").read_bytes(), identity=BillIdentity(119, "s", 3062)
    )
    finding = infer_stage(status.actions, newest_first=True, bill_type="s")
    assert (finding.stage, finding.matcher, finding.action_date) == (
        "calendared",
        "placed on senate legislative calendar",
        "2026-05-11",
    )
    assert finding.source_text.startswith("Placed on Senate Legislative Calendar under General Orders")


def test_the_stage_column_descriptions_name_every_literal_of_this_vocabulary():
    """The contract prose is a leaf and cannot import this module, so this binds the two: every stage key and
    outcome key, and the terminal literal ``law``, appear in both stage descriptions."""
    from spicy_docs.interpretation.bill_stage import LAW_STAGE, OUTCOME_STAGES, STAGE_KEYS
    from spicy_docs.schemas.bill_tables import BILL_ACTIONS, CONGRESS_BILLS

    for contract in (CONGRESS_BILLS, BILL_ACTIONS):
        prose = contract.descriptions["stage"]
        for key in (*STAGE_KEYS, *(stage.key for stage in OUTCOME_STAGES)):
            assert f"`{key}`" in prose, (contract.name, key)
        assert f"`{LAW_STAGE}`" in prose


# Round 5 (W5-3): a passed bill's stage never moves back, a motion's result is not passage, and a vitiated passage is
# undone. Each document below is the publisher's whole BILLSTATUS file (see the fixtures README).
def _status_actions(file: str, congress: int, bill_type: str, number: int):
    status = parse_bill_status((_SOURCE_CASES / file).read_bytes(), identity=BillIdentity(congress, bill_type, number))
    return status.actions


@pytest.mark.parametrize(
    ("file", "congress", "bill_type", "number", "stage", "matcher", "date"),
    [
        # The Senate committee's "Ordered to be reported" read `committee` after House passage and Senate receipt.
        ("BILLSTATUS-119hr7257.xml", 119, "hr", 7257, "other_chamber", "received in the senate", "2026-07-13"),
        # The House referral after Senate passage and the House's "Held at the desk" read `committee`.
        ("BILLSTATUS-119s1377.xml", 119, "s", 1377, "other_chamber", "held at the desk", "2026-06-15"),
        # The Senate's one action opens "Introduced in the Senate, ... passed"; the LoC code beside it states passage.
        ("BILLSTATUS-119s5600.xml", 119, "s", 5600, "passed_chamber", "17000", "2026-09-29"),
        # A motion to table the motion to reconsider the failed vote was "agreed to in Senate"; the vote failed.
        ("BILLSTATUS-119sjres49.xml", 119, "sjres", 49, "failed", "failed passage vote", "2025-04-30"),
        # A motion to proceed was "agreed to in Senate"; the resolution was never agreed to.
        ("BILLSTATUS-119sres520.xml", 119, "sres", 520, "introduced", "introduced", "2025-12-01"),
        # A House bill the Senate proceeded to (and never passed) is in the other chamber, not passed there.
        ("BILLSTATUS-115hr2579.xml", 115, "hr", 2579, "other_chamber", "motion to proceed", "2018-02-14"),
        # "Disagreed to in Senate" is the resolution failing (the LoC codes it 18000), not "agreed to in senate".
        ("BILLSTATUS-116sres333.xml", 116, "sres", 333, "failed", "failed passage vote", "2019-09-25"),
    ],
)
def test_a_passed_bill_never_moves_back_and_a_motion_is_not_passage(
    file, congress, bill_type, number, stage, matcher, date
):
    actions = _status_actions(file, congress, bill_type, number)
    for finding in (
        infer_stage(actions, newest_first=True, bill_type=bill_type),
        infer_stage(reversed(actions), bill_type=bill_type),
    ):
        assert (finding.stage, finding.matcher, finding.action_date) == (stage, matcher, date)


def test_a_star_print_after_both_chambers_agreed_does_not_move_the_resolution_back():
    """H.Con.Res. 14 (119th): the Senate's star print after the House agreed to the Senate amendment read `committee`.
    The House's agreement read `conference` from the "Resolving differences" category until round 6; it is the
    agreement that leaves both chambers with one text, so it reads `cleared`."""
    excerpt = json.loads((_SOURCE_CASES / "BILLSTATUS-119hconres14.actions.json").read_text())
    finding = infer_stage(excerpt["actions"], newest_first=True, bill_type="hconres")
    assert (finding.stage, finding.rule, finding.matcher, finding.action_date) == (
        "cleared",
        "cleared",
        "agreed to the other chamber's amendment",
        "2025-04-10",
    )
    assert finding.stage == excerpt["expected_stage"]
    assert infer_stage(excerpt["actions"][::-1], bill_type="hconres").stage == "cleared"


def test_a_vitiated_passage_is_undone_and_the_bill_reads_its_earlier_rung():
    """S. 94 (116th) passed the Senate, which vitiated the passage and postponed the bill: it reads its earlier rung,
    the calendar it was reported to (`committee` before round 5's `calendared` rung)."""
    actions = _status_actions("BILLSTATUS-116s94.xml", 116, "s", 94)
    finding = infer_stage(actions, newest_first=True, bill_type="s")
    assert (finding.stage, finding.matcher, finding.action_date) == (
        "calendared",
        "placed on senate legislative calendar",
        "2019-02-05",
    )


def test_a_vitiated_and_re_referred_bill_reads_committee_until_it_passes_again():
    """S. 734 (117th): passed 2022-08-02, vitiated and re-referred 2022-08-03, then passed again and sent to the House."""
    actions = _status_actions("BILLSTATUS-117s734.xml", 117, "s", 734)
    assert infer_stage(actions, newest_first=True, bill_type="s").stage == "other_chamber"
    # The same history as it stood after the re-referral: newest first, so drop every action before the referral.
    referral = next(
        i for i, a in enumerate(actions) if (a.text or "").startswith("Referred to the Committee on Health")
    )
    finding = infer_stage(actions[referral:], newest_first=True, bill_type="s")
    assert (finding.stage, finding.matcher) == ("committee", "referred")


def test_a_vitiation_undoes_only_its_own_chambers_passage():
    actions = [
        {"text": "Introduced in House", "actionCode": "1000", "actionDate": "2016-05-01"},
        {
            "text": "Passed/agreed to in House: On passage Passed by voice vote.",
            "actionCode": "8000",
            "actionDate": "2016-05-23",
        },
        {
            "text": "Received in the Senate and Read twice and referred to the Committee.",
            "actionDate": "2016-05-24",
            "source_system_name": "Senate",
        },
        {
            "text": "Passed/agreed to in Senate: Passed Senate without amendment.",
            "actionCode": "17000",
            "actionDate": "2016-12-05",
        },
        {"text": "Senate vitiated previous passage.", "actionDate": "2016-12-05", "source_system_name": "Senate"},
        {
            "text": "Returned to the Calendar. Calendar No. 675.",
            "actionDate": "2016-12-05",
            "source_system_name": "Senate",
        },
    ]
    finding = infer_stage(actions, bill_type="hr")
    # The House's coded passage still holds; the Senate's is undone, so its own calendar is the latest step.
    assert (finding.stage, finding.matcher, finding.source_text) == (
        "other_chamber",
        "calendar",
        "Returned to the Calendar. Calendar No. 675.",
    )


def test_on_a_coded_list_only_the_publishers_passage_code_holds_the_stage():
    """Where the list carries codes, text alone reads passage but does not hold it; uncoded, the text holds it."""
    coded = [
        {"text": "Introduced in Senate", "actionCode": "10000", "actionDate": "2025-01-10"},
        {
            "text": "Passed Senate without amendment by Voice Vote.",
            "actionDate": "2025-02-10",
            "source_system_name": "Senate",
        },
        {
            "text": "Read twice and referred to the Committee on Finance.",
            "actionDate": "2025-02-11",
            "source_system_name": "Senate",
        },
    ]
    assert infer_stage(coded, bill_type="s").stage == "committee"
    coded[1] = {**coded[1], "actionCode": None}
    coded.insert(
        2, {"text": "Passed/agreed to in Senate: Passed Senate.", "actionCode": "17000", "actionDate": "2025-02-10"}
    )
    assert infer_stage(coded, bill_type="s").stage == "passed_chamber"
    uncoded = ["Introduced in Senate", "Passed Senate without amendment.", "Referred to the House Committee."]
    assert infer_stage(uncoded, bill_type="s").stage == "passed_chamber"


@pytest.mark.parametrize(
    "text",
    [
        "Motion to proceed to consideration of measure agreed to in Senate by Unanimous Consent.",
        (
            "Motion to table the motion to reconsider the vote by which S.J. Res. 49 failed of passage agreed to in "
            "Senate by Yea-Nay Vote. 50 - 49."
        ),
        (
            "Motion by Senator Thune to reconsider the vote by which cloture on the motion to proceed to the measure "
            "was not invoked (Record Vote No. 39) agreed to in Senate by Yea-Nay Vote. 58 - 41."
        ),
        "Point of order raised in Senate with respect to the measure agreed to in Senate.",
    ],
)
def test_a_motions_or_point_of_orders_result_is_not_the_measures_passage(text):
    assert infer_stage_from_text(text).stage != "passed_chamber"
    assert infer_stage_from_text(text, origin_chamber="House", source_chamber="Senate").stage != "passed_chamber"


def test_a_senate_motion_to_proceed_on_a_house_bill_reads_the_other_chamber():
    text = "Motion to proceed to consideration of measure agreed to in Senate by Voice Vote."
    finding = infer_stage_from_text(text, origin_chamber="House", source_chamber="Senate")
    assert (finding.stage, finding.matcher) == ("other_chamber", "motion to proceed")


@pytest.mark.parametrize(
    ("text", "stage"),
    [
        ("Disagreed to in Senate by Yea-Nay Vote. 47 - 48. Record Vote Number: 305.", "failed"),
        (
            (
                "Under the order of 12/16/2011, having failed to achieve the required 60 votes in the affirmative, "
                "was disagreed to in Senate by Yea-Nay Vote. 43 - 56."
            ),
            "failed",
        ),
        # The report is disagreed to, not the measure: the conference rule keeps it.
        (
            (
                "Conference report disagreed to in House: On agreeing to the conference report Failed by the Yeas "
                "and Nays: 209 - 224 (Roll no. 598)."
            ),
            "conference",
        ),
        ("Resolution agreed to in Senate without amendment by Unanimous Consent.", "passed_chamber"),
    ],
)
def test_disagreed_to_is_not_agreed_to(text, stage):
    assert infer_stage_from_text(text).stage == stage


def test_a_veto_still_stands_and_a_failure_then_a_committee_step_reads_committee():
    vetoed = [
        {"text": "Passed/agreed to in House: Passed.", "actionCode": "8000", "actionDate": "2020-01-01"},
        {"text": "Vetoed by President.", "actionDate": "2020-02-01"},
        {"text": "Referred to the Committee on Rules.", "actionDate": "2020-02-02"},
    ]
    assert infer_stage(vetoed, bill_type="hr").stage == "vetoed"
    failed = [
        {
            "text": "On motion to suspend the rules and pass the bill Failed by the Yeas and Nays: 200 - 230.",
            "actionDate": "2023-09-18",
        },
        {"text": "Referred to the House Committee on the Judiciary.", "actionDate": "2023-09-19"},
    ]
    assert infer_stage(failed, bill_type="hr").stage == "committee"


def _published_version_rows(status, source):
    """The ``bill_versions`` rows the provider's own shaper publishes for a document's listed printings, as one source."""
    from spicy_docs.interpretation.bill_family import BillVersionCapture, EngineStamp, build_bill_printings
    from spicy_docs.sources.congress.bill_versions import printing_version_code

    captures = [
        BillVersionCapture(version=version, version_code=printing_version_code(version), source=source)
        for version in status.text_versions
        if version.type
    ]
    engine = EngineStamp(name="deltatrack", version="0.1.0", revision="0" * 40)
    return build_bill_printings(status.identity, captures, engine=engine, diff=False).bill_versions


@pytest.mark.parametrize("case", json.loads((_SOURCE_CASES / "provenance.json").read_text())["files"])
def test_published_action_rows_read_the_same_as_the_billstatus_actions(case):
    """A mapping shaped like a published ``bill_actions`` row (``action_text``, not ``text``) reads the same stage as
    the BILLSTATUS actions it was shaped from, as the docstring promises (round 5, DRY B1): a host re-deriving a
    held bill's stage passes its published rows as they are -- and its published ``bill_versions`` rows for the text
    versions, listed (``congress``) or with their body read (``govinfo``)."""
    from spicy_docs.schemas.bill_tables import shape_bill_action

    bill_type = case["bill_type"]
    identity = BillIdentity(case["congress"], bill_type, case["number"])
    status = parse_bill_status((_SOURCE_CASES / case["file"]).read_bytes(), identity=identity)
    rows = [
        shape_bill_action(
            identity,
            action,
            action_index=index,
            is_latest=False,
            stage=infer_stage_from_action(action, bill_type=bill_type),
        )
        for index, action in enumerate(status.actions)
    ]
    assert all("text" not in row and "action_text" in row for row in rows)
    direct = infer_stage(status.actions, newest_first=True, bill_type=bill_type, text_versions=status.text_versions)
    for source in ("congress", "govinfo"):
        versions = _published_version_rows(status, source)
        assert all("type" not in row and "label" in row for row in versions)
        published = infer_stage(rows, newest_first=True, bill_type=bill_type, text_versions=versions)
        assert published == direct
        assert published.stage == case["expected_stage"]


# Round 5, owner decision: the `calendared` and `passed_both` rungs; round 6, owner decision: the `cleared` rung.
@pytest.mark.parametrize(
    ("file", "bill_type", "number", "stage", "matcher", "date"),
    [
        # Passed the House (8000), then the Senate "with an amendment" the House has not agreed to (17000).
        ("BILLSTATUS-119hr2400.xml", "hr", 2400, "passed_both", "17000", "2026-09-30"),
        # Passed the House, then the Senate "without amendment": `passed_both` in round 5, one text since round 6.
        ("BILLSTATUS-119hr952.xml", "hr", 952, "cleared", "passed senate without amendment", "2026-09-22"),
        # Passed the Senate, then the House on a motion "to suspend the rules and pass the bill", not "as amended".
        ("BILLSTATUS-119s2403.xml", "s", 2403, "cleared", "suspend the rules and pass", "2026-09-16"),
        ("BILLSTATUS-119hconres11.xml", "hconres", 11, "cleared", "passed senate without amendment", "2025-02-19"),
        # Reported, then placed on the House's own Union Calendar: read `committee` before.
        ("BILLSTATUS-119hr1013.xml", "hr", 1013, "calendared", "placed on the union calendar", "2025-11-28"),
        # Placed on the Senate Legislative Calendar under Rule XIV, unreported: read `introduced` before.
        ("BILLSTATUS-119s4378.xml", "s", 4378, "calendared", "placed on senate legislative calendar", "2026-04-27"),
    ],
)
def test_the_calendared_passed_both_and_cleared_rungs_read_the_publishers_documents(
    file, bill_type, number, stage, matcher, date
):
    actions = _status_actions(file, 119, bill_type, number)
    for finding in (
        infer_stage(actions, newest_first=True, bill_type=bill_type),
        infer_stage(reversed(actions), bill_type=bill_type),
    ):
        assert (finding.stage, finding.matcher, finding.action_date) == (stage, matcher, date)
    if stage in ("passed_both", "cleared"):
        assert finding.rule == stage


def test_passed_both_reads_text_on_an_uncoded_list_and_codes_on_a_coded_one():
    uncoded = [
        "Introduced in House",
        "Passed House by recorded vote: 217-212.",
        "Received in the Senate.",
        "Passed Senate with an amendment by Voice Vote.",
    ]
    finding = infer_stage(uncoded, bill_type="hr")
    assert (finding.stage, finding.matcher, finding.action_index) == ("passed_both", "passed senate", 3)
    # Passed "without amendment", the House's text is the Senate's too (round 6).
    uncoded[3] = "Passed Senate without amendment by Voice Vote."
    finding = infer_stage(uncoded, bill_type="hr")
    assert (finding.stage, finding.matcher, finding.action_index) == ("cleared", "passed senate without amendment", 3)
    coded = [
        {"text": "Introduced in House", "actionCode": "1000", "actionDate": "2026-01-01"},
        {"text": "Passed/agreed to in House: Passed.", "actionCode": "8000", "actionDate": "2026-01-02"},
        {"text": "Received in the Senate.", "actionDate": "2026-01-03", "source_system_name": "Senate"},
        {"text": "Passed Senate with an amendment.", "actionDate": "2026-01-04", "source_system_name": "Senate"},
    ]
    # The Senate states passage only in its text: on a coded list the codes decide, so the House's passage alone holds.
    assert infer_stage(coded, bill_type="hr").stage == "passed_chamber"
    coded.append({"text": "Passed/agreed to in Senate: Passed.", "actionCode": "17000", "actionDate": "2026-01-04"})
    assert infer_stage(coded, bill_type="hr").stage == "passed_both"


def test_a_later_rung_or_an_outcome_outranks_passed_both_and_a_vitiation_undoes_it():
    both = [
        {"text": "Passed/agreed to in House: Passed.", "actionCode": "8000", "actionDate": "2026-01-02"},
        {"text": "Passed/agreed to in Senate: Passed.", "actionCode": "17000", "actionDate": "2026-01-04"},
    ]
    assert infer_stage(both, bill_type="hr").stage == "passed_both"
    presented = [*both, {"text": "Presented to President.", "actionCode": "28000", "actionDate": "2026-01-06"}]
    assert infer_stage(presented, bill_type="hr").stage == "presented"
    vetoed = [*both, {"text": "Vetoed by President.", "actionDate": "2026-01-08"}]
    assert infer_stage(vetoed, bill_type="hr").stage == "vetoed"
    vitiated = [
        *both,
        {"text": "Senate vitiated previous passage.", "actionDate": "2026-01-05", "source_system_name": "Senate"},
    ]
    assert infer_stage(vitiated, bill_type="hr").stage == "passed_chamber"


def test_calendared_holds_below_passage_and_never_lowers_a_passed_bill():
    calendared = [
        {"text": "Introduced in Senate", "actionCode": "10000", "actionDate": "2026-01-01"},
        {
            "text": "Placed on Senate Legislative Calendar under General Orders. Calendar No. 1.",
            "actionDate": "2026-01-02",
            "source_system_name": "Senate",
        },
    ]
    assert infer_stage(calendared, bill_type="s").stage == "calendared"
    passed = [
        *calendared,
        {"text": "Passed/agreed to in Senate: Passed.", "actionCode": "17000", "actionDate": "2026-01-03"},
    ]
    assert infer_stage(passed, bill_type="s").stage == "passed_chamber"
    # Placed on its own calendar again after passing (a motion to reconsider, say): the passage holds.
    again = [*passed, {**calendared[1], "actionDate": "2026-01-04"}]
    assert infer_stage(again, bill_type="s").stage == "passed_chamber"
    # The Discharge Calendar and the bare "calendar" stay out of the rung in the own chamber.
    for text in ("Placed on the Discharge Calendar.", "Returned to the Calendar. Calendar No. 9."):
        assert (
            infer_stage_from_action({"text": text, "source_system_name": "House floor actions"}, bill_type="hr").rule
            is None
        )


# --- Round 6: a mention is not an event (rule F) and the `cleared` rung ---

ASSUMING_SPONSORSHIP = (
    "ASSUMING FIRST SPONSORSHIP - Mr. Jackson (IL) asked unanimous consent that he may hereafter be considered as the "
    "first sponsor of H.R. 1114, a bill originally introduced by Representative Cherfilus-McCormick, for the purpose "
    "of adding cosponsors and requesting reprintings pursuant to clause 7 of rule XII. Agreed to without objection."
)
RULES_COMMITTEE_RESOLUTION = (
    "Rules Committee Resolution H. Res. 1333 Reported to House. Rule provides for consideration of H.R. 8646, H.R. "
    "7726, H.R. 7892 and H.R. 8872. The resolution provides for consideration of H.R. 8646 under a structured rule and "
    "H.R. 7726, H.R. 7892, and H.R. 8872 under a closed rule, with one hour of general debate on each bill. The "
    "resolution provides for one motion to recommit on each bill."
)


@pytest.mark.parametrize(
    "text",
    [
        ASSUMING_SPONSORSHIP,
        RULES_COMMITTEE_RESOLUTION,
        (
            "Considered under suspension of the rules. (consideration: CR H5188-5193; text of measure as reported in "
            "House: CR H5188)"
        ),
        "Considered as privileged matter. (consideration: CR H5445-5446; text of measure as introduced: CR H5445)",
        "The resolution waives clause 6(a) of rule XIII against resolutions reported from the Rules Committee.",
        "The rule provides for consideration of the conference report to accompany H.R. 2.",
        "Star Print ordered on the reported bill.",
        "Sponsor introductory remarks on measure. (CR S2732)",
    ],
)
def test_a_mention_is_not_an_event(text):
    """Taking over the sponsorship of a bill "originally introduced" by another, a floor action citing the text "as
    reported" or "as introduced", a special rule's report or description and a star print name an introduction, a
    report or a conference without being one (round 6, 196 of 266 measured movers)."""
    assert infer_stage_from_text(text).rule is None


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        # A special rule's report (H1L210), adoption (H1L220) or description (H12700) is the rule's step.
        ({"text": RULES_COMMITTEE_RESOLUTION, "actionCode": "H1L210"}, None),
        ({"text": "H. Res. 5 passed House.", "actionCode": "H1L220"}, None),
        (
            {
                "text": "The resolution provides for consideration of the conference report to accompany H.R. 2.",
                "actionCode": "H12700",
            },
            None,
        ),
        # A floor statement (H8D000) or consideration (H30000) is no introduction or report, whatever it quotes.
        ({"text": ASSUMING_SPONSORSHIP, "actionCode": "H8D000"}, None),
        (
            {
                "text": "Considered as privileged matter. (consideration: CR H4882; text as reported in House: CR H4882)",
                "actionCode": "H30000",
            },
            None,
        ),
        # The publisher's own introduction, referral and report codes still read their rung by the text's matcher.
        ({"text": "Introduced in House", "actionCode": "Intro-H"}, ("introduced", "introduced")),
        ({"text": REFERRAL, "actionCode": "H11100"}, ("committee", "referred")),
        (
            {"text": "Reported by the Committee on Ways and Means. H. Rept. 119-101.", "actionCode": "5000"},
            ("committee", "reported"),
        ),
        # An uncoded action (the Senate's own entries) is read from its text.
        (
            {"text": "Read twice and referred to the Committee on Finance.", "source_system_name": "Senate"},
            ("committee", "referred"),
        ),
    ],
)
def test_a_publisher_code_names_the_event_before_the_text(action, expected):
    finding = infer_stage_from_action(action, bill_type="hr")
    if expected is None:
        assert finding.rule is None
    else:
        assert (finding.stage, finding.matcher) == expected


def test_the_stage_reads_its_codes_where_bill_actions_lists_them():
    """``bill_actions`` imports this module, so it cannot be imported back; this binds the two code lists instead."""
    from spicy_docs.interpretation import bill_stage
    from spicy_docs.interpretation.bill_actions import BILLSTATUS_ACTION_CODES

    def listed(*rows):
        return {entry.code for row in rows for entry in BILLSTATUS_ACTION_CODES[row]}

    assert listed("introduced") <= bill_stage.RUNG_CODES["introduced"]
    assert listed("referred", "reported") <= bill_stage.RUNG_CODES["committee"]
    assert listed("rule_for_consideration") <= bill_stage.SPECIAL_RULE_CODES


# Each: the publisher's whole document, the reading, and the action it was read from.
@pytest.mark.parametrize(
    ("file", "congress", "bill_type", "number", "stage", "matcher", "date"),
    [
        # Taking over the sponsorship (H8D000) of a bill "originally introduced" by another read `introduced`.
        ("BILLSTATUS-119hr1114.xml", 119, "hr", 1114, "committee", "referred", "2025-02-07"),
        # H. Res. 1333's report (H1L210) "Reported to House" after the bill's own placement read `committee`.
        ("BILLSTATUS-119hr8872.xml", 119, "hr", 8872, "calendared", "placed on the union calendar", "2026-05-29"),
        # "Star Print ordered on the reported bill." after the placement read `committee`.
        ("BILLSTATUS-119s314.xml", 119, "s", 314, "calendared", "placed on senate legislative calendar", "2025-04-28"),
        # The day's report is listed above its own placement: a report after a placement does not lower it.
        ("BILLSTATUS-119hr744.xml", 119, "hr", 744, "calendared", "placed on the union calendar", "2025-10-03"),
        # Guards: a referral of the bill after a placement lowers it (sequential, by unanimous consent, re-referred).
        ("BILLSTATUS-119s1602.xml", 119, "s", 1602, "committee", "reported", "2026-03-20"),
        ("BILLSTATUS-117s1364.xml", 117, "s", 1364, "committee", "referred", "2021-11-02"),
        # 108-s-1781: the referral by unanimous consent is listed after the same day's placement, and it stands.
        ("BILLSTATUS-108s1781.xml", 108, "s", 1781, "committee", "referred", "2003-10-24"),
        # A subcommittee referral after the placement is the committee's own business: the bill stays on the calendar.
        ("BILLSTATUS-118hr2640.xml", 118, "hr", 2640, "calendared", "placed on the union calendar", "2023-05-05"),
        # The Senate agreed to the House amendment ("Resolving differences", 20500): one text, not a conference.
        ("BILLSTATUS-119s240.xml", 119, "s", 240, "cleared", "agreed to the other chamber's amendment", "2026-09-24"),
        ("BILLSTATUS-119s283.xml", 119, "s", 283, "cleared", "agreed to the other chamber's amendment", "2026-09-24"),
    ],
)
def test_round_6_stage_readings_of_the_publishers_documents(file, congress, bill_type, number, stage, matcher, date):
    actions = _status_actions(file, congress, bill_type, number)
    for finding in (
        infer_stage(actions, newest_first=True, bill_type=bill_type),
        infer_stage(reversed(actions), bill_type=bill_type),
    ):
        assert (finding.stage, finding.matcher, finding.action_date) == (stage, matcher, date)


@pytest.mark.parametrize("file", sorted(path.name for path in _SOURCE_CASES.glob("*.actions.json")))
def test_billstatus_action_excerpts_read_their_expected_stage(file):
    """The documents kept as action excerpts for size (each records the whole document's URL, size and SHA-256):
    H.R. 3944 (119th, the House requested a conference), S. 1383 (119th, the House's amendment pending in the
    Senate), H.J.Res. 31 (116th, enacted) and H.Con.Res. 14 (119th)."""
    excerpt = json.loads((_SOURCE_CASES / file).read_text())
    bill_type = excerpt["bill_type"]
    assert infer_stage(excerpt["actions"], newest_first=True, bill_type=bill_type).stage == excerpt["expected_stage"]
    assert infer_stage(excerpt["actions"][::-1], bill_type=bill_type).stage == excerpt["expected_stage"]


def test_both_chambers_agreeing_to_a_conference_report_clears_the_measure():
    """H.J.Res. 31 (116th): the Senate agreed to the conference report (23000), then the House (21000); before its
    presentation the measure read `conference`, from the House floor's own record of the vote."""
    excerpt = json.loads((_SOURCE_CASES / "BILLSTATUS-116hjres31.actions.json").read_text())
    presented = next(i for i, a in enumerate(excerpt["actions"]) if a["text"] == "Presented to President.")
    before = excerpt["actions"][presented + 2 :]
    finding = infer_stage(before, newest_first=True, bill_type="hjres")
    assert (finding.stage, finding.rule, finding.matcher, finding.action_date) == (
        "cleared",
        "cleared",
        "21000",
        "2019-02-14",
    )
    assert finding.source_text.startswith("Conference report agreed to in House")
    assert infer_stage(before[::-1], bill_type="hjres").stage == "cleared"
    # One chamber's agreement alone is still a conference.
    senate_only = [
        a for a in before if a["action_code"] != "21000" and a["source_system_name"] != "House floor actions"
    ]
    assert infer_stage(senate_only, newest_first=True, bill_type="hjres").stage == "conference"


def test_the_library_of_congresss_cleared_for_white_house_reads_cleared():
    """S. 3186 (111th): the House passed it "On passage" (wording that names no amendment either way); the Library of
    Congress then recorded "Cleared for White House." (109th-111th only)."""
    actions = _status_actions("BILLSTATUS-111s3186.xml", 111, "s", 3186)
    cleared = next(i for i, a in enumerate(actions) if a.text == "Cleared for White House.")
    finding = infer_stage(actions[cleared:], newest_first=True, bill_type="s")
    assert (finding.stage, finding.matcher, finding.action_date) == ("cleared", "cleared for white house", "2010-03-25")
    # Without that statement the House's "On passage Passed" leaves both chambers' passages, not one text.
    assert infer_stage(actions[cleared + 1 :], newest_first=True, bill_type="s").stage == "passed_both"


AGREES_SENATE = (
    "Resolving differences -- Senate actions: Senate agreed to the House amendment to S. 240 by Unanimous Consent."
)
AGREES_HOUSE = (
    "Resolving differences -- House actions: On motion that the House agree to the Senate amendment Agreed to by the "
    "Yeas and Nays: 216 - 214 (Roll no. 100)."
)


@pytest.mark.parametrize(
    ("text", "stage"),
    [
        (AGREES_SENATE, "cleared"),
        (AGREES_HOUSE, "cleared"),
        (
            (
                "Resolving differences -- House actions: Pursuant to the provisions of H. Res. 456, the House is "
                "considered to have agreed to the Senate amendment."
            ),
            "cleared",
        ),
        (
            (
                "Resolving differences -- House actions: Pursuant to the provisions of H. Res. 1531 the House agreed "
                "to the Senate amendment."
            ),
            "cleared",
        ),
        (
            (
                "Resolving differences -- Senate actions: Senate receded from its amendment to the measure by Yea-Nay "
                "Vote. 81 - 13."
            ),
            "cleared",
        ),
        (
            (
                "Resolving differences -- Senate actions: Senate concurred in the House amendment to the Senate "
                "amendment to the House amendment to the Senate amendment Yea-Nay Vote. 68 - 29."
            ),
            "cleared",
        ),
        # A further amendment, part of the other chamber's amendment, a failed motion (the motion fails, not the
        # measure) or a disagreement: not one text.
        (
            (
                "Resolving differences -- House actions: On motion that the House agree with an amendment to the "
                "Senate amendment Agreed to by recorded vote: 217 - 212 (Roll no. 991)."
            ),
            "introduced",
        ),
        (
            (
                "Resolving differences -- Senate actions: Senate concurred in the House amendment to S. 756 with an "
                "amendment (SA 4108) by Yea-Nay Vote. 87 - 12."
            ),
            "introduced",
        ),
        (
            (
                "Resolving differences -- House actions: On motion to agree to section 512 of the Senate amendment "
                "Agreed to by the Yeas and Nays: 279 - 147 (Roll no. 277)."
            ),
            "introduced",
        ),
        (
            (
                "Resolving differences -- House actions: On motion that the House suspend the rules and agree to the "
                "Senate amendment Failed by the Yeas and Nays: (2/3 required): 212 - 131 (Roll no. 654)."
            ),
            "introduced",
        ),
        (
            (
                "Resolving differences -- Senate actions: Senate agreed to the House amendment to the title by "
                "Unanimous Consent."
            ),
            "introduced",
        ),
        (
            "Motion by Senator Thune to concur in the House amendment to S. 1383 made in Senate. (CR S1067)",
            "introduced",
        ),
        (
            (
                "Resolving differences -- House actions: On motion that the House disagree to the Senate amendment "
                "Agreed to by the Yeas and Nays: 272 - 150 (Roll no. 473)."
            ),
            "introduced",
        ),
        # One of several numbered amendments (110-hr-2642: No. 2 still in dispute), a division, the House's own.
        (
            (
                "Resolving differences -- Senate actions: Senate agreed to the House Amendment No. 1 to the Senate "
                "amendment by Unanimous Consent."
            ),
            "introduced",
        ),
        (
            (
                "Resolving differences -- Senate actions: Senate agreed to amendments of the House, striking titles VI "
                "through XI, to the Senate amendment by Voice Vote."
            ),
            "introduced",
        ),
        (
            "On motion to agree to the House amendments en gros Agreed to by recorded vote: 363 - 64 (Roll no. 623).",
            "introduced",
        ),
        # The House's conference request is a conference; the category it is filed under is not.
        (
            (
                "Resolving differences -- House actions: On motion that the House disagree to the Senate amendment, "
                "and request a conference Agreed to by voice vote."
            ),
            "conference",
        ),
        (
            (
                "Resolving differences -- House actions: On motion that the House instruct conferees Failed by the "
                "Yeas and Nays: 211 - 213 (Roll no. 263)."
            ),
            "introduced",
        ),
    ],
)
def test_an_agreement_to_the_other_chambers_amendment_clears_and_the_category_alone_classifies_nothing(text, stage):
    assert infer_stage_from_text(text).stage == stage


@pytest.mark.parametrize(
    ("text", "system", "bill_type", "stage"),
    [
        # The other chamber passing the measure as it arrived: the Senate says "without amendment"...
        ("Passed Senate without amendment by Unanimous Consent.", "Senate", "hr", "cleared"),
        (
            (
                "Passed/agreed to in Senate: Passed Senate, under the order of 12/20/2024, having achieved 60 votes in "
                "the affirmative, without amendment by Yea-Nay Vote. 85 - 11."
            ),
            "Library of Congress",
            "hr",
            "cleared",
        ),
        (
            (
                "Passed/agreed to in Senate: Received in the Senate, read twice, considered, read the third time, and "
                "passed without amendment by Unanimous Consent."
            ),
            "Library of Congress",
            "hjres",
            "cleared",
        ),
        (
            (
                "Received in the Senate, read twice, considered, read the third time, and passed without amendment by "
                "Unanimous Consent."
            ),
            "Senate",
            "hr",
            "cleared",
        ),
        # ...the House names the text it passes in its suspension motion.
        (
            "Passed/agreed to in House: On motion to suspend the rules and pass the bill Agreed to by voice vote.",
            "Library of Congress",
            "s",
            "cleared",
        ),
        (
            "On motion to suspend the rules and agree to the resolution Agreed to by voice vote.",
            "House floor actions",
            "sconres",
            "cleared",
        ),
        # Its own chamber's passage "without amendment" (no committee amendment) is a first passage.
        ("Passed Senate without amendment by Unanimous Consent.", "Senate", "s", "passed_chamber"),
        (
            "Passed/agreed to in House: On motion to suspend the rules and pass the bill Agreed to by voice vote.",
            "Library of Congress",
            "hr",
            "passed_chamber",
        ),
        # An amendment, or wording that states none either way, leaves the text open.
        ("Passed Senate with an amendment by Unanimous Consent.", "Senate", "hr", "passed_chamber"),
        (
            (
                "Passed/agreed to in Senate: Resolution agreed to in Senate without amendment and an amended preamble "
                "by Unanimous Consent."
            ),
            "Library of Congress",
            "hconres",
            "passed_chamber",
        ),
        (
            (
                "Passed/agreed to in House: On motion to suspend the rules and pass the bill, as amended Agreed to by "
                "voice vote."
            ),
            "Library of Congress",
            "s",
            "passed_chamber",
        ),
        (
            "Passed/agreed to in House: On passage Passed without objection.",
            "Library of Congress",
            "s",
            "passed_chamber",
        ),
        (
            (
                "Committee on Homeland Security and Governmental Affairs. Ordered to be reported without amendment "
                "favorably."
            ),
            "Senate",
            "hr",
            "committee",
        ),
    ],
)
def test_the_second_chamber_passing_the_text_it_received_clears_the_measure(text, system, bill_type, stage):
    assert infer_stage_from_action({"text": text, "source_system_name": system}, bill_type=bill_type).stage == stage


def test_cleared_holds_against_a_lower_reading_and_needs_both_passages():
    both = [
        {"text": "Passed/agreed to in House: Passed.", "actionCode": "8000", "actionDate": "2026-01-02"},
        {
            "text": "Passed/agreed to in Senate: Passed Senate without amendment by Unanimous Consent.",
            "actionCode": "17000",
            "actionDate": "2026-01-04",
        },
    ]
    finding = infer_stage(both, bill_type="hr")
    assert (finding.stage, finding.rule, finding.matcher) == ("cleared", "cleared", "passed senate without amendment")
    # An enrollment message or a later conference statement after it does not lower it; presentation outranks it.
    later = [{"text": "Message on Senate action sent to the House. (Enrolled.)", "actionDate": "2026-01-05"}]
    assert infer_stage([*both, *later], bill_type="hr").stage == "cleared"
    presented = [{"text": "Presented to President.", "actionCode": "28000", "actionDate": "2026-01-06"}]
    assert infer_stage([*both, *presented], bill_type="hr").stage == "presented"
    # A vitiated Senate passage undoes the clearing with it.
    vitiated = [
        {"text": "Senate vitiated previous passage.", "actionDate": "2026-01-05", "source_system_name": "Senate"}
    ]
    assert infer_stage([*both, *vitiated], bill_type="hr").stage == "passed_chamber"
    # On a coded list the Library of Congress's passage codes decide: the Senate's text alone clears nothing.
    text_only = [
        both[0],
        {"text": "Passed Senate without amendment.", "actionDate": "2026-01-04", "source_system_name": "Senate"},
    ]
    assert infer_stage(text_only, bill_type="hr").stage == "passed_chamber"
    # A bill that passed one chamber only never reads `cleared`, whatever a later action says.
    one = [both[0], {"text": AGREES_SENATE, "actionCode": "20500", "actionDate": "2026-01-09"}]
    assert infer_stage(one, bill_type="hr").stage == "passed_chamber"


# --- Round 6 follow-up (owner decision, 2026-10-05): an enrolled text the BILLSTATUS document lists clears a measure ---

#: The reading that rests on the listing, not on an action: the version's code and its type as the publisher states
#: them, and no action index or date.
ENROLLED_TEXT_FINDING = StageFinding("cleared", "enrolled_text_listed", "enrolled-bill", "Enrolled Bill", None, None)


def _document(file: str, congress: int, bill_type: str, number: int):
    return parse_bill_status((_SOURCE_CASES / file).read_bytes(), identity=BillIdentity(congress, bill_type, number))


@pytest.mark.parametrize(
    ("file", "congress", "bill_type", "number", "matcher", "date"),
    [
        # The House agreed to the Senate's concurrent resolution "without objection", which names no amendment either
        # way: 132 Senate concurrent resolutions of the 108th-119th read `passed_both` so, although GPO enrolled them.
        ("BILLSTATUS-119sconres29.xml", 119, "sconres", 29, "8000", "2026-04-20"),
        # The Senate agreed "with an amendment"; no action states the House's agreement to it, the enrolled text does.
        ("BILLSTATUS-108hconres259.xml", 108, "hconres", 259, "17000", "2003-08-01"),
        # The Senate agreed "without amendment and an amended preamble", then vitiated the preamble's amendment.
        ("BILLSTATUS-110hconres20.xml", 110, "hconres", 20, "17000", "2007-03-15"),
    ],
)
def test_an_enrolled_text_the_document_lists_clears_a_measure_both_chambers_passed(
    file, congress, bill_type, number, matcher, date
):
    status = _document(file, congress, bill_type, number)
    # A caller that supplies no text versions gets the reading of the actions alone, as before.
    alone = infer_stage(status.actions, newest_first=True, bill_type=bill_type)
    assert (alone.stage, alone.matcher, alone.action_date) == ("passed_both", matcher, date)
    assert infer_stage(status.actions, newest_first=True, bill_type=bill_type, text_versions=()) == alone
    listed = infer_stage(status.actions, newest_first=True, bill_type=bill_type, text_versions=status.text_versions)
    assert listed == ENROLLED_TEXT_FINDING
    assert infer_stage(status.actions[::-1], bill_type=bill_type, text_versions=status.text_versions) == listed


def test_an_enrolled_text_listed_for_a_simple_resolution_is_no_agreement_of_both_chambers():
    """H. Res. 798 (116th) appointed the managers of an impeachment trial: the House agreed to it, the Senate received
    it, and BILLSTATUS lists an "Enrolled Bill" printing of it (and of the articles, H. Res. 755). The Senate does not
    agree to a House resolution, so the listing raises only `passed_both`, which needs both chambers' passages."""
    status = _document("BILLSTATUS-116hres798.xml", 116, "hres", 798)
    assert listed_enrolled_text(status.text_versions) is not None
    finding = infer_stage(status.actions, newest_first=True, bill_type="hres", text_versions=status.text_versions)
    assert (finding.stage, finding.matcher) == ("other_chamber", "received in the senate")


def test_a_measure_its_actions_read_cleared_or_later_keeps_their_reading():
    """S. 240 (119th, the Senate agreed to the House amendment) and S. 3186 (111th, enacted) list an enrolled text too;
    the action that cleared or enacted them says more than the listing does."""
    for file, congress, number, stage in (
        ("BILLSTATUS-119s240.xml", 119, 240, "cleared"),
        ("BILLSTATUS-111s3186.xml", 111, 3186, "law"),
    ):
        status = _document(file, congress, "s", number)
        assert listed_enrolled_text(status.text_versions) is not None
        alone = infer_stage(status.actions, newest_first=True, bill_type="s")
        assert alone.stage == stage
        assert (
            infer_stage(status.actions, newest_first=True, bill_type="s", text_versions=status.text_versions) == alone
        )


@pytest.mark.parametrize(
    ("version", "listed"),
    [
        (BillTextVersion("Enrolled Bill", "", (), None), True),
        # A published bill_versions row: listed with no body read (congress), or with its body read (govinfo).
        ({"label": "Enrolled Bill", "source": "congress", "version_date": ""}, True),
        ({"label": "Enrolled Bill", "source": "govinfo", "version_date": ""}, True),
        # A PDF twin and an upload are rows the BILLSTATUS list does not name (congress_bills.version_count).
        ({"label": "Enrolled Bill", "source": "govinfo-pdf", "version_date": ""}, False),
        ({"label": "Enrolled Bill", "source": "upload", "version_date": ""}, False),
        (BillTextVersion("Engrossed in House", "2026-01-02T05:00:00Z", (), None), False),
        (BillTextVersion("Public Law", "2026-01-30T04:59:59Z", (), None), False),
        (BillTextVersion(None, None, (), None), False),
        ({"label": "", "source": "congress", "version_date": ""}, False),
    ],
)
def test_one_function_says_whether_a_listing_names_an_enrolled_text(version, listed):
    assert (listed_enrolled_text([version]) is version) is listed


#: A ``printing_id`` of spicy-regs' native ``bill_versions``, which has no ``source`` column: ``printing:`` and a
#: SHA-256 over the row's bill, version code and source (here 119-sconres-29, enrolled-bill, govinfo). The row's key,
#: not its source: the host recovers the source by matching the key against each source's.
NATIVE_PRINTING_ID = "printing:8e57b369ae69518dafaef1fab68f93ccf48dc06968666e7c25b2d2beaf5af5a9"


@pytest.mark.parametrize(
    "row",
    [
        {"label": "Enrolled Bill", "version_date": ""},
        {"label": "Enrolled Bill", "source": None},
        # A native row passed as it is states no source.
        {"label": "Enrolled Bill", "version_code": "enrolled-bill", "printing_id": NATIVE_PRINTING_ID},
    ],
)
def test_a_published_row_that_states_no_source_is_refused_not_read_as_listed(row):
    """Without ``source`` a PDF twin or an upload cannot be told from a text the BILLSTATUS list names."""
    with pytest.raises(ValueError, match="must state its source"):
        listed_enrolled_text([row])


@pytest.mark.parametrize("source", [NATIVE_PRINTING_ID, "scanned-fax", "GovInfo", ""])
@pytest.mark.parametrize("label", ["Enrolled Bill", "Engrossed in Senate"])
def test_a_source_outside_the_contracts_values_is_refused_not_read_as_unlisted(source, label):
    """A value the contract does not name is no source, whatever the row's printing.

    Selecting the native ``printing_id`` as ``source`` passes a digest here. Read as a row the list does not name, it
    left every one of the 4,990 enrolled texts of bill family ``6afdbce3...`` unlisted, and its 134 `passed_both`
    bills unraised, with nothing said (measured 2026-10-05).
    """
    with pytest.raises(ValueError, match="must state its source") as refusal:
        listed_enrolled_text([{"label": label, "source": source}])
    assert repr(source) in str(refusal.value), "the refusal shows the value it was given"


def test_the_source_column_names_exactly_the_sources_a_reader_accepts():
    """The contract prose and the declaration share a module but not a definition, so this binds them, and binds each
    reader's split of the values to the whole: a fifth value is a decision to make at both, not a row either skips."""
    import re

    from spicy_docs.interpretation.section_diff import PDF_ONLY_SOURCES, XML_SOURCES
    from spicy_docs.schemas.bill_version_tables import (
        BILL_VERSION_SOURCES,
        BILL_VERSIONS,
        LISTED_VERSION_SOURCES,
        UNLISTED_VERSION_SOURCES,
    )

    named = re.search(r"\(([^)]+)\)", BILL_VERSIONS.descriptions["source"])
    assert named is not None and set(named[1].split(", ")) == BILL_VERSION_SOURCES
    assert not LISTED_VERSION_SOURCES & UNLISTED_VERSION_SOURCES
    assert XML_SOURCES | PDF_ONLY_SOURCES == BILL_VERSION_SOURCES and not XML_SOURCES & PDF_ONLY_SOURCES


def test_the_listing_raises_only_passed_both_and_the_actions_guards_hold():
    """Built on S.Con.Res. 29 (119th): the Senate agreed 2026-03-23, the House 2026-04-20. Each later action is
    prepended, newest first, as the publisher lists it."""
    status = _document("BILLSTATUS-119sconres29.xml", 119, "sconres", 29)
    actions = list(status.actions)

    def read(*later, versions=status.text_versions):
        return infer_stage([*later, *actions], newest_first=True, bill_type="sconres", text_versions=versions)

    senate = {"source_system_name": "Senate", "action_date": "2026-04-22"}
    # The Senate vitiates its agreement: one chamber's passage stands, and the listing clears nothing.
    assert read({**senate, "action_text": "Senate vitiated previous passage."}).stage == "passed_chamber"
    # A conference step or a failed vote after both passages reads as the actions say.
    assert read({**senate, "action_text": "Senate insisted on its amendment."}).stage == "conference"
    failed = "On motion to suspend the rules and agree to the Senate amendment Failed by the Yeas and Nays: 212 - 131."
    house = {"source_system_name": "House floor actions", "action_date": "2026-04-22"}
    assert read({**house, "action_text": failed}).stage == "failed"
    # A later chamber step that reads below `cleared` -- a passage with an amendment, an exchange the rules do not
    # read -- does not hold the listing back: BILLSTATUS lists the current enrollment, and the rule says it read that.
    again = "Passed/agreed to in Senate: Resolution agreed to in Senate with an amendment by Unanimous Consent."
    assert read({**senate, "action_text": again, "action_code": "17000"}) == ENROLLED_TEXT_FINDING
    unread = "Resolving differences -- Senate actions: Senate agreed to the House amendment with an amendment."
    assert read({**senate, "action_text": unread, "action_code": "20500"}) == ENROLLED_TEXT_FINDING
    # Without the listing the same actions read `passed_both`, from the passage that completed both.
    finding = read({**senate, "action_text": again, "action_code": "17000"}, versions=())
    assert (finding.stage, finding.matcher, finding.action_date) == ("passed_both", "8000", "2026-04-20")
    # The listing's date places nothing: BILLSTATUS dates S.Con.Res. 71's (110th) enrolled text 2008-03-14, the
    # Senate's day, though the House agreed 2008-04-15, and dates no enrolled text after the 116th.
    senate_day = [replace(version, date="2026-03-23T04:00:00Z") for version in status.text_versions]
    assert read(versions=senate_day) == ENROLLED_TEXT_FINDING


def test_the_stage_rule_column_names_exactly_the_rules_this_module_applies():
    """The contract prose is a leaf and cannot import this module, so this binds the two: the backticked names in the
    stage_rule description are exactly ``STAGE_RULE_NAMES``, and every name a rule here can return is one of them."""
    import re

    from spicy_docs.interpretation.bill_stage import STAGE_RULE_NAMES
    from spicy_docs.schemas.bill_tables import CONGRESS_BILLS

    assert set(re.findall(r"`([a-z_]+)`", CONGRESS_BILLS.descriptions["stage_rule"])) == set(STAGE_RULE_NAMES)
    assert {rule.stage for rule in STAGE_RULES} <= set(STAGE_RULE_NAMES)


def test_the_signed_date_rule_column_names_exactly_the_signed_date_rules():
    import re

    from spicy_docs.interpretation.bill_stage import SIGNED_DATE_RULES
    from spicy_docs.schemas.bill_tables import CONGRESS_BILLS

    assert set(re.findall(r"`([a-z_]+)`", CONGRESS_BILLS.descriptions["signed_date_rule"])) == set(SIGNED_DATE_RULES)


def test_the_list_order_and_the_utc_day_are_stated_where_they_are_read():
    from spicy_docs.schemas.bill_tables import BILL_ACTIONS, BILL_COMMITTEE_ACTIVITIES, CONGRESS_BILLS

    for prose in (BILL_ACTIONS.descriptions["action_index"], CONGRESS_BILLS.descriptions["stage_action_index"]):
        assert "newest first" in prose and "0 is" in prose
    assert "UTC" in BILL_COMMITTEE_ACTIVITIES.descriptions["activity_date"]
    assert "private law" in CONGRESS_BILLS.descriptions["signed_date"]
