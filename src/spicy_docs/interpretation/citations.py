"""What one document's text cites, as named rules over the normalized text.

Reads the parser-ready text of one document
(``extraction.body_text.rendition_text``'s ``BodyText``), its per-page split
where the rendition carries one, and -- for the committee rule alone -- the
chamber rosters this repository already reads, and returns one
:class:`CitationFinding` per occurrence naming the kind, the rule and its
version, the canonical target key in the hosted table's own spelling, the
exact text that matched, and the character offsets and printed page where it
was read. Seven kinds are read by the stack's one data-side grammar and keyed
from what it parsed: U.S. Code sections, CFR parts and sections, Public Laws,
Statutes at Large pages and Federal Register cites by
:mod:`spicy_docs.interpretation.citation_grammar`, RINs and agency dockets by
:mod:`spicy_docs.interpretation.identifier_shapes`. The rest are patterns
measured and lifted unchanged from the 2026-09-20 rollup. Every rule carries the lookalikes it must reject, asserted in
``tests/test_citations.py`` so a rule that widened into prose fails a check
rather than raising a hit rate. The committee resolver takes the roster
vocabulary as an argument, so this module stays pure: nothing fetches, reads a
file or a clock.
"""

from __future__ import annotations

import bisect
import hashlib
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache

from spicy_docs.interpretation import citation_grammar
from spicy_docs.interpretation.identifier_shapes import (
    IdentifierCandidate,
    IdentifierKind,
    detect_identifier_shapes,
    normalize_docket_reference,
    published_rin,
)
from spicy_docs.schemas.tables import natural_key


class CitationError(ValueError):
    """The text and the page split handed to a rule do not describe one document."""


# --- canonical forms -----------------------------------------------------------------


def canonical_alnum(value: str) -> str:
    """``H.R. 7806``, ``HR 7806`` and a wrapped ``H.R.\\n7806`` are one key."""
    return re.sub(r"[^A-Z0-9]", "", value.upper())


#: The bill-type vocabulary, longest spelling first so ``SRES21`` is a Senate
#: resolution and not Senate bill ``S`` numbered ``RES21``.  Same eight names
#: ``sources.congress.bill_status.BILL_TYPES`` holds; spelled here in match
#: order because that order is what makes the split correct.
BILL_TYPES_BY_LENGTH: tuple[str, ...] = ("hconres", "sconres", "hjres", "sjres", "hres", "sres", "hr", "s")

MONTHS: tuple[str, ...] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

#: A bill designator, then a separator, then the number.  Both halves were
#: re-derived from measured false positives (module docstring).  The first
#: guard refuses a designator right after a letter and a period -- ``U.S.``,
#: and since 002 ``R.S. 2477`` (a Revised Statutes section) and ``W.S.
#: 11-6-302`` (Wyoming's), which read as Senate bills. It is the guard
#: ``release_matching``'s own alternation carried when this rule replaced it
#: (consolidation item A9): over the survey's 143,964 retained texts it
#: removed those 9 matches and no other.
CONGRESS_CHAMBER = (
    r"(?<![A-Za-z]\.)(?<!U\.\s)(?<![A-Za-z])"
    r"(?:H\.?\s?R|H\.?\s?J\.?\s?Res|H\.?\s?Con\.?\s?Res|H\.?\s?Res"
    r"|S\.?\s?J\.?\s?Res|S\.?\s?Con\.?\s?Res|S\.?\s?Res|S)"
)

#: What may follow a bill number, since ``bill_number`` 003. Two refusals,
#: each the only reading of its shape in the retained corpora -- the 40
#: activity reports, the audit's five budget volumes and the parsing survey's
#: 143,964 bill and 60,000 Federal Register texts, 31,955 matches of the 002
#: rule (receipt ``fix-print-citations-2026-09-26/``):
#:
#: * a parenthesized subdivision attached to the number is a provision, not a
#:   measure. ``CLAUSE S 2(N), (O), OR (P) OF RULE XI`` (a spaced-out
#:   ``CLAUSES``, CRPT-117hrpt702) read as Senate bill 2; the two matches it
#:   removes are the only ones followed by ``(``;
#: * a year opening a line and closing with a colon is a heading. ``S. Con.
#:   Res.\n2022:`` (CRPT-117hrpt708, whose contents lost the ``14``) read as a
#:   concurrent resolution numbered 2022; the seven other year-shaped numbers
#:   wrapped onto a line of their own (``H.R.\n2021``) are real bills and none
#:   closes with a colon, while an unwrapped ``H.R. 7593: Modernizing ...``
#:   (CRPT-118hrpt964) still reads;
#: * a pipe right after the digits (``H.R.39|``, ``S.12|``, ``H.R.39|1``) is an
#:   unspaced pipe-table cell boundary or an OCR-corrupted trailing digit ``1``
#:   and must neither read as a truncated bill nor concatenate across ``|``.
BILL_NUMBER_END = r"\b(?![|(])(?!(?<=\n(?:19|20)\d\d):)"

#: The ``bill_number`` rule's pattern, named because the subheading reading
#: below also finds the bills a heading line holds with it.
BILL_NUMBER_PATTERN = rf"{CONGRESS_CHAMBER}[.\s]\s?\d{{1,5}}{BILL_NUMBER_END}"


# --- the committee vocabulary and the resolver ---------------------------------------


#: The chambers a committee print can belong to, and so the chambers a
#: vocabulary can be read for.
COMMITTEE_CHAMBERS: tuple[str, ...] = ("house", "senate")

#: A chamber the print names immediately before a committee name: ``Senate
#: Committee on Armed Services``, ``the House Committee on the Budget``. Read
#: since ``committee_name`` 002, and such a name resolves among that chamber's
#: committees only: before it, Senate-named names published House codes --
#: the 11 shared names, and 24 ``Senate Committee on Homeland Security`` (a
#: wrapped ``... and Governmental Affairs``) as ``hshm00`` (``docs/decisions.md``,
#: receipt ``fix-print-citations-2026-09-26/replay-qualified.json``). Case as
#: printed: the candidate rule itself reads only ``Committee on``.
NAMED_CHAMBER = re.compile(r"\b(House|Senate)\s+$")

#: How far before a committee name :data:`NAMED_CHAMBER` looks: the longer
#: word, and the whitespace or line break a wrapped cover sets after it.
_NAMED_CHAMBER_REACH = len("Senate") + 4


def named_chamber(text: str, start: int) -> str | None:
    """``house`` or ``senate`` when the print names that chamber right before offset ``start``, else ``None``."""
    named = NAMED_CHAMBER.search(text, max(0, start - _NAMED_CHAMBER_REACH), start)
    return None if named is None else named.group(1).lower()


def committee_vocabulary(
    *, house: Iterable[object] = (), senate: Iterable[object] = (), chamber: str, own_only: bool = False
) -> tuple[tuple[str, str], ...]:
    """``(canonical name, system_code)`` for every committee the given rosters state, read for one chamber's print.

    Takes what the readers in ``sources/congress/committee_rosters.py`` already
    produced -- ``HouseMemberData`` records for ``house``, ``SenateCvc``
    records for ``senate`` -- and reads them structurally, so this module stays
    pure. The Senate ``cvc`` file states only the committees its listed
    senators sit on, so that side is a floor and a name it does not reach stays
    unresolved rather than being guessed at.

    ``chamber`` is the chamber whose committee wrote the print, and it decides
    a name both chambers hold: *Committee on the Judiciary* in a Senate report
    is the Senate's (``ssju00``), in a House report the House's. It is required
    because until 2026-09-26 the House silently won every such name, and the
    two Senate Judiciary reports published ``hsju00`` for their own committee
    1,717 times (see ``docs/decisions.md``). A name only one chamber holds
    resolves to it whichever chamber reads -- unless ``own_only``, which keeps
    ``chamber``'s committees alone: the vocabulary for a name the print
    qualifies with that chamber (:data:`NAMED_CHAMBER`), where the other
    chamber's committee cannot be meant.
    """
    if chamber not in COMMITTEE_CHAMBERS:
        raise CitationError(f"chamber must be one of {', '.join(COMMITTEE_CHAMBERS)}, not {chamber!r}")
    by_chamber: dict[str, list[tuple[str, str]]] = {
        "house": [
            (
                canonical_alnum(committee.name),
                getattr(committee, "system_code", None) or "hs" + str(committee.code).lower(),
            )
            for roster in house
            for committee in getattr(roster, "committees", ())
        ],
        "senate": [
            (canonical_alnum(assignment.name), assignment.system_code)
            for roster in senate
            for senator in getattr(roster, "senators", ())
            for assignment in getattr(senator, "committees", ())
        ],
    }
    entries: dict[str, str] = {}
    others = () if own_only else tuple(other for other in COMMITTEE_CHAMBERS if other != chamber)
    for side in (chamber, *others):
        for name, code in by_chamber[side]:
            entries.setdefault(name, code)
    return tuple(sorted(entries.items()))


