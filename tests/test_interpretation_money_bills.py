"""Money-bill classification: the eighteen ported BillTrax cases plus the rule and reason-code contract.

The ported cases pin each title/referral rule's kind, subcommittee and fiscal
year; the file also pins that every declared kind is reachable, that findings
name their rule and reason codes, and that referral signals come only from the
six committee system codes, never from committee-name substrings.
"""

import pytest

from spicy_docs.interpretation.money_bills import (
    COMMITTEE_CODES,
    MONEY_BILL_KINDS,
    MONEY_BILL_RULES,
    SUBCOMMITTEES,
    classify_money_bill,
    detect_fiscal_year,
    detect_subcommittee,
    referrals_from_committee_codes,
)

APPROPS = ("appropriations",)
BUDGET = ("budget",)

# Every case from BillTrax/src/lib/money-bills.test.ts, in its order.
PORTED_CASES = [
    ("National Defense Authorization Act for Fiscal Year 2026", (), "ndaa", None, "FY2026"),
    ("Continuing Appropriations Act, 2026", (), "continuing_resolution", None, "FY2026"),
    ("Further Continuing Appropriations Act, 2026", (), "continuing_resolution", None, "FY2026"),
    ("Ukraine Supplemental Appropriations Act, 2026", (), "supplemental", None, "FY2026"),
    ("Rescissions Act of 2026", (), "rescission", None, None),
    ("Consolidated Appropriations Act, 2026", (), "omnibus", None, "FY2026"),
    ("Budget Reconciliation Act of 2026", (), "reconciliation", None, None),
    ("Bill providing for reconciliation pursuant to S. Con. Res. 14", BUDGET, "reconciliation", None, None),
    (
        "Department of Defense Appropriations Act, 2026",
        APPROPS,
        "regular_appropriations",
        "Defense",
        "FY2026",
    ),
    (
        (
            "Departments of Labor, Health and Human Services, and Education, and Related Agencies "
            "Appropriations Act, 2026"
        ),
        APPROPS,
        "regular_appropriations",
        "Labor, HHS, Education",
        "FY2026",
    ),
    (
        "Transportation, Housing and Urban Development, and Related Agencies Appropriations Act, 2026",
        APPROPS,
        "regular_appropriations",
        "Transportation, HUD",
        "FY2026",
    ),
    (
        "To make technical corrections to certain prior appropriations",
        APPROPS,
        "regular_appropriations",
        None,
        None,
    ),
    ("To fund border security operations", APPROPS, "other_money", None, None),
    ("A bill to name a post office after John Smith", (), None, None, None),
    ("", (), None, None, None),
    ("To rename a post office in Boise, Idaho", APPROPS, None, None, None),
    ("National Defense Authorization Act of 2026 (and related appropriations)", APPROPS, "ndaa", None, None),
    (
        "Energy and Water Development Appropriations Act, 2026",
        APPROPS,
        "regular_appropriations",
        "Energy and Water Development",
        "FY2026",
    ),
]


@pytest.mark.parametrize(("title", "referrals", "kind", "subcommittee", "fiscal_year"), PORTED_CASES)
def test_ported_money_bill_cases(
    title: str, referrals: tuple[str, ...], kind: str | None, subcommittee: str | None, fiscal_year: str | None
) -> None:
    """Each ported title/referral case classifies to its pinned kind, subcommittee and fiscal year."""
    finding = classify_money_bill(title=title, congress=119, bill_type="HR", number=1, referrals=referrals)
    assert finding.kind == kind
    assert finding.subcommittee == subcommittee
    assert finding.fiscal_year == fiscal_year


def test_every_declared_kind_is_reachable_from_the_rule_table() -> None:
    """Every declared kind is reached by a title rule and represented in the ported cases."""
    reached = {kind for _, _, kind, _, _ in PORTED_CASES if kind is not None}
    # Only the manual-override table, empty on day one, can produce a kind no
    # title rule reaches; every other declared kind has a rule and a case.
    assert reached == set(MONEY_BILL_KINDS)