#: The routes :func:`resolve_committee_names` settles a candidate by, in the
#: order it tries them.  ``exact`` and ``roster_prefix`` are lookups against
#: the supplied vocabulary; ``name_prefix`` and ``sibling_prefix`` are
#: *inferences* from the printed text, which is why the route is reported and
#: a consumer wanting only lookups can filter on it.
COMMITTEE_ROUTES: tuple[str, ...] = ("exact", "roster_prefix", "name_prefix", "sibling_prefix", "unresolved")

#: Tokens that join two halves of a committee's name.  A remainder containing
#: one means the candidate is a *longer committee's* name and not a roster
#: name with prose after it, so route 3 must refuse it.
_NAME_JOINING_TOKENS: tuple[str, ...] = ("AND",)

#: The shortest fragment route 4 will settle.  ``COMMITTEEON`` plus four
#: characters: below that a fragment is a line-wrap stub that happens to
#: prefix one sibling, and ``COMMITTEEONA`` resolving to Appropriations is the
#: measured case this refuses.
_MIN_SIBLING_FRAGMENT = len("COMMITTEEON") + 4


@dataclass(frozen=True, slots=True)
class CommitteeResolution:
    """One printed candidate's outcome: the code, and which route reached it."""

    system_code: str | None
    route: str


def _joins_a_longer_name(remainder: str) -> bool:
    """Does what follows a matched roster name continue that name, or start prose?

    ``COMMITTEEONWAYSANDMEANS`` + ``REPUB`` is the roster name running into a
    chairman's party, while ``COMMITTEEONHOMELANDSECURITY`` +
    ``ANDGOVERNMENTALAFFAIRS`` is the Senate's *longer* committee that merely
    starts with the House's name -- resolving that one to the House code was a
    plausible, published, unflagged wrong join.
    """
    return any(remainder.startswith(token) for token in _NAME_JOINING_TOKENS)


def resolve_committee_names(
    values: Iterable[str], vocabulary: Sequence[tuple[str, str]]
) -> dict[str, CommitteeResolution]:
    """Settle each printed candidate against the rosters, or leave it unresolved.

    Four routes, in order, each a statement about the print rather than a guess
    and each reported by name on the result:

    1. ``exact`` -- the candidate *is* a roster name.
    2. ``roster_prefix`` -- the candidate is a line-wrapped prefix of exactly
       one roster name (``Committee on Natural Re``).
    3. ``name_prefix`` -- a roster name is a prefix of the candidate, which is
       that name running into following prose. **Refused when the remainder
       begins a name-joining token**, because the Senate's ``Committee on
       Homeland Security and Governmental Affairs`` starts with a House
       committee's whole name and this route published the House code for it.
    4. ``sibling_prefix`` -- the candidate is a prefix of other candidates in
       the same document that all resolved to one committee, which is how
       ``Committee on Agri`` settles where the roster alone cannot. A fragment
       shorter than ``Committee on`` plus four characters is refused, because
       ``Committee on A`` would otherwise take whichever single sibling shared
       its first letter.

    A candidate that stays ambiguous, and every committee no supplied roster
    names, is ``unresolved`` rather than counted; ``O(V * (R + V))``.
    """
    resolved: dict[str, CommitteeResolution] = {}
    for value in values:
        exact = [code for name, code in vocabulary if name == value]
        if exact:
            resolved[value] = CommitteeResolution(exact[0], "exact")
            continue
        prefixed = {code for name, code in vocabulary if name.startswith(value)}
        if len(prefixed) == 1:
            resolved[value] = CommitteeResolution(prefixed.pop(), "roster_prefix")
            continue
        contains = sorted(
            (
                (name, code)
                for name, code in vocabulary
                if value.startswith(name) and not _joins_a_longer_name(value[len(name) :])
            ),
            key=lambda pair: -len(pair[0]),
        )
        resolved[value] = (
            CommitteeResolution(contains[0][1], "name_prefix") if contains else CommitteeResolution(None, "unresolved")
        )
    for value, outcome in list(resolved.items()):
        if outcome.system_code is not None or len(value) < _MIN_SIBLING_FRAGMENT:
            continue
        siblings = {
            other.system_code
            for name, other in resolved.items()
            if other.system_code is not None and name.startswith(value)
        }
        if len(siblings) == 1:
            resolved[value] = CommitteeResolution(siblings.pop(), "sibling_prefix")
    return resolved


# --- the rules -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CitationContext:
    """What a target key needs that the matched text alone does not state.

    ``congress`` is the Congress a bare bill designator belongs to: a print
    writes ``H.R. 7806`` and never the Congress beside it, so the caller
    supplies the one the document states it covers (for an activity report,
    ``sources.govinfo.activity_reports.covered_congress``), and a bill key is
    built only from a stated Congress -- with none, the finding keeps the
    printed form and says it is unresolved. :func:`find_citations` narrows it
    per occurrence where the print sets a Congress beside the bill
    (:func:`inline_congresses`) or a Congress subheading governs the text
    (:func:`congress_subheading_scopes`). ``committees`` is the ``{canonical candidate:
    CommitteeResolution}`` map :func:`resolve_committee_names` produced for this
    one document.

    ``congress_basis`` names where ``congress`` came from, and left unset it
    follows ``congress``: ``document_fallback`` with one, ``unstated`` without.
    A basis outside that vocabulary, or one that contradicts ``congress``,
    refuses, because it is published in ``target_rule``
    (``bill_number:<basis>``): a Congress needs
    ``inline_congress``, ``congress_subheading`` or ``document_fallback``, and
    no Congress ``unstated`` or ``document_fallback_refused``. The field keeps
    its place so positional construction still means what it did.
    """

    congress: int | None = None
    congress_basis: str | None = None
    committees: Mapping[str, CommitteeResolution] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.congress_basis is None:
            object.__setattr__(self, "congress_basis", "unstated" if self.congress is None else "document_fallback")
        else:
            allowed = _UNSTATED_BASES if self.congress is None else _STATED_BASES
            if self.congress_basis not in allowed:
                state = "no Congress" if self.congress is None else "a Congress"
                raise CitationError(
                    f"congress_basis {self.congress_basis!r} with {state} must be one of {sorted(allowed)}"
                )


#: Where a stated Congress came from, and why none is stated; ``bill_number``'s ``target_rule`` is ``bill_number:``
#: plus one of these.
_STATED_BASES = frozenset({"inline_congress", "congress_subheading", "document_fallback"})
_UNSTATED_BASES = frozenset({"unstated", "document_fallback_refused"})


#: ``(target key, whether the key is the hosted table's own spelling, the rule
#: that reached it)``. Bill references name their Congress context basis;
#: committee references name their resolution route; other kinds use the rule name.
type TargetReader = Callable[[str, CitationContext], tuple[str, bool, str]]


def _target_from_canonical(name: str, canonical: Callable[[str], str]) -> TargetReader:
    return lambda value, _context: (canonical(value), True, name)


_BILL_SPLIT = re.compile(r"([A-Z]+)(\d{1,5})$")
_SEPARATE_DIGIT_RUNS = re.compile(r"\d\D+\d")


def bill_type_and_number(value: str) -> tuple[str, str] | None:
    """``H.R. 7806`` is ``("hr", "7806")``; anything outside the vocabulary is ``None``.

    The Congress-free half of a bill key, exposed because a consumer comparing
    a print against an index has to be able to compare without one. Refuses
    pipe-delimited fragments (``H.R.39|``, ``H.R.39|1``) and separate digit
    groups so ``canonical_alnum`` never concatenates digits across ``|`` or
    prose punctuation into ``("hr", "391")``.
    """
    if "|" in value or _SEPARATE_DIGIT_RUNS.search(value):
        return None
    split = _BILL_SPLIT.fullmatch(canonical_alnum(value))
    if split is None:
        return None
    letters, number = split.group(1).lower(), split.group(2)
    kind = next((name for name in BILL_TYPES_BY_LENGTH if letters == name), None)
    return None if kind is None else (kind, number)


def _bill_target(value: str, context: CitationContext) -> tuple[str, bool, str]:
    """``H.R. 7806`` in a 118th-Congress document is ``118-hr-7806``.

    **The Congress is the print's nearest statement of it**: every bare
    designator is stamped with the Congress the context carries -- since
    ``bill_number`` 005 the one the print sets right after that bill
    (:func:`inline_congresses`), else, since 004, the one a subheading states
    for the bills printed under it (:func:`congress_subheading_scopes`), else
    the one the caller read from the document. A bill whose Congress the
    print states only some other way (``In the 115th Congress, H.R. 1372``
    outside a subheading) still takes the document's, and publishes a
    ``bill_id`` for the wrong Congress with ``target_resolved`` true -- which is
    why ``house_activity_reports`` carries ``bills_congress_mismatch``. Version
    006 makes the source of Congress explicit in target_rule; callers requiring
    qualified local context use find_citations(bill_congress_policy="explicit_only")
    to abstain on that fallback. Without
    a stated Congress the canonical printed form stands and the finding says
    the key is not the catalog's; the type/number split runs longest-name-first
    so ``S. Res. 21`` is ``sres`` and not ``s``.
    """
    parts = bill_type_and_number(value)
    route = f"bill_number:{context.congress_basis}"
    if parts is None or context.congress is None:
        return canonical_alnum(value), False, route
    return natural_key(context.congress, *parts), True, route


# --- the Congress the print sets beside a bill ----------------------------------------

#: A Congress the print sets right after a bill, as that bill's own: ``H.R.
#: 6752, 115th Cong.``, ``S. Res. 116, 112th Congress``, ``S. Res. 400 of the
#: 94th Congress``, ``H.R. 1848 in the 117th Congress``, ``S. 3907 (117th
#: Cong.)``. Measured 2026-09-26 over the 40 activity reports (receipt
#: ``fork-execution-2026-09-21/print-inline-congress-2026-09-26/``): 446
#: qualified bills in these five shapes, 35 naming a Congress other than the
#: one ``bill_number`` 004 keyed, each that Congress's bill by the catalog
#: title or the public law the print states beside it (one number, ``S. 3907
#: (117th Cong.)`` for S. 3905, is the print's own misprint); digits and title
#: case only, because no other spelling follows a bill there or in the budget,
#: bill and Federal Register texts. A comma or preposition qualifier may wrap
#: onto the next line (3 of the 446: ``S. 97,`` / ``112th Cong.``); a
#: parenthesized one never does (0 of 84), so it must open on the bill's own
#: line, where a roster heading's ``(118th Congress)`` line cannot be read as
#: one. A Congress on the next line with nothing joining it (``H.R. 5005`` /
#: ``108th Congress``, a law-table cell and the next section's subheading) is
#: not the bill's.
INLINE_CONGRESS = re.compile(
    r"(?:,\s*|\s+(?:of|in)\s+the\s+)(?P<congress>\d{1,3})(?:st|nd|rd|th|d)\s+Cong(?:ress\b|\.)"
    r"|[ \t]*\(\s*(?P<parenthesized>\d{1,3})(?:st|nd|rd|th|d)\s+Cong(?:ress|\.)\s*\)"
)

#: What joins bills that one qualifier after the last of them closes: ``H.R.
#: 1140 and S. 596, 114th Cong.`` (CRPT-117hrpt705, twice) and ``S. 559/S.
#: 4882/S. 870 (118th Cong.)`` (CRPT-119srpt8). The only joiners measured
#: before a qualifier; a semicolon separates one qualified group from the
#: next (``H.R. 6752, 115th Cong.; H.R. 1140 and ...``) and joins nothing.
_BILL_LIST_JOIN = re.compile(r"\s+and\s+|\s*/\s*")


def inline_congresses(text: str, spans: Sequence[tuple[int, int]]) -> dict[int, int]:
    """``{bill start: Congress}`` for each bill in ``spans`` the print qualifies with its own Congress.

    ``spans`` are the ``bill_number`` matches over ``text``, in order. A bill
    takes the :data:`INLINE_CONGRESS` right after it, or, with none, the one
    the next bill carries when only :data:`_BILL_LIST_JOIN` stands between
    them. One pass from the last bill back, so ``O(len(spans))``.
    """
    stated: dict[int, int] = {}
    carried: int | None = None  # the Congress of the bill after this one
    for index in range(len(spans) - 1, -1, -1):
        start, end = spans[index]
        qualifier = INLINE_CONGRESS.match(text, end)
        if qualifier is not None:
            carried = int(qualifier.group("congress") or qualifier.group("parenthesized"))
        elif carried is None or not _BILL_LIST_JOIN.fullmatch(text, end, spans[index + 1][0]):
            carried = None
        if carried is not None:
            stated[start] = carried
    return stated


# --- the Congress a subheading states for the bills under it -------------------------

#: A subheading stating the Congress of the bills printed under it: a line
#: that is only an ordinal Congress in digits and title case, ``116th
#: Congress``. Measured 2026-09-26 over the 40 activity reports the
#: print-citations window holds (receipt
#: ``fork-execution-2026-09-21/print-subheading-2026-09-26/``): 60 lines take
#: this spelling, all in five House reports, and 57 are subheadings -- 36 in
#: CRPT-117hrpt705 and 8 in -118hrpt974 inside a bill's legislative history,
#: 12 heading the 107th-118th Congress sections of -118hrpt967's committee
#: history, one over -118hrpt971's contents. The capitalized and spelled-out
#: lines (``118TH CONGRESS``, ``ONE HUNDRED EIGHTEENTH CONGRESS``,
#: ``(118th Congress)``) are the filing header, the cover and the roster
#: headings, which on every Senate report name the filing Congress rather
#: than the one its bills belong to, so they are not read.
CONGRESS_SUBHEADING = re.compile(r"(?P<congress>\d{1,3})(?:st|nd|rd|th|d) Congress[ \t]*")

#: A line that continues onto the next one: it ends in a comma or a
#: lower-case word. The other three lines of the 60 are such a phrase's tail,
#: not a heading -- ``Rule X, clause 1 of the Rules of the House of
#: Representatives,`` / ``117th Congress`` (CRPT-117hrpt705, and -118hrpt974's
#: 118th) and CRPT-117hrpt709's ``... House Resolution 965 of the`` / ``116th
#: Congress``, which read as a subheading would carry the 116th over 40,665
#: characters and 76 citations of the 117th's bills.
_CONTINUES = re.compile(r"(?:,|(?:^|\s)[a-z][a-z'’-]*)[ \t]*$")

#: A bill in any case: an entry heading sets ``H. CON. RES. 119``, which the
#: ``bill_number`` rule itself does not read.
_BILL_ANY_CASE = re.compile(BILL_NUMBER_PATTERN, re.IGNORECASE)

#: What a heading line may hold beside its bills and public laws.
_HEADING_MARKS = re.compile(r"[\s(),★]*")

#: The letters a bill (``H``, ``S``) or a public-law label (``P``) begins
#: with. A heading line starts with one after its marks, so every other line
#: -- nearly all of them -- is passed over without a regular expression.
_HEADING_INITIALS = frozenset("HSPhsp")


def _heading_bills(line: str) -> tuple[list[str], bool] | None:
    """The bills of a line made only of bills and public-law labels, and whether it names a law; else ``None``.

    ``H.R. 8416``, ``PUBLIC LAW 117–146 S. 3580 (H.R. 4996)`` and ``S. 992
    P.L. 118–45 H.R. 3209`` are an entry's heading; ``S. 1605 ★`` and
    ``(H.R. 5223)`` are cells of a law table. The public-law labels are the
    citation grammar's reading, so the two never disagree on what a law is.
    """
    if line.lstrip(" \t(),★")[:1] not in _HEADING_INITIALS:
        return None
    bills = _BILL_ANY_CASE.findall(line)
    if not bills:
        return None
    rest = _BILL_ANY_CASE.sub(" ", line)
    if _HEADING_MARKS.fullmatch(rest):
        return bills, False
    laws = citation_grammar.find_public_law_citations(rest)
    if not laws:
        return None
    kept, cursor = [], 0
    for law in laws:
        kept.append(rest[cursor : law.start])
        cursor = law.end
    kept.append(rest[cursor:])
    return (bills, True) if _HEADING_MARKS.fullmatch("".join(kept)) else None


def _opens_table_cell(line: str) -> bool:
    """Whether ``line`` continues a law table: a public-law cite, a parenthesized bill, a star note, the ``Law``
    column header or the next Congress section -- every line measured after a lone bill in CRPT-118hrpt967's history.
    """
    if line.startswith(("(", "★")) or line.strip() == "Law" or CONGRESS_SUBHEADING.fullmatch(line):
        return True
    return any(law.start == 0 for law in citation_grammar.find_public_law_citations(line))


def _starts_an_entry(line: str, following: str) -> bool:
    """Whether ``line`` heads a new bill entry, which ends a subheading's scope.

    A heading line (:func:`_heading_bills`) does, unless the line after it
    restates its first bill -- ``H.R. 5912`` / ``H.R. 5912, the Expedited
    Delivery ...`` opens a paragraph of the same history, and so does the
    second earlier bill, ``S. 4321``, under -118hrpt974's 117th Congress -- or it
    is a lone bill in a law table (:func:`_opens_table_cell`), a row of the
    section its subheading heads.
    """
    heading = _heading_bills(line)
    if heading is None:
        return False
    bills, names_a_law = heading
    lead = _BILL_ANY_CASE.match(following)
    if lead is not None and bill_type_and_number(lead.group(0)) == bill_type_and_number(bills[0]):
        return False
    return names_a_law or len(bills) > 1 or not _opens_table_cell(following)