def test_the_finding_names_its_rule_and_reason_codes() -> None:
    """A matched finding names its rule and reason codes; an unclaimed bill reports rule ``None`` and no codes."""
    finding = classify_money_bill(title="Department of Defense Appropriations Act, 2026", referrals=APPROPS)
    assert finding.rule == "approps_committee_plus_title"
    assert finding.reason_codes == ("approps_committee_plus_title", "subcommittee_match")

    unclaimed = classify_money_bill(title="To rename a post office in Boise, Idaho", referrals=APPROPS)
    assert (unclaimed.rule, unclaimed.reason_codes) == (None, ())


def test_only_regular_appropriations_carries_a_subcommittee() -> None:
    """A continuing resolution naming Defense stays a CR and carries no subcommittee."""
    # A CR naming Defense is still a CR, and BillTrax deliberately dropped the
    # subcommittee on every rule but regular appropriations.
    finding = classify_money_bill(
        title="Continuing Appropriations for the Department of Defense Act, 2026", referrals=APPROPS
    )
    assert (finding.kind, finding.subcommittee) == ("continuing_resolution", None)


def test_identity_travels_with_the_finding() -> None:
    """Congress, bill type and number are carried onto the finding unchanged."""
    finding = classify_money_bill(title="Rescissions Act of 2026", congress=119, bill_type="hr", number=4366)
    assert (finding.congress, finding.bill_type, finding.number) == (119, "hr", 4366)


def test_the_twelve_statutory_subcommittees_are_all_present() -> None:
    """All twelve statutory appropriations subcommittees are declared with unique names."""
    assert len(SUBCOMMITTEES) == 12
    assert len({subcommittee.name for subcommittee in SUBCOMMITTEES}) == 12


def test_referrals_come_from_the_six_committee_system_codes() -> None:
    """The six committee system codes map to the appropriations and budget referral signals."""
    assert len(COMMITTEE_CODES) == 6
    assert referrals_from_committee_codes(("hsap00", "ssbu00")) == frozenset({"appropriations", "budget"})


def test_the_code_rule_is_narrower_than_the_name_rule_it_replaces() -> None:
    """``hsap12`` raises no signal even though its name contains "appropriations"."""
    # sync-govinfo.ts:292 raised the appropriations signal for any committee
    # whose *name* contained the word. hsap12 is the Appropriations
    # Subcommittee on Transportation and HUD: its name matches, its code is
    # outside the six, and it now raises nothing -- so a bill referred only to
    # a subcommittee classifies as no money bill rather than other_money.
    subcommittee_name = "Transportation, Housing and Urban Development Appropriations Subcommittee"
    assert "appropriations" in subcommittee_name.lower()
    assert referrals_from_committee_codes(("hsap12",)) == frozenset()
    title = "To transfer certain funds"
    assert classify_money_bill(title=title, referrals=("appropriations",)).kind == "other_money"
    assert classify_money_bill(title=title, referrals=referrals_from_committee_codes(("hsap12",))).kind is None


def test_an_unknown_referral_signal_is_refused_rather_than_ignored() -> None:
    """An unknown referral signal raises ``ValueError`` instead of being ignored."""
    with pytest.raises(ValueError, match="unknown referral signals"):
        classify_money_bill(title="Anything", referrals=("apropriations",))


def test_armed_services_is_carried_but_claims_nothing_on_its_own() -> None:
    """An armed-services referral alone recognizes no money bill."""
    finding = classify_money_bill(title="To authorize a study of base housing", referrals=("armed_services",))
    assert finding.kind is None