def congress_subheading_scopes(text: str) -> tuple[tuple[int, int, int], ...]:
    """``(start, end, congress)`` for each stretch of ``text`` a Congress subheading governs.

    A scope opens after a :data:`CONGRESS_SUBHEADING` line the line before does
    not continue into (:data:`_CONTINUES`) and ends at the next such line or
    at the next line that starts a bill entry (:func:`_starts_an_entry`),
    whichever comes first. ``Prior Congresses`` (CRPT-117hrpt705, once) ended
    a scope until ``bill_number`` 005: its list states each bill's Congress
    inline, and the paragraph's subject, ``H.R. 1132``, is the entry's own
    116th-Congress bill. **Not at the next
    Congress heading alone**: the 44 in-entry subheadings of CRPT-117hrpt705
    and -118hrpt974 are never closed by one of the report's own Congress, and
    over the 40 reports that rule moves 3,926 bill citations, 329 of them
    against the introduction date or public law the print states beside
    them; this one moves 501, none against either. One pass over the lines,
    so ``O(len(text))``.
    """
    lines = text.split("\n")
    subheadings: list[tuple[int, int, int]] = []  # (line start, line end, congress)
    stops: list[int] = []  # every line start that ends a scope, in order
    offset = 0
    for index, line in enumerate(lines):
        following = lines[index + 1] if index + 1 < len(lines) else ""
        subheading = CONGRESS_SUBHEADING.fullmatch(line)
        if subheading is not None and not (index and _CONTINUES.search(lines[index - 1])):
            subheadings.append((offset, offset + len(line), int(subheading.group("congress"))))
            stops.append(offset)
        elif _starts_an_entry(line, following):
            stops.append(offset)
        offset += len(line) + 1
    scopes = []
    for line_start, line_end, congress in subheadings:
        after = bisect.bisect_right(stops, line_start)
        scopes.append((line_end, stops[after] if after < len(stops) else len(text), congress))
    return tuple(scopes)


_DOCKET_PARTS = re.compile(r"(\d{2})[-–](\d{1,4})")
_US_REPORTS_PARTS = re.compile(r"(\d{1,3})\s+U\.\s?S\.\s+(\d{1,4})")


def _two_part_target(name: str, pattern: re.Pattern[str]) -> TargetReader:
    """``{first}-{second}`` from a two-part cite, or the printed form unresolved."""

    def read(value: str, _context: CitationContext) -> tuple[str, bool, str]:
        parts = pattern.search(value)
        if parts is None:
            return canonical_alnum(value), False, name
        return f"{parts.group(1)}-{parts.group(2)}", True, name

    read.__name__ = f"two_part_{name}"
    return read


def _printed_id_target(name: str) -> TargetReader:
    """The identifier exactly as its publisher spells it, upper-cased.

    The canonical form the *measurement* compares on strips the separators
    (``GAO24106221``), while the key a consumer joins on keeps them
    (``gao/files.py``'s selection key and ``dockets.docket_id`` are both the
    hyphenated form); an en-dash a print sets becomes the hyphen the publisher
    uses.
    """

    def read(value: str, _context: CitationContext) -> tuple[str, bool, str]:
        return value.strip().upper().replace("–", "-"), True, name

    read.__name__ = f"printed_id_{name}"
    return read


def _committee_target(value: str, context: CitationContext) -> tuple[str, bool, str]:
    """The ``system_code`` a roster settled this candidate to, or the candidate itself.

    An unresolved candidate is still stored, keyed on its own canonical printed
    form: it is evidence only the print holds, and dropping it would lose the
    committee this repository's pinned rosters happen not to reach. The row
    says which it is, so a consumer joining ``committees.system_code`` filters
    on one column instead of guessing from the key's shape.
    """
    canonical = canonical_alnum(value)
    outcome = context.committees.get(canonical) or CommitteeResolution(None, "unresolved")
    if outcome.system_code is None:
        return canonical, False, outcome.route
    return outcome.system_code, True, outcome.route


#: One occurrence a grammar-read rule found: ``(span_start, span_end, target
#: key, whether the key is the hosted table's own spelling)``.
type GrammarHit = tuple[int, int, str, bool]

#: How a grammar-read rule reads one whole text: every occurrence, in order.
#: "The grammar" is the pair of modules the stack shares -- ``citation_grammar``
#: and ``identifier_shapes`` -- and a change inside either moves no pattern
#: here, which is why ``tests/test_citations.py`` pins what the readers say
#: over the committed fixtures as well as what they are called.
type GrammarReader = Callable[[str], Iterator[GrammarHit]]

#: The grammar's refusals that leave a key's coordinates as printed: each is
#: about the cite's *scope* -- ``et seq.``, a note, a subpart pairing, a range
#: end it could not read -- and not about the title, part or section the key
#: is built from. An allowlist on purpose: any other refusal, including one
#: the grammar gains later, publishes its key unresolved.
_SCOPE_ONLY_REFUSALS: frozenset[str | None] = frozenset(
    {
        None,
        "open_ended_reference_unresolved",
        "note_target_unresolved",
        "ambiguous_part_scope",
        "range_end_unread",
        "usc_open_ended_reference_unresolved",
        "usc_note_position_unresolved",
    }
)


def _usc_section_hits(text: str) -> Iterator[GrammarHit]:
    """``42 U.S.C. 7401-7671q`` is ``42-7401`` and ``42-7671q``: a range is its two endpoints, on one span.

    The key is ``{title}-{section}`` in the grammar's section spelling --
    lower-cased, with subsection detail, trailing punctuation and zero pads
    left off -- and an appendix title carries the ``A`` ``law_code_sections``
    spells it with (``50A-2401``). A chapter names no section and is not read.
    Unresolved where the grammar refuses the coordinates themselves, where a
    list member was reached past a Statutes cite (the grammar cannot tell a
    resumed section from that law's own page), and at the end of an
    *abbreviated* span such as ``1484-86``, which the grammar expanded rather
    than read. A hyphen the grammar cannot order stays one token
    (``4801-4582``), as the grammar keeps it.
    """
    for occurrence in citation_grammar.find_usc_citations(text):
        citation = occurrence.citation
        # The occurrence retains damaged source text, but its readable prefix
        # names a different section ("2151p1" must not link to "2151p").
        if occurrence.refusal == "usc_coordinate_continuation_unresolved":
            continue
        if citation.authority_type != "usc" or citation.usc_title is None or citation.usc_section is None:
            continue
        title = f"{citation.usc_title}{'A' if citation.usc_appendix else ''}"
        trusted = occurrence.refusal in _SCOPE_ONLY_REFUSALS and not citation.usc_section_after_statute
        yield occurrence.start, occurrence.end, f"{title}-{citation.usc_section}", trusted
        if citation.usc_section_end is not None:
            stated = citation.usc_section_span_rule == citation_grammar.USC_SPAN_STATED
            yield occurrence.start, occurrence.end, f"{title}-{citation.usc_section_end}", trusted and stated


def _cfr_section_hits(text: str) -> Iterator[GrammarHit]:
    """``40 CFR part 60`` is ``40-60`` and ``40 CFR 60.5`` is ``40-60.5``: a section is spelled with its part.

    Every case of the part label reads (``part``, ``Part``, ``Parts``,
    ``PART``), a plural label's list is one key per part, and a ``through``
    range is its two endpoints on one span. A *hyphen* between two numbers is
    not split: the grammar refuses it as ambiguous, because real section
    numbers carry one (``46 CFR 1.01-15``), so ``40 CFR Part 1500-1508`` keeps
    the printed token and is unresolved. Unresolved too where the title cannot
    exist or the part's digit run is longer than any real part's. A title with
    no part (``40 CFR``) names nothing and is not read. A subpart-letter list
    names its part once: the link table has no subpart key. The grammar still
    retains the complete qualifier text and any ambiguity verdict.
    """
    for occurrence in citation_grammar.find_cfr_citations(text, expand_qualifiers=False):
        citation = occurrence.citation
        endpoints = (
            (citation.start, citation.end) if isinstance(citation, citation_grammar.CfrCitationRange) else (citation,)
        )
        trusted = occurrence.refusal in _SCOPE_ONLY_REFUSALS
        for endpoint in endpoints:
            if endpoint.cfr_part is None:
                continue
            plausible = endpoint.title_is_possible and endpoint.part_is_plausible is not False
            key = citation_grammar.cfr_key(endpoint.cfr_title, endpoint.cfr_part, endpoint.cfr_section)
            yield occurrence.start, occurrence.end, key, trusted and plausible


def _public_law_hits(text: str) -> Iterator[GrammarHit]:
    """``Pub. L. No. 118-31`` is ``118-public-31``: the ``laws`` identity, joined, with integer parts.

    Always ``public``: the grammar reads only the public spellings, and the
    Congress comes from the cite itself. Unresolved below the first Congress
    whose laws are numbered (the 57th), where the print's number is damage
    (``Pub. L. 04-13``) rather than a law.
    """
    for occurrence in citation_grammar.find_public_law_citations(text):
        congress, _, number = str(occurrence.citation.public_law).partition("-")
        numbered = int(congress) >= citation_grammar.PL_FIRST_NUMBERED_CONGRESS
        yield occurrence.start, occurrence.end, natural_key(congress, "public", number), numbered


def _statutes_hits(text: str) -> Iterator[GrammarHit]:
    """``136 Stat. 1234`` is ``136-1234``: ``{volume}-{page}``, with a lettered volume or page kept whole.

    ``70A Stat. 157`` is ``70A-157`` and ``113 Stat. 1501A-293`` is
    ``113-1501A-293``; a range of lettered pages is its two pages on one span.
    Unresolved where the volume cannot carry a law of the Public Law printed
    beside it -- one of the two is damaged, and nothing here says which.
    """
    for occurrence in citation_grammar.find_statute_citations(text):
        citation = occurrence.citation
        volume = citation.statute_volume_text or citation.statute_volume
        pages = citation.statute_page_text.split(" to ") if citation.statute_page_text else [str(citation.statute_page)]
        consistent = citation.statute_volume_matches_public_law is not False
        for page in pages:
            yield occurrence.start, occurrence.end, f"{volume}-{page}", consistent


def _federal_register_hits(text: str) -> Iterator[GrammarHit]:
    """``89 FR 12345`` and ``88 Fed. Reg. 12,345`` are ``{volume}-{page}``, the pair the host resolves.

    The Register's own ``FR`` spelling reads, which the 001 pattern -- the
    Bluebook ``Fed. Reg.`` alone -- did not; a thousands comma is the page's.
    """
    for occurrence in citation_grammar.find_federal_register_citations(text):
        citation = occurrence.citation
        yield occurrence.start, occurrence.end, f"{citation.volume}-{citation.page}", True