# Round 5 (B5-1): display titles of the 119th and earlier, as the bill family publishes them (generation fd1bb730...),
# with the fiscal year and subcommittee each states.
TITLE_CASES = [
    # The long title states the year as the fiscal year's end; it read no year before.
    (
        (
            "Making appropriations for the Legislative Branch for the fiscal year ending September 30, 2027, and for "
            "other purposes."
        ),
        "FY2027",
        "Legislative Branch",
    ),
    (
        (
            "Making appropriations for military construction, the Department of Veterans Affairs, and related agencies "
            "for the fiscal year ending September 30, 2027, and for other purposes."
        ),
        "FY2027",
        "Military Construction, Veterans Affairs",
    ),
    # The House has named the State subcommittee "National Security, Department of State" since the 118th.
    (
        (
            "Making appropriations for national security, Department of State, and related programs for the fiscal year "
            "ending September 30, 2027, and for other purposes."
        ),
        "FY2027",
        "State, Foreign Operations",
    ),
    (
        "National Security, Department of State, and Related Programs Appropriations Act, 2026",
        "FY2026",
        "State, Foreign Operations",
    ),
    (
        "Departments of Commerce and Justice, Science, and Related Agencies Appropriations Act, 2007",
        "FY2007",
        "Commerce, Justice, Science",
    ),
    (
        (
            "Making appropriations for the Departments of Transportation, and Housing and Urban Development, and related "
            "agencies for the fiscal year ending September 30, 2020, and for other purposes."
        ),
        "FY2020",
        "Transportation, HUD",
    ),
    # An appropriations act's year with words between: every continuing resolution of this shape read none.
    ("Continuing Appropriations and Extensions Act, 2027", "FY2027", None),
    # The display title, not the short title: 117-hr-4373's short title names the FY2022 act it reused.
    ("Further Additional Continuing Appropriations and Extensions Act, 2023", "FY2023", None),
    # The two shipped spellings still come first, so every value read before stands.
    ("Legislative Branch Appropriations Act, 2004", "FY2004", "Legislative Branch"),
    # "Act of 2025" is a statute's name, not an appropriations act's year.
    ("Disaster Relief Appropriations Act of 2025", None, None),
]


@pytest.mark.parametrize(("title", "fiscal_year", "subcommittee"), TITLE_CASES)
def test_the_title_states_the_fiscal_year_and_subcommittee(title, fiscal_year, subcommittee):
    assert detect_fiscal_year(title) == fiscal_year
    assert detect_subcommittee(title) == subcommittee


def test_hr_9010_reads_fy2027_and_the_legislative_branch():
    """119-hr-9010 published regular_appropriations with its subcommittee and no fiscal year."""
    finding = classify_money_bill(
        title="Making appropriations for the Legislative Branch for the fiscal year ending September 30, 2027, and "
        "for other purposes.",
        congress=119,
        bill_type="hr",
        number=9010,
        referrals=("appropriations",),
    )
    assert (finding.kind, finding.fiscal_year, finding.subcommittee) == (
        "regular_appropriations",
        "FY2027",
        "Legislative Branch",
    )


# Round 5, owner decision: a House special rule is never a money bill (now as any simple or concurrent resolution, below),
# and an omnibus is an appropriations one.
@pytest.mark.parametrize(
    ("title", "bill_type", "kind"),
    [
        # Special rules: the resolution brings up the money bill; it appropriates nothing (119-hres-1014, -1142, ...).
        (
            (
                "Providing for consideration of the bill (H.R. 7148) making further consolidated appropriations for the "
                "fiscal year ending September 30, 2026, and for other purposes."
            ),
            "hres",
            None,
        ),
        (
            (
                "Providing for disposition of the Senate amendment to the bill (H.R. 7147) making further consolidated "
                "appropriations for the fiscal year ending September 30, 2026."
            ),
            "hres",
            None,
        ),
        (
            (
                "Waiving points of order against the conference report to accompany the bill (H.R. 3289) making emergency "
                "supplemental appropriations for defense."
            ),
            "hres",
            None,
        ),
        (
            "Relating to consideration of the joint resolution (H.J. Res. 59) making continuing appropriations.",
            "hres",
            None,
        ),
        # Only a simple resolution of the House is a special rule; the same words on a bill do not exclude it.
        (
            "Providing for consideration of continuing appropriations for fiscal year 2026.",
            "hjres",
            "continuing_resolution",
        ),
        # Statutes named "Omnibus": not appropriations omnibuses.
        ("A bill to amend the Omnibus Crime Control and Safe Streets Act of 1968 to reauthorize a program.", "s", None),
        ("Omnibus Public Land Management Act of 2009", "hr", None),
        # Appropriations omnibuses keep their kind.
        ("Consolidated Appropriations Act, 2026", "hr", "omnibus"),
        ("Further Consolidated Appropriations Act, 2026", "hr", "omnibus"),
        ("Omnibus Appropriations Act, 2009", "hr", "omnibus"),
        ("Omnibus Consolidated Appropriations Act, 1997", "hr", "omnibus"),
    ],
)
def test_a_special_rule_is_not_a_money_bill_and_omnibus_means_appropriations(title, bill_type, kind):
    finding = classify_money_bill(title=title, bill_type=bill_type)
    assert finding.kind == kind
    if kind is None:
        assert finding.rule is None and finding.reason_codes == ()


@pytest.mark.parametrize(
    ("title", "bill_type"),
    [
        # Sense of the House: names the appropriations it wants passed (118-hres-964, 116-hres-11).
        (
            (
                "Providing the sense of the House of Representatives that the House should not adjourn until the annual "
                "appropriations bills are enacted."
            ),
            "hres",
        ),
        ("Amending the Rules of the House of Representatives to prohibit omnibus appropriations bills.", "hres"),
        ("A resolution expressing the sense of the Senate on supplemental appropriations for disaster relief.", "sres"),
        # A concurrent resolution, the budget resolution included: the vocabulary has no budget-resolution kind.
        (
            "Expressing the sense of the Congress that continuing appropriations for fiscal year 2026 should be enacted.",
            "hconres",
        ),
        (
            (
                "An original concurrent resolution setting forth the congressional budget for fiscal year 2026 and "
                "providing for budget reconciliation."
            ),
            "sconres",
        ),
    ],
)
def test_a_simple_or_concurrent_resolution_is_never_a_money_bill(title, bill_type):
    for referrals in ((), APPROPS, BUDGET):
        finding = classify_money_bill(title=title, bill_type=bill_type, referrals=referrals)
        assert (finding.kind, finding.rule, finding.reason_codes) == (None, None, ())
    # The same title on a joint resolution or a bill is still read.
    assert classify_money_bill(title=title, bill_type="hjres", referrals=APPROPS + BUDGET).kind is not None


# Round 5, owner decision: `reconciliation` only for a bill that is itself a reconciliation measure.
RECONCILIATION_CASES = [
    # Its title states the instructions it carries out (119-hr-1, 114-hr-3762, 115-hr-1): no referral needed.
    ("An act to provide for reconciliation pursuant to title II of H. Con. Res. 14.", (), "reconciliation"),
    (
        (
            "To provide for reconciliation pursuant to section 2002 of the concurrent resolution on the budget for "
            "fiscal year 2016."
        ),
        (),
        "reconciliation",
    ),
    # Its title is its own name.
    ("Health Care and Education Reconciliation Act of 2010", (), "reconciliation"),
    ("Jobs and Growth Tax Relief Reconciliation Act of 2003", (), "reconciliation"),
    ("Tax Increase Prevention and Reconciliation Act of 2005", (), "reconciliation"),
    # Amends or repeals another reconciliation act: no kind from that phrase (the 12 omnibus-narrowing fell to).
    ("To amend the Omnibus Budget Reconciliation Act of 1993 to require the Bureau of Land Management.", (), None),
    ("A bill to amend the Consolidated Omnibus Budget Reconciliation Act of 1985 to expand coverage.", (), None),
    ("To repeal the sunset of the Economic Growth and Tax Relief Reconciliation Act of 2001.", (), None),
    ("Personal Responsibility and Work Opportunity Reconciliation Act Amendments of 2003", (), None),
    # Other senses of the word.
    ("Iraq Redeployment Timetable and Political Reconciliation Act of 2008", (), None),
    ("Cuba Reconciliation Act", (), None),
    # "Reconciliation" in a title the Budget Committee was referred is no longer enough (117-hr-4988, 119-s-1903).
    (
        (
            "To amend the Congressional Budget Act of 1974 to establish that reconciliation directives may not "
            "increase the deficit."
        ),
        BUDGET,
        None,
    ),
    ("A bill to prohibit changes to Medicare and Medicaid in reconciliation.", BUDGET, None),
]


@pytest.mark.parametrize(("title", "referrals", "kind"), RECONCILIATION_CASES)
def test_reconciliation_is_a_bill_that_is_itself_a_reconciliation_measure(title, referrals, kind):
    finding = classify_money_bill(title=title, bill_type="hr", referrals=referrals)
    assert finding.kind == kind
    assert finding.rule == (None if kind is None else "title_reconciliation")


def test_the_referral_gated_reconciliation_rule_is_gone():
    assert "budget_committee_reconciliation" not in {rule.name for rule in MONEY_BILL_RULES}