_FY_DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_FY_MAIN_PATTERN = re.compile(
    r"\b(?:(?P<fy_abbrev>FYs?)|fiscal\s+years?)\s*['’]?(?P<y1>(?:19|20)\d{2}|\d{2})"
    rf"(?:(?:(?P<punct_conn>\s*[-{_FY_DASHES}/]\s*)"
    r"|\s+(?:(?P<word_conn>to|through|thru)|(?P<list_conn>and))\s+)"
    r"(?:(?P<y2_fy>FYs?)\s*|(?P<y2_full>fiscal\s+years?)\s+)?(?P<y2_apos>['’])?(?P<y2>(?:19|20)\d{2}|\d{2}))?\b",
    re.IGNORECASE,
)
_FY_ENDING_PATTERN = re.compile(
    r"\bfiscal\s+year\s+ending\s+September\s+30,\s*(?P<y1>(?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_FY_MAX_RANGE_SPAN = 20


def _expand_two_digit_fy(two_digit: int) -> int | None:
    if two_digit <= 49:
        return 2000 + two_digit
    if two_digit >= 70:
        return 1900 + two_digit
    return None


def _resolve_second_fy(match: re.Match[str], y1: int) -> int | None:
    y2_str = match.group("y2")
    if y2_str is None:
        return None
    if len(y2_str) == 4:
        y2 = int(y2_str)
        return y2 if 1900 <= y2 <= 2100 else None
    two_digit = int(y2_str)
    if match.group("y2_fy") is not None or match.group("y2_apos") is not None:
        if match.group("punct_conn") is not None or match.group("word_conn") is not None:
            candidate = (y1 // 100) * 100 + two_digit
            if candidate < y1 and candidate + 100 - y1 <= _FY_MAX_RANGE_SPAN:
                candidate += 100
            if y1 <= candidate <= y1 + _FY_MAX_RANGE_SPAN and 1900 <= candidate <= 2100:
                return candidate
        return _expand_two_digit_fy(two_digit)
    if match.group("punct_conn") is not None and match.group("y2_full") is None:
        candidate = (y1 // 100) * 100 + two_digit
        if candidate < y1 and candidate + 100 - y1 <= _FY_MAX_RANGE_SPAN:
            candidate += 100
        return candidate if 1900 <= candidate <= 2100 else None
    return None


def _iter_fiscal_year_spans(text: str) -> Iterator[tuple[int, int, int]]:
    """Yield ``(span_start, span_end, year)`` in document order across all fiscal-year forms."""
    occurrences: list[tuple[int, int, int]] = []
    pos = 0
    while (match := _FY_MAIN_PATTERN.search(text, pos)) is not None:
        y1_end = match.end("y1")
        y1_str = match.group("y1")
        if len(y1_str) == 2:
            if not match.group("fy_abbrev"):
                pos = y1_end
                continue
            y1 = _expand_two_digit_fy(int(y1_str))
            if y1 is None:
                pos = y1_end
                continue
        else:
            y1 = int(y1_str)
        if not 1900 <= y1 <= 2100:
            pos = y1_end
            continue
        start, full_end = match.start(), match.end()
        y2 = _resolve_second_fy(match, y1)
        if y2 is not None:
            if match.group("punct_conn") is not None or match.group("word_conn") is not None:
                if y1 <= y2 <= y1 + _FY_MAX_RANGE_SPAN:
                    for yr in range(y1, y2 + 1):
                        occurrences.append((start, full_end, yr))
                    pos = full_end
                    continue
            elif match.group("list_conn") is not None:
                occurrences.append((start, full_end, y1))
                if y2 != y1:
                    occurrences.append((start, full_end, y2))
                pos = full_end
                continue
        occurrences.append((start, y1_end, y1))
        pos = y1_end

    for match in _FY_ENDING_PATTERN.finditer(text):
        yr = int(match.group("y1"))
        if 1900 <= yr <= 2100:
            occurrences.append((match.start(), match.end(), yr))

    occurrences.sort(key=lambda item: (item[0], item[2], item[1]))
    yield from occurrences


def _fiscal_year_hits(text: str) -> Iterator[GrammarHit]:
    """Read case-insensitive ``FY`` / ``fiscal year(s)`` references and expand multi-year ranges to ``FY{year}``."""
    for start, end, year in _iter_fiscal_year_spans(text):
        yield start, end, f"FY{year}", True


def _committee_report_hits(text: str) -> Iterator[GrammarHit]:
    for occ in citation_grammar.find_committee_report_citations(text):
        cite = occ.citation
        suffix = f"-pt{cite.part}" if cite.part is not None else ""
        yield occ.start, occ.end, f"{cite.congress}-{cite.report_type}-{cite.number}{suffix}", True


def _executive_report_hits(text: str) -> Iterator[GrammarHit]:
    for occ in citation_grammar.find_executive_report_citations(text):
        cite = occ.citation
        suffix = f"-pt{cite.part}" if cite.part is not None else ""
        yield occ.start, occ.end, f"{cite.congress}-erpt-{cite.number}{suffix}", True


def _roll_call_vote_hits(text: str) -> Iterator[GrammarHit]:
    for occ in citation_grammar.find_roll_call_citations(text):
        cite = occ.citation
        yield occ.start, occ.end, f"{cite.scheme}-{cite.vote_number}", True


def _treaty_cite_hits(text: str) -> Iterator[GrammarHit]:
    for occ in citation_grammar.find_treaty_citations(text):
        cite = occ.citation
        key = f"{cite.series}:{cite.number}" if cite.number is not None else f"{cite.series}:{cite.volume}-{cite.page}"
        yield occ.start, occ.end, key, True


def _nomination_hits(text: str) -> Iterator[GrammarHit]:
    for occ in citation_grammar.find_nomination_citations(text):
        cite = occ.citation
        if cite.congress is not None:
            yield occ.start, occ.end, f"{cite.congress}-PN{cite.number}", True
        else:
            yield occ.start, occ.end, cite.nomination_id, False


def _gao_decision_hits(text: str) -> Iterator[GrammarHit]:
    for occ in citation_grammar.find_gao_decision_citations(text):
        yield occ.start, occ.end, occ.citation.decision_id, True


def _omb_instrument_hits(text: str) -> Iterator[GrammarHit]:
    for occ in citation_grammar.find_omb_citations(text):
        cite = occ.citation
        yield occ.start, occ.end, f"{cite.instrument_kind.lower()}:{cite.number}", True


def extract_fiscal_years(text: str) -> tuple[int, ...]:
    """Distinct 4-digit fiscal years cited in ``text``, preserving first-seen order across expanded ranges."""
    if not isinstance(text, str):
        raise CitationError(f"text must be a string, not {type(text).__name__}")
    seen: list[int] = []
    for _start, _end, year in _iter_fiscal_year_spans(text):
        if year not in seen:
            seen.append(year)
    return tuple(seen)


@lru_cache(maxsize=1)
def _identifiers_in(text: str) -> tuple[IdentifierCandidate, ...]:
    """The prose detector's reading of one text, kept for the next rule that asks.

    Two rules read the same detection -- ``rin`` and ``docket_number`` -- and it
    was a fifth of a whole document's reading time done twice. One entry: the
    last text read is held until the next one replaces it.
    """
    return tuple(detect_identifier_shapes(text))


#: A label that says the number after it is an OMB control number, which a
#: FEMA collection can shape like a RIN ("OMB Number: 1660-NW32"): 2 of the 21
#: RINs the identifier detector read that the 002 labelled rule did not, in the
#: parsing survey's Federal Register texts.
_OMB_NUMBER_LABEL = re.compile(r"\bOMB\s+(?:control\s+)?(?:numbers?|nos?\.?|#)\s*[:#]?\s*$", re.IGNORECASE)


def _identifier_reader(
    kind: IdentifierKind, key: Callable[[str], str | None], *, refused_after: re.Pattern[str] | None = None
) -> GrammarReader:
    """Every identifier of ``kind`` the prose detector finds, keyed by ``key``; a value it cannot key is not read.

    The detector arbitrates overlaps -- a docket inside a Regulations.gov
    document id is the document's -- and its spans index the text as printed.
    ``refused_after`` is a label that, ending right before a candidate, says
    the candidate is another system's number.
    """

    def read(text: str) -> Iterator[GrammarHit]:
        for candidate in _identifiers_in(text):
            start, end = candidate.span
            if candidate.kind is not kind or (value := key(candidate.value)) is None:
                continue
            if refused_after is not None and refused_after.search(text, max(0, start - 40), start):
                continue
            yield start, end, value, True

    read.__name__ = f"identifier_shapes_{kind.value}"
    return read


@dataclass(frozen=True, slots=True)
class CitationRule:
    """One measured extraction rule, what it joins to, and what it must reject.

    A rule is read one of two ways, and exactly one. A ``pattern`` carries no
    capturing group, so one match is one string on every reader (a test holds
    it to that); a rule that needs the match's parts reads them in its own
    ``target`` with a second, local pattern, which keeps the measured pattern
    byte-identical to what was measured. A ``reader`` is the citation grammar:
    it reads the whole text and states each occurrence's span and key itself,
    because what it recognises -- lists, ranges, reversed ``part 60 of title
    40`` forms -- is not one match of one pattern. ``index_pattern`` exists
    because the two sides spell the same fact differently and both sides
    reduce to ``canonical`` before the rollup tool compares them, so a key the
    index already states is never counted as something only the document
    holds. ``version`` moves when the pattern or reader, the rejects or the
    target reader changes, and is a zero-padded decimal because a merge orders
    this column as a string.
    """

    name: str
    version: str
    #: The namespace the key belongs to, never what a host holds: a host's tables change without this module, and
    #: every stored row repeats the label. Not in the rule-set digest, so a relabel re-reads nothing by itself.
    target_table: str
    target_key_shape: str
    pattern: str | None = None
    #: The citation grammar's reading of this kind, for a rule it reads.
    reader: GrammarReader | None = None
    rejects: tuple[str, ...] = ()
    note: str = ""
    #: How the *index* spells this key, when that differs from the print.
    index_pattern: str | None = None
    #: Both sides are reduced to this form before being compared.
    canonical: Callable[[str], str] = canonical_alnum
    #: The hosted key one match names.  Defaults to ``canonical``.
    target: TargetReader | None = None

    def __post_init__(self) -> None:
        if (self.pattern is None) == (self.reader is None):
            raise CitationError(f"{self.name}: a rule is read by a pattern or by the grammar, and by exactly one")

    @property
    def source(self) -> str:
        """What reads this rule: its pattern, or the name of the grammar reader."""
        return self.pattern if self.reader is None else f"reader:{self.reader.__name__}"

    def compiled(self) -> re.Pattern[str]:
        if self.pattern is None:
            raise CitationError(f"{self.name} is read by the citation grammar, not by a pattern")
        return re.compile(self.pattern)

    def compiled_index(self) -> re.Pattern[str]:
        return re.compile(self.index_pattern) if self.index_pattern else self.compiled()

    def reads(self, text: str) -> bool:
        """Whether this rule finds anything at all in ``text`` -- what a reject must never do."""
        if self.reader is not None:
            return next(self.reader(text), None) is not None
        return self.compiled().search(text) is not None

    def target_key(self, matched: str, context: CitationContext) -> tuple[str, bool, str]:
        reader = self.target or _target_from_canonical(self.name, self.canonical)
        return reader(matched, context)


CITATION_RULES: tuple[CitationRule, ...] = (
    CitationRule(
        name="bill_number",
        version="007",
        pattern=BILL_NUMBER_PATTERN,
        target_table="congress_bills",
        target_key_shape="bill_id: {congress}-{bill_type}-{number}, from the Congress set beside it, else a "
        "subheading's, else the caller's",
        rejects=(
            "HR department",
            "S. Smith",
            "H. R.",
            "Res. 2024 budget",
            "600 U. S. 183",
            "603 U.S. 25",
            "HR974",
            "S4601",
            "ANALYSIS. 12",
            "R.S. 2477",
            "W.S. 11-6-302",
            "CLAUSE S 2(N), (O), OR (P) OF RULE XI",
            "S. Con. Res.\n2022:",
            "H.R.39|",
            "S.12|",
            "H.R.39|1",
        ),
        note="chamber designator plus number; the Congress must come from the document's own statement of it",
        target=_bill_target,
    ),
    # The four kinds below have been read by the citation grammar since their
    # 002 (2026-09-23, consolidation items B4 and A10). Their 001 patterns
    # published keys that do not parse back -- a trailing ``.`` or ``-``, an
    # en dash, a U.S.C. range as one token, a zero-padded law number -- all
    # with ``target_resolved`` true, and read only lower-case singular
    # ``part``; see ``docs/research/parsing-survey-2026-09-23.md`` section 2.
    CitationRule(
        name="public_law",
        version="003",
        reader=_public_law_hits,
        target_table="laws",
        target_key_shape="(congress, law_type, number), joined: {congress}-public-{number}",
        rejects=("Public Lands", "P.L. Smith", "Pub L", "Republic Law 5", "Pub. L. Rev."),
        note=(
            "001 read four spellings with one pattern; the grammar also reads a space after the dash "
            "('Public Law 92- 463') and a dotted separator, and does not read a zero-padded number"
        ),
    ),
    CitationRule(
        name="statutes_at_large",
        version="002",
        reader=_statutes_hits,
        target_table="laws",
        target_key_shape=(
            "{volume}-{page}, a lettered volume or page kept whole; rebuilt from the print, not copied: "
            "laws.statutes_at_large_cite spells the same cite 140 Stat. 846"
        ),
        rejects=("Stat. of the Union", "12 State 45"),
        note="001 required a period and a space ('86 Stat.770' and '116 Stat 2962' went unread)",
    ),
    CitationRule(
        name="usc_section",
        version="005",
        reader=_usc_section_hits,
        target_table="law_code_sections",
        target_key_shape="{usc_title}-{usc_section}; an appendix title as {title}A; a range as its two endpoints",
        rejects=("U.S. Code of conduct", "42 USC for", "42 U.S.C. chapter 85"),
    ),
    CitationRule(
        name="cfr_section",
        version="004",
        reader=_cfr_section_hits,
        target_table="cfr sections",
        target_key_shape="{title}-{part}, or {title}-{part}.{section} where a section is cited",
        rejects=("CFR is the", "40 CRF 60", "A40 CFR 60", "3 CFR, 1977 Comp., p. 123"),
    ),
    # Three more read through the grammar modules since 2026-09-23, each
    # moving its version: 001 of ``federal_register_cite`` read only the
    # Bluebook ``Fed. Reg.`` and missed the Register's own ``89 FR 12345``;
    # 002 of ``docket_number`` cut ``EPA-HQ-OAR-2004-0015`` to
    # ``OAR-2004-0015`` and read ITC investigations (``731-TA-1199-1200``) as
    # dockets; 002 of ``rin`` kept its own copy of the RIN shape and needed
    # the ``RIN`` label, so a list (``RINs 1018-AU04, 1018-AU09``) gave its
    # first member only.
    CitationRule(
        name="federal_register_cite",
        version="002",
        reader=_federal_register_hits,
        target_table="federal_register",
        target_key_shape="{volume}-{start_page}; the host resolves document_number by that pair",
        rejects=("Fed. Reg. of the", "88 Federal agencies", "88 fr 123", "76 R 11462"),
    ),
    CitationRule(
        name="rin",
        version="004",
        reader=_identifier_reader(IdentifierKind.RIN, published_rin, refused_after=_OMB_NUMBER_LABEL),
        target_table="federal_register",
        target_key_shape="the bare RIN, as regulation_id_numbers_json spells it: identifier_shapes.PUBLISHED_RIN",
        # A RIN-shaped damage or placeholder is detected and never keyed.
        rejects=("RIN of the", "RIN 1234", "RIN 1625-AAOO", "RIN 2060-XXXX", "OMB Number: 1660-NW32"),
        note=(
            "87 distinct RINs across the eight House activity reports and none in any CRPT MODS: "
            "the family's largest single citation yield, and invisible to a 60-page read"
        ),
    ),
    CitationRule(
        name="gao_product_id",
        version="002",
        pattern=r"\bGAO[-–]\d{2}[-–]\d{3,6}(?:[A-Z]{1,3})?(?![0-9A-Za-z_-]|\.[0-9A-Za-z])",
        target_table="gao products (product id as GAO prints it)",
        target_key_shape="product_id as GAO-YY-NNNNN",
        rejects=("GAO reported", "GAO-2026", "GAO-23-106156.pdf"),
        target=_printed_id_target("gao_product_id"),
    ),
    CitationRule(
        name="crs_report_id",
        version="001",
        pattern=r"\b(?:R|RL|RS|IF|IN|LSB|IG|MM)\d{4,6}\b",
        target_table="crs reports (Congress.gov crsreport)",
        target_key_shape="report_id as the publisher spells it",
        rejects=("R 1234", "RL-31312"),
    ),
    CitationRule(
        name="bioguide_id",
        version="001",
        pattern=r"\b[A-Z]\d{6}\b",
        target_table="members",
        target_key_shape="bioguide_id",
        rejects=("A 000375", "AB000375"),
        note=(
            "measured zero across all ten families: a bioguide id is an identifier the publishers assign "
            "and do not print, so this rule states a negative result rather than reaching a key"
        ),
    ),
    CitationRule(
        name="docket_number",
        version="003",
        reader=_identifier_reader(IdentifierKind.DOCKET, normalize_docket_reference),
        target_table="dockets",
        target_key_shape="docket_id as Regulations.gov spells it: identifier_shapes.normalize_docket_reference",
        rejects=("FAA 2016 6907", "ABC-16-0001", "731-TA-1199-1200", "MM Docket No. 98-213", "ER00-2089-000"),
        note="38 distinct agency dockets across the eight House activity reports; no CRPT MODS states one",
    ),
    CitationRule(
        name="case_docket_number",
        version="001",
        # Not preceded by ``L.``: ``Pub. L. No. 89-136`` is a public law, and the
        # first rule read it as a circuit docket in the GAO sample.
        pattern=r"(?<!L\.)(?<!L\. )\bNo\.\s?\d{2}[-–]\d{1,4}\b",
        target_table="courtlistener clusters",
        target_key_shape="docket_number as {term}-{sequence}",
        rejects=("No. 25", "Number 24-1001", "Pub. L. No. 89-136", "P.L. No. 89-136"),
        note=(
            "any federal case number printed in this shape, not only a Supreme Court docket: "
            "a GAO report cites circuit and district dockets the same way"
        ),
        target=_two_part_target("case_docket_number", _DOCKET_PARTS),
    ),
    CitationRule(
        name="us_reports_cite",
        version="002",
        pattern=r"\b\d{1,3}\s+U\.\s?S\.\s+\d{1,4}\b",
        target_table="supreme court cases (United States Reports volume and page)",
        target_key_shape="{volume}-{page} of the United States Reports, as printed: 600 U.S. 1 is 600-1",
        rejects=("U.S. Government", "600 US 1"),
        target=_two_part_target("us_reports_cite", _US_REPORTS_PARTS),
    ),
    CitationRule(
        name="committee_name",
        version="002",
        # A *candidate* finder, not a committee. A committee report wraps the
        # name across lines and runs it into the following prose, so this rule
        # alone yielded 90 distinct values over the eight activity reports --
        # five of them dates (``Committee on June``), 46 line-wrap prefixes of
        # each other (``Committee on Agri`` / ``Committee on Agriculture``) and
        # several running into a chairman's name. A month is rejected here; the
        # rest is settled by ``resolve_committee_names`` against the chamber
        # rosters, and only a resolved ``system_code`` is a committee.
        pattern=(
            r"\bCommittee on (?:the )?(?!"
            + "|".join(MONTHS)
            + r")[A-Z][A-Za-z']+(?:[, ]{1,2}(?:and )?[A-Z][A-Za-z']+){0,5}"
        ),
        target_table="committees",
        target_key_shape="system_code, through the chamber rosters; the canonical printed name when none settles it",
        rejects=("committee on the matter", "Committee of the Whole", "Committee on June 5"),
        target=_committee_target,
    ),
    CitationRule(
        name="dollar_amount",
        version="001",
        pattern=r"\$[\d,]+(?:\.\d+)?(?:\s?(?:million|billion|trillion))?",
        target_table="dollar amounts (the financial_changes amount shape)",
        target_key_shape="the amount as printed, punctuation removed",
        rejects=("$ per", "USD 400"),
    ),
    CitationRule(
        name="fiscal_year",
        version="002",
        reader=_fiscal_year_hits,
        target_table="fiscal years",
        target_key_shape="FY{year}, case-insensitive across FY / fiscal year(s) with multi-year ranges expanded",
        rejects=("FY of", "fiscal years", "FY 123", "fiscal year 12", "satisfy 24"),
    ),
    CitationRule(
        name="committee_report",
        version="001",
        reader=_committee_report_hits,
        target_table="committee reports (Congress.gov committeeReport)",
        target_key_shape="{congress}-{hrpt|srpt|crpt}-{number}[-pt{part}]",
        rejects=("Report of the", "H. Rept. on", "S. Exec. Rept. 118-4"),
    ),
    CitationRule(
        name="executive_report",
        version="001",
        reader=_executive_report_hits,
        target_table="senate executive reports",
        target_key_shape="{congress}-erpt-{number}[-pt{part}]",
        rejects=("Executive Summary", "H. Rept. 118-123"),
    ),
    CitationRule(
        name="roll_call_vote",
        version="001",
        reader=_roll_call_vote_hits,
        target_table="congressional roll call and record votes",
        target_key_shape="{roll_call|record_vote}-{vote_number}",
        rejects=("agreed to by a roll call 52-48", "roll call of members", "Record Vote\n2024"),
    ),
    CitationRule(
        name="treaty_cite",
        version="001",
        reader=_treaty_cite_hits,
        target_table="treaties and treaty series",
        target_key_shape="{series}:{congress}-{number} or {series}:{volume}-{page}",
        rejects=("Treaty of Ghent", "Treaty Doc. on"),
    ),
    CitationRule(
        name="nomination_id",
        version="001",
        reader=_nomination_hits,
        target_table="presidential nominations (Congress.gov nomination)",
        target_key_shape="{congress}-PN{number} when Congress is stated, else PN{number} unresolved",
        rejects=("PN junction", "PN1234.pdf", "APN123"),
    ),
    CitationRule(
        name="gao_decision",
        version="001",
        reader=_gao_decision_hits,
        target_table="comptroller general decisions (B-number file id)",
        target_key_shape="Comptroller General file number as B-NNNNNN[.N]",
        rejects=("B-52 bomber", "B-12 vitamin", "B-402003.2.1", "B-10000.123", "B-402003.pdf"),
    ),
    CitationRule(
        name="omb_instrument",
        version="001",
        reader=_omb_instrument_hits,
        target_table="omb circulars bulletins and memoranda",
        target_key_shape="{circular|bulletin|memorandum}:{number}",
        rejects=("OMB Number: 1660-NW32", "OMB Circular on", "OMB Circular A-11.pdf"),
    ),
)


CITATION_RULES_BY_NAME: Mapping[str, CitationRule] = {rule.name: rule for rule in CITATION_RULES}

#: The kinds ``document_citations`` stores: every rule that reaches a key some
#: table or publisher addresses.  Three of the sixteen are left out and each
#: for its own reason -- ``bioguide_id`` because no print states one (measured
#: zero across ten families; the *index* states it, and
#: ``house_activity_reports.submitted_by_bioguide_id`` carries that), and
#: ``dollar_amount`` and ``fiscal_year`` because they are quantities rather
#: than links and address nothing.
#:
#: ``rin`` and ``docket_number`` are stored because they are the activity
#: reports' largest real yield: the
#: [MODS re-check](../../../docs/research/pdf-yield-mods-recheck-2026-09-20.md)
#: found 87 distinct RINs and 38 agency dockets across the eight prints, none
#: of them in any CRPT MODS, where the bills and laws the rollup led with are
#: all already stated.
DOCUMENT_CITATION_KINDS: tuple[str, ...] = (
    "bill_number",
    "public_law",
    "statutes_at_large",
    "usc_section",
    "cfr_section",
    "federal_register_cite",
    "rin",
    "gao_product_id",
    "crs_report_id",
    "docket_number",
    "case_docket_number",
    "us_reports_cite",
    "committee_name",
)

#: Congressional-procedural and cross-agency guidance citation rules backed by
#: :mod:`spicy_docs.interpretation.citation_grammar`, selectable via ``find_citations(kinds=...)``
#: while keeping :data:`DOCUMENT_CITATION_KINDS` sealed to the ``document_citations`` schema.
PROCEDURAL_CITATION_KINDS: tuple[str, ...] = (
    "committee_report",
    "executive_report",
    "roll_call_vote",
    "treaty_cite",
    "nomination_id",
    "gao_decision",
    "omb_instrument",
)


def _rule_set_version(rules: Sequence[CitationRule]) -> str:
    """A digest over every rule's name, version, pattern or grammar reader **and rejects**.

    Derived, not written: editing a pattern moves this even when someone
    forgets to move that rule's own ``version``, and the pinned test then names
    both. The rejects are in the input because they are part of the rule -- a
    reject that is no longer asserted cannot fail -- and so is the target
    reader's name, because swapping which function builds the published key
    changes that key without touching the pattern. It cannot see a change
    *inside* a reader; that is what the per-rule ``version`` is for.
    """
    joined = "\n".join(
        f"{rule.name}|{rule.version}|{rule.source}|{'|'.join(rule.rejects)}"
        f"|{getattr(rule.target, '__name__', 'canonical')}"
        for rule in rules
    )
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]


#: The identity of the whole rule set, for a row that states which rules
#: produced a document's counts.
CITATION_RULE_SET_VERSION = _rule_set_version(CITATION_RULES)


# --- findings ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CitationFinding:
    """One occurrence of one cite, with where in the normalized text it was read.

    ``span_start`` and ``span_end`` are character offsets into the same text
    the rule ran over -- the normalized text a ``BodyText`` carries, never the
    publisher's bytes -- so a consumer holding that text can re-read the span.
    ``page`` is the one-based place, in the rendition's own page sequence, of
    the page the match *starts* on -- a PDF's file position, not the folio
    printed on it -- and is ``None`` for a rendition that states no page
    boundary; a match that straddles a boundary is attributed to the page it
    began on.
    """

    kind: str
    rule_version: str
    target_key: str
    target_table: str
    target_resolved: bool
    #: How this key was reached. Bill references include the Congress context
    #: basis. For ``committee_name`` it is one of :data:`COMMITTEE_ROUTES`: the
    #: two roster lookups (``exact``, ``roster_prefix``) are a different kind
    #: of claim from the two inferences (``name_prefix``, ``sibling_prefix``),
    #: and a consumer wanting only lookups filters on this.
    target_rule: str
    matched_text: str
    span_start: int
    span_end: int
    page: int | None


def page_starts(pages: Sequence[str]) -> tuple[int, ...]:
    """The offset each page's text begins at in ``"\\n".join(pages)``."""
    offsets: list[int] = []
    cursor = 0
    for page in pages:
        offsets.append(cursor)
        cursor += len(page) + 1
    return tuple(offsets)


def find_citations(
    text: str,
    *,
    pages: Sequence[str] | None = None,
    kinds: Sequence[str] = DOCUMENT_CITATION_KINDS,
    congress: int | None = None,
    bill_congress_policy: str = "document_fallback",
    committees: Sequence[tuple[str, str]] = (),
    chamber_committees: Mapping[str, Sequence[tuple[str, str]]] | None = None,
) -> tuple[CitationFinding, ...]:
    """Every cite the named rules find in one document's normalized text.

    ``pages`` is that same text's per-page split and is proved against ``text``
    rather than trusted, because a page map that does not rejoin would
    attribute every span to the wrong page silently; ``None`` means every
    finding's page is NULL, the honest answer rather than page 1. ``congress``
    is what a bare bill designator belongs to (see :class:`CitationContext`)
    wherever the print states no other for it, beside the bill
    (:func:`inline_congresses`) or in a subheading over it
    (:func:`congress_subheading_scopes`), and ``committees`` is the roster vocabulary from
    :func:`committee_vocabulary`, read for the chamber whose print this is.
    ``bill_congress_policy="explicit_only"`` refuses the document-level fallback;
    unsupported historical prose then stays unresolved rather than acquiring a
    possibly wrong Congress. The compatibility default ``document_fallback``
    retains that behavior but names its basis in ``target_rule``. It is not
    qualified for arbitrary historical prose. Neither policy infers a Congress
    from the current date. ``chamber_committees`` is each chamber's own vocabulary
    (``committee_vocabulary(..., own_only=True)``), for a committee name the
    print qualifies with its chamber (:data:`NAMED_CHAMBER`): ``Senate
    Committee on Armed Services`` in a House report is the Senate's, and a
    Senate-named name no Senate committee reaches stays unresolved rather than
    taking the House's. A named chamber with no entry there resolves through
    ``committees`` like any other name. Findings come back in ``(kind, span)`` order,
    which is stable and independent of the rules' own order. Raises
    ``CitationError`` for non-string text, a page split that does not rejoin,
    or an unknown rule name.
    """
    if not isinstance(text, str):
        raise CitationError(f"text must be a string, not {type(text).__name__}")
    if bill_congress_policy not in {"document_fallback", "explicit_only"}:
        raise CitationError("bill_congress_policy must be document_fallback or explicit_only")
    starts: tuple[int, ...] = ()
    if pages is not None:
        if "\n".join(pages) != text:
            raise CitationError("the page split does not rejoin to the text the rules run over")
        starts = page_starts(pages)
    unknown = [name for name in kinds if name not in CITATION_RULES_BY_NAME]
    if unknown:
        raise CitationError(f"no such citation rule: {', '.join(unknown)}")

    rules = [CITATION_RULES_BY_NAME[name] for name in kinds]
    matches: dict[str, list[tuple[str, int, int]]] = {
        rule.name: [(m.group(0), m.start(), m.end()) for m in rule.compiled().finditer(text)]
        for rule in rules
        if rule.reader is None
    }

    # A printed committee name is a candidate until a roster settles it, and it
    # is settled over the whole document at once: the sibling-prefix rule reads
    # the other candidates this document printed.
    candidates = sorted({canonical_alnum(value) for value, _, _ in matches.get("committee_name", ())})
    context = CitationContext(congress=congress, committees=resolve_committee_names(candidates, committees))
    # A name the print qualifies with a chamber is settled among that chamber's
    # committees, over the same candidates so its siblings still count; a name
    # with no chamber word before it reads exactly as before.
    named_contexts = {
        chamber: CitationContext(congress=congress, committees=resolve_committee_names(candidates, vocabulary))
        for chamber, vocabulary in (chamber_committees or {}).items()
        if candidates
    }

    # A bill's Congress is the print's nearest statement of it: the one set
    # right after the bill, else a Congress subheading's over it, else the
    # caller's for the whole document.
    bill_spans = [(start, end) for _matched, start, end in matches.get("bill_number", ())]
    stated = inline_congresses(text, bill_spans) if bill_spans else {}
    scopes = congress_subheading_scopes(text) if bill_spans else ()
    scope_starts = [start for start, _end, _congress in scopes]

    def context_at(rule: CitationRule, start: int) -> CitationContext:
        if rule.name == "bill_number":
            own = stated.get(start)
            basis = "inline_congress"
            if own is None:
                index = bisect.bisect_right(scope_starts, start) - 1
                if index >= 0 and start < scopes[index][1]:
                    own = scopes[index][2]
                    basis = "congress_subheading"
            if own is not None:
                return replace(context, congress=own, congress_basis=basis)
            if bill_congress_policy == "explicit_only" and congress is not None:
                return replace(context, congress=None, congress_basis="document_fallback_refused")
            return context
        if rule.name != "committee_name" or not named_contexts:
            return context
        return named_contexts.get(named_chamber(text, start) or "", context)

    findings: list[CitationFinding] = []
    for rule in rules:
        if rule.reader is None:
            hits = [
                (start, end, *rule.target_key(matched, context_at(rule, start)))
                for matched, start, end in matches[rule.name]
            ]
        else:
            hits = [(start, end, key, resolved, rule.name) for start, end, key, resolved in rule.reader(text)]
        # The table's identity is (kind, key, span start): the grammar can
        # reach one key at one offset twice -- two of its forms over one span
        # -- and that is one citation, not two.
        seen: set[tuple[str, int]] = set()
        for start, end, target, resolved, route in hits:
            if (target, start) in seen:
                continue
            seen.add((target, start))
            findings.append(
                CitationFinding(
                    kind=rule.name,
                    rule_version=rule.version,
                    target_key=target,
                    target_table=rule.target_table,
                    target_resolved=resolved,
                    target_rule=route,
                    matched_text=text[start:end],
                    span_start=start,
                    span_end=end,
                    page=None if not starts else bisect.bisect_right(starts, start),
                )
            )
    findings.sort(key=lambda finding: (finding.kind, finding.span_start, finding.target_key))
    return tuple(findings)


def rejected_lookalikes() -> dict[str, list[str]]:
    """Each rule's rejects that its pattern matches anyway; empty when all rules hold.

    The same shape the rollup measurement publishes as ``spot_check_failures``,
    so the tool and the test assert one thing.
    """
    failures: dict[str, list[str]] = {}
    for rule in CITATION_RULES:
        bad = [candidate for candidate in rule.rejects if rule.reads(candidate)]
        if bad:
            failures[rule.name] = bad
    return failures


__all__ = [
    "BILL_NUMBER_PATTERN",
    "BILL_TYPES_BY_LENGTH",
    "CITATION_RULES",
    "CITATION_RULES_BY_NAME",
    "CITATION_RULE_SET_VERSION",
    "COMMITTEE_CHAMBERS",
    "COMMITTEE_ROUTES",
    "CONGRESS_CHAMBER",
    "CONGRESS_SUBHEADING",
    "DOCUMENT_CITATION_KINDS",
    "INLINE_CONGRESS",
    "MONTHS",
    "NAMED_CHAMBER",
    "PROCEDURAL_CITATION_KINDS",
    "CitationContext",
    "CitationError",
    "CitationFinding",
    "CitationRule",
    "CommitteeResolution",
    "GrammarHit",
    "GrammarReader",
    "bill_type_and_number",
    "canonical_alnum",
    "committee_vocabulary",
    "congress_subheading_scopes",
    "extract_fiscal_years",
    "find_citations",
    "inline_congresses",
    "named_chamber",
    "page_starts",
    "rejected_lookalikes",
    "resolve_committee_names",
]
