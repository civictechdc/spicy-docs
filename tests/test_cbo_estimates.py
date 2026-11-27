"""The CBO letter rule: the recital gate, the located span, the publisher's reason, and the version.

Every fixture is a bounded excerpt of a real GovInfo CRPT body; the manifest
pins each cut and the rule version moves with any pattern, reject or threshold.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest

from spicy_docs.extraction.body_text import rendition_text
from spicy_docs.interpretation import cbo_estimates as rules
from spicy_docs.interpretation.cbo_estimates import (
    ABSENCE_REASONS,
    ACCOMPANIES,
    CBO_ESTIMATE_RULE,
    CBO_ESTIMATE_RULE_VERSION,
    COVER_RECITAL,
    DIRECTOR_ATTRIBUTION,
    ESTIMATE_APPROVAL,
    HEADINGS,
    LETTER_PATTERNS,
    CboEstimateError,
    LetterPattern,
    _rule_version,
    heading_blocks,
    read_cbo_estimate,
    recital_bill_id,
)
from spicy_docs.schemas import COMMITTEE_REPORT_CBO_LETTERS, COMMITTEE_REPORTS, DOCUMENT_CITATIONS, HEARING_TRANSCRIPTS
from spicy_docs.schemas.committee_report_tables import shape_committee_report, shape_committee_report_cbo_letter
from spicy_docs.schemas.tables import digest

FIXTURES = Path(__file__).parent / "fixtures" / "cbo_estimates"


def body(package: str) -> str:
    """The full text of one fixture excerpt."""
    return (FIXTURES / f"{package}.txt").read_text(encoding="utf-8")


# --- branch (a): the recital decides, and nothing else does -------------------------


@pytest.mark.parametrize(
    ("package", "declared"),
    [
        ("CRPT-118hrpt53", True),
        ("CRPT-118hrpt780", True),
        ("CRPT-118hrpt951", True),
        ("CRPT-118srpt298", True),
        ("CRPT-118hrpt18", False),
        ("CRPT-118hrpt111", False),
        ("CRPT-118srpt99", False),
    ],
)
def test_the_cover_recital_is_the_gate(package: str, declared: bool) -> None:
    """The cover recital is the gate: the finding's report_states_estimate follows it and carries the rule and
    version.
    """
    finding = read_cbo_estimate(body(package))
    assert finding.report_states_estimate is declared
    assert finding.rule == CBO_ESTIMATE_RULE
    assert finding.rule_version == CBO_ESTIMATE_RULE_VERSION


def test_a_heading_over_a_missing_estimate_is_not_an_estimate() -> None:
    """CRPT-118hrpt18 prints a CBO heading and then says the estimate was not available."""
    finding = read_cbo_estimate(body("CRPT-118hrpt18"))
    assert finding.heading_rule == "cbo_estimate"
    assert finding.report_states_estimate is False
    assert finding.letters == ()


def test_a_signature_and_a_dateline_outside_the_gate_are_not_a_letter() -> None:
    """CRPT-118srpt99's Director line is a witness list and its dateline is the committee's own."""
    text = body("CRPT-118srpt99")
    assert "Director, Congressional Budget Office." in text
    assert "Washington, DC, March 1, 2023." in text
    finding = read_cbo_estimate(text)
    assert finding.report_states_estimate is False
    assert finding.letters == ()


def test_the_cover_states_the_bill_the_report_accompanies() -> None:
    """The cover states the bill the report accompanies, and the bill key uses the package's Congress, never the
    print's.
    """
    finding = read_cbo_estimate(body("CRPT-118hrpt53"))
    assert finding.accompanies == "H.R. 801"
    assert recital_bill_id(finding, 118) == "118-hr-801"
    # The Congress is the package's, never the print's: the cover states none.
    assert recital_bill_id(finding, None) is None
    assert recital_bill_id(finding, 119) == "119-hr-801"


def test_a_cover_naming_no_measure_yields_no_bill_key() -> None:
    """A cover naming no measure yields no bill key."""
    finding = read_cbo_estimate(body("CRPT-118srpt99"))
    assert finding.accompanies is None
    assert recital_bill_id(finding, 118) is None


# --- branch (b): the located span ---------------------------------------------------


@pytest.mark.parametrize(
    ("package", "heading_rule", "chars", "end_rule", "signatory"),
    [
        ("CRPT-118hrpt53", "cbo_estimate", 3791, "director_attribution", "Phillip L. Swagel"),
        ("CRPT-118hrpt780", "cbo_cost_estimate", 1488, "director_attribution", "Phillip L. Swagel"),
        ("CRPT-118hrpt951", "cost_estimate_prepared_by_cbo", 5869, "director_attribution", "Phillip L. Swagel"),
        ("CRPT-118srpt298", "cbo_cost_estimate", 3042, "next_heading_in_series", None),
    ],
)
def test_a_declared_letter_is_located_end_to_end(
    package: str, heading_rule: str, chars: int, end_rule: str, signatory: str | None
) -> None:
    """A declared letter is located end to end with its rule, signatory, span, digest and re-readable heading."""
    text = body(package)
    finding = read_cbo_estimate(text)
    (located,) = finding.letters
    assert located.heading_rule == heading_rule
    # The heading opens the letter, so it is the letter's fact and not the part's.
    assert (finding.heading, finding.heading_rule) == (None, None)
    assert located.end_rule == end_rule
    assert located.signatory == signatory
    assert located.letter_date is None  # a 118th-Congress letter prints no dateline
    start, end = located.span
    assert end - start == chars
    letter = text[start:end]
    assert located.sha256 == "sha256:" + hashlib.sha256(letter.encode("utf-8")).hexdigest()
    # The span opens on the heading the rule named, so it is re-readable from it.
    assert located.heading.casefold() in re.sub(r"\s+", " ", letter[:120]).casefold()


def test_the_span_ends_after_the_attribution_not_before_it() -> None:
    """The letter span ends after the Director attribution, not before it."""
    text = body("CRPT-118hrpt780")
    finding = read_cbo_estimate(text)
    tail = text[slice(*finding.letters[0].span)]
    assert tail.rstrip().endswith("(For Phillip L. Swagel, Director, Congressional Budget Office).")


def test_a_heading_gpo_wrapped_across_two_lines_is_one_heading() -> None:
    """A heading GPO wrapped across two lines reads as one heading."""
    text = body("CRPT-118hrpt951")
    assert "PREPARED BY THE CONGRESSIONAL\n" in text
    finding = read_cbo_estimate(text)
    assert finding.letters[0].heading == "COST ESTIMATE PREPARED BY THE CONGRESSIONAL BUDGET OFFICE"


def test_the_fallback_end_stops_at_the_next_heading_in_the_same_series() -> None:
    """CRPT-118srpt298's estimate is a table with no attribution; VI. ends where VII. begins."""
    text = body("CRPT-118srpt298")
    finding = read_cbo_estimate(text)
    assert text[finding.letters[0].span[1] :].lstrip().startswith("VII. Changes in Existing Law")


def test_a_table_of_contents_entry_is_not_a_heading() -> None:
    """A contents page names the CBO section on every one of these reports.

    Two guards keep it out: GPO prints those entries at indent 0 to 2, below
    the paragraph indent, and they carry dot leaders.  The fixtures are cut
    past the contents pages, so this is constructed from the shapes the whole
    bodies print -- CRPT-118hrpt53 line 59, -118hrpt951 line 63 and
    -118srpt289 line 113, all of which the rule skipped when it was run over
    the 17 retained bodies whole.
    """
    flush = "\nCongressional Budget Office Estimate.............................     4\n\n"
    indented = "\n       VI. Congressional Budget Office Cost Estimate........................ 3\n\n"
    for contents in (flush, indented):
        recital = "\n      [Including cost estimate of the Congressional Budget Office]\n\n"
        finding = read_cbo_estimate(recital + contents)
        assert finding.report_states_estimate is True
        assert finding.heading is None
        assert finding.letters == ()


# --- branch (c): requested-empty, with the publisher's reason -----------------------


@pytest.mark.parametrize(
    ("package", "rule", "phrase"),
    [
        ("CRPT-118hrpt18", "not_available", "Congressional Budget Act of 1974 was not available"),
        ("CRPT-118hrpt111", "not_received", "The Committee has requested but not received"),
    ],
)
def test_the_publishers_own_reason_is_returned_whole(package: str, rule: str, phrase: str) -> None:
    """The publisher's own absence reason is returned whole under its rule and span."""
    text = body(package)
    finding = read_cbo_estimate(text)
    assert finding.absence_rule == rule
    start, end = finding.absence_span
    assert finding.absence_reason == text[start:end].strip()
    assert phrase in " ".join(finding.absence_reason.split())
    assert "Congressional Budget Office" in finding.absence_reason


def test_a_reason_is_read_under_a_heading_no_pattern_matched() -> None:
    """The reason is not gated on a heading: CRPT-118hrpt111's heading is in the set only after this build."""
    finding = read_cbo_estimate(body("CRPT-118hrpt111"))
    assert finding.absence_reason is not None
    assert finding.report_states_estimate is False


def test_a_declared_letter_reports_no_absence_reason() -> None:
    """A declared letter reports no absence reason or rule."""
    finding = read_cbo_estimate(body("CRPT-118hrpt53"))
    assert finding.absence_reason is None
    assert finding.absence_rule is None


def test_a_dropped_graphic_is_not_a_missing_estimate() -> None:
    """``[GRAPHIC(S) NOT AVAILABLE IN TIFF FORMAT]`` appears in most of these reports."""
    text = "A report.\n\n[GRAPHIC(S) NOT AVAILABLE IN TIFF FORMAT]\n\nThe Congressional Budget Office.\n"
    assert read_cbo_estimate(text).absence_reason is None


def test_a_reason_paragraph_that_never_names_cbo_is_not_one() -> None:
    """A reason paragraph that never names CBO is not an absence reason."""
    text = "A report.\n\n    The witness requested was not available on the scheduled date.\n"
    assert read_cbo_estimate(text).absence_reason is None


# --- the rules themselves -----------------------------------------------------------


@pytest.mark.parametrize("pattern", LETTER_PATTERNS, ids=lambda p: p.name)
def test_every_pattern_refuses_its_own_lookalikes(pattern: LetterPattern) -> None:
    """Every pattern refuses every one of its own lookalikes."""
    compiled = pattern.compiled(re.MULTILINE | re.IGNORECASE)
    for reject in pattern.rejects:
        assert compiled.search(reject) is None, f"{pattern.name} matched {reject!r}"


@pytest.mark.parametrize("pattern", LETTER_PATTERNS, ids=lambda p: p.name)
def test_every_pattern_states_why_it_exists(pattern: LetterPattern) -> None:
    """Every pattern states why it exists and uses a lowercase name."""
    assert pattern.reason.strip()
    assert pattern.name == pattern.name.lower()


def test_the_signatory_does_not_absorb_the_sentence_before_it() -> None:
    """The House block closes '...Deputy Director of Budget Analysis.' one line above the name."""
    finding = read_cbo_estimate(body("CRPT-118hrpt53"))
    assert finding.letters[0].signatory == "Phillip L. Swagel"


def test_the_rule_version_moves_when_a_pattern_changes() -> None:
    """Widening a pattern moves the rule version."""
    widened = tuple(replace(p, pattern=p.pattern + "?") if p.name == "cover_recital" else p for p in LETTER_PATTERNS)
    assert _rule_version(widened) != CBO_ESTIMATE_RULE_VERSION


def test_the_rule_version_moves_when_a_reject_is_deleted() -> None:
    """Deleting a reject moves the rule version, since an unasserted reject cannot fail."""
    stripped = tuple(replace(p, rejects=()) if p.name == "cover_recital" else p for p in LETTER_PATTERNS)
    assert _rule_version(stripped) != CBO_ESTIMATE_RULE_VERSION


def test_the_rule_version_is_pinned() -> None:
    """The rule version is pinned to its digest."""
    assert CBO_ESTIMATE_RULE_VERSION == "7967093c912f"
    assert _rule_version() == "7967093c912f"


@pytest.mark.parametrize(
    ("name", "index"),
    [
        (name, None)
        for name in (
            "COVER_RECITAL",
            "ACCOMPANIES",
            "DIRECTOR_ATTRIBUTION",
            "FOR_DIRECTOR",
            "FOR_DIRECTOR_UNNAMED_TITLE",
            "NAMED_DIRECTOR",
            "NAMED_SIGNATURE",
            "ENCLOSURE",
            "ESTIMATE_APPROVAL",
            "LETTERHEAD",
            "DATELINE",
            "SIGNATORY",
        )
    ]
    + [("HEADINGS", index) for index in range(len(HEADINGS))]
    + [("ABSENCE_REASONS", index) for index in range(len(ABSENCE_REASONS))],
)
@pytest.mark.parametrize("field", ["pattern", "flags", "rejects"])
def test_every_letter_rule_input_moves_the_version(monkeypatch, name, index, field) -> None:
    """Every letter-rule input moves the version."""
    current = getattr(rules, name)
    pattern = current if index is None else current[index]
    value = {
        "pattern": pattern.pattern + "(?:)",
        "flags": pattern.flags ^ re.IGNORECASE,
        "rejects": (*pattern.rejects, "another lookalike"),
    }[field]
    changed = replace(pattern, **{field: value})
    monkeypatch.setattr(rules, name, changed if index is None else (*current[:index], changed, *current[index + 1 :]))
    assert rules._rule_version() != CBO_ESTIMATE_RULE_VERSION


@pytest.mark.parametrize("name", ["_REASON_REQUIRES", "_NUMBERING", "_DOT_LEADER", "_WHITESPACE", "_PARAGRAPH_BREAK"])
@pytest.mark.parametrize("change_flags", [False, True])
def test_every_auxiliary_pattern_and_flags_move_the_version(monkeypatch, name, change_flags) -> None:
    """Every auxiliary pattern and flag moves the version."""
    pattern = getattr(rules, name)
    changed = re.compile(
        pattern.pattern if change_flags else pattern.pattern + "(?:)",
        pattern.flags ^ re.IGNORECASE if change_flags else pattern.flags,
    )
    monkeypatch.setattr(rules, name, changed)
    assert rules._rule_version() != CBO_ESTIMATE_RULE_VERSION


@pytest.mark.parametrize("name", ["_MIN_HEADING_INDENT", "_MAX_HEADING_LINES", "_MAX_HEADING_CHARS", "_RULE_REVISION"])
def test_every_threshold_and_revision_moves_the_version(monkeypatch, name) -> None:
    """Every threshold and revision moves the version."""
    monkeypatch.setattr(rules, name, getattr(rules, name) + 1)
    assert rules._rule_version() != CBO_ESTIMATE_RULE_VERSION


def test_heading_punctuation_moves_the_version(monkeypatch) -> None:
    """Heading punctuation moves the version."""
    monkeypatch.setattr(rules, "_HEADING_TRAILING_CHARS", ".:")
    assert rules._rule_version() != CBO_ESTIMATE_RULE_VERSION


def test_the_reason_guard_changes_the_finding_and_version_together(monkeypatch) -> None:
    """The reason guard changes the finding and the version together."""
    text = body("CRPT-118hrpt18")
    assert rules.read_cbo_estimate(text).absence_rule == "not_available"
    monkeypatch.setattr(rules, "_REASON_REQUIRES", re.compile("this text never appears"))
    assert rules.read_cbo_estimate(text).absence_reason is None
    assert rules._rule_version() != CBO_ESTIMATE_RULE_VERSION


def test_absence_scan_keeps_rule_priority_and_exact_paragraph_boundaries() -> None:
    """The absence scan keeps rule priority and exact paragraph boundaries."""
    first = "Congressional Budget Office: requested but not received."
    second = "  Congressional Budget Office: was not available.  "
    text = first + "\n\n\n" + second
    finding = read_cbo_estimate(text)
    assert finding.absence_rule == "not_available"
    assert finding.absence_reason == second.strip()
    assert finding.absence_span == (len(first) + 3, len(text))


@pytest.mark.parametrize(
    ("package", "span", "signatory"),
    [
        ("CRPT-118hrpt53", (5333, 8974), "PHILLIP L. SWAGEL"),
        ("CRPT-118hrpt276", (6922, 8651), "PHILLIP L. SWAGEL"),
        ("CRPT-118hrpt930", (10896, 22673), "Phillip L. Swagel"),
        ("CRPT-118srpt289", (14332, 19670), "Phillip L. Swagel"),
    ],
)
def test_four_retained_pdf_texts_locate_the_declared_letter(package, span, signatory) -> None:
    """Four retained PDF texts locate the declared letter with the pinned span, digest, signatory and end rule."""
    text = (FIXTURES / "pdf" / f"{package}.txt").read_text()
    pins = json.loads((FIXTURES / "pdf" / "sources.json").read_text())[package]
    assert digest(text) == pins["textSha256"]
    assert len(text) == pins["textChars"]
    finding = read_cbo_estimate(text)
    assert finding.report_states_estimate is True
    (letter,) = finding.letters
    assert letter.span == span
    assert letter.sha256 == pins["letterSha256"]
    assert letter.end_rule == "director_attribution"
    assert letter.signatory == signatory
    assert text[span[0] : span[1]].startswith(letter.heading) or text[span[0] :].startswith("VI. ")
    assert text[span[0] : span[1]].endswith("Budget Office.")


@pytest.mark.parametrize(
    "lookalike",
    [
        "CONGRESSIONAL BUDGET OFFICE COST ESTIMATE.............. 4",
        "THE CONGRESSIONAL BUDGET OFFICE COST ESTIMATE WAS NOT AVAILABLE.",
        "Congressional Budget Office Cost Estimate",
    ],
)
def test_flush_heading_rule_refuses_contents_prose_and_mixed_case(lookalike) -> None:
    """The flush heading rule refuses contents prose and mixed case."""
    text = "[Including cost estimate of the Congressional Budget Office]\n" + lookalike
    assert read_cbo_estimate(text).heading is None


def test_a_flush_uppercase_heading_and_signature_cannot_replace_the_recital() -> None:
    """A flush uppercase heading and signature cannot replace the recital."""
    text = "CONGRESSIONAL BUDGET OFFICE COST ESTIMATE\nDirector, Congressional Budget Office."
    finding = read_cbo_estimate(text)
    assert finding.report_states_estimate is False
    assert finding.letters == ()


def test_the_heading_vocabulary_is_a_floor_and_says_so() -> None:
    """Eight spellings, and the set exists only to locate a span the recital already declared."""
    assert len(HEADINGS) == 8
    assert {p.name for p in HEADINGS} == {
        "statement_of_cbo_cost_estimate",
        "cbo_cost_estimate",
        "cbo_estimate",
        "cbo_estimate_compound",
        "cost_estimate_prepared_by_cbo",
        "committee_cost_estimate",
        "estimated_costs",
        "cost_of_legislation",
    }


def test_heading_blocks_skip_body_paragraphs() -> None:
    """Heading blocks skip indented body paragraphs, which match no heading."""
    text = "    The Committee finds that the bill\nwould result in no new budget authority.\n"
    assert [block.text for block in heading_blocks(text)] == ["The Committee finds that the bill"]
    # ...and that one-line block matches no heading in the vocabulary.
    assert read_cbo_estimate(text).heading is None


def test_heading_blocks_read_the_numbering_series() -> None:
    """Heading blocks read the numbering series."""
    text = "\n      VI. Congressional Budget Office Cost Estimate\n\n\n     C. Something Else\n\n     7. A Third\n"
    assert [(b.text, b.series) for b in heading_blocks(text)] == [
        ("Congressional Budget Office Cost Estimate", "roman"),
        ("Something Else", "letter"),
        ("A Third", "arabic"),
    ]


@pytest.mark.parametrize("value", [None, 17, b"bytes"])
def test_the_rule_refuses_anything_that_is_not_text(value: object) -> None:
    """The rule refuses non-text input."""
    with pytest.raises(CboEstimateError, match="text must be a string"):
        read_cbo_estimate(value)


def test_the_recital_pattern_is_the_statutory_line_and_not_a_substring() -> None:
    """The recital pattern matches the statutory line, not an inline substring."""
    inline = "The report says [Including cost estimate of the Congressional Budget Office] in passing.\n"
    assert read_cbo_estimate(inline).report_states_estimate is False
    printed = "\n      [Including cost estimate of the Congressional Budget Office]\n\n"
    assert read_cbo_estimate(printed).report_states_estimate is True


# --- the fixtures' own provenance ---------------------------------------------------


@pytest.mark.parametrize(("directory", "suffix"), [(FIXTURES, ".htm"), (FIXTURES / "pdf", ".pdf")])
def test_retained_fixture_pins(directory: Path, suffix: str) -> None:
    """Each excerpt is what its manifest says it is, and names the source it was cut from.

    The PDF directory also holds four whole texts, pinned by ``textChars`` and
    read by ``test_four_retained_pdf_texts_locate_the_declared_letter``; only
    its excerpts carry ``keptRanges``.
    """
    manifest = json.loads((directory / "sources.json").read_text())
    assert set(manifest) == {path.stem for path in directory.glob("*.txt")}
    excerpts = {package: pins for package, pins in manifest.items() if "keptRanges" in pins}
    assert excerpts
    for package, pins in excerpts.items():
        excerpt = (directory / f"{package}.txt").read_text(encoding="utf-8")
        assert len(excerpt) == pins["excerptChars"]
        assert hashlib.sha256(excerpt.encode("utf-8")).hexdigest() == pins["excerptSha256"]
        assert pins["excerptChars"] < pins["fullTextChars"]
        kept = pins["keptRanges"]
        assert all(a < b for a, b in kept) and all(b <= c for (_, b), (c, _) in pairwise(kept))
        assert f"[omitted: characters {kept[-1][1]}-{pins['fullTextChars']} of the full extracted text]" in excerpt
        assert pins["url"].endswith(f"/{package}{suffix}")
        assert len(pins["sourceSha256"]) == 64
        assert pins["why"].strip()


def test_the_recital_and_attribution_patterns_are_spelled_once() -> None:
    """The two load-bearing markers are constants, not literals repeated in the reader."""
    source = (Path(__file__).parents[1] / "src/spicy_docs/interpretation/cbo_estimates.py").read_text()
    assert source.count(r"\[Including cost estimate of the Congressiona[l]? Budget Office\]") == 1
    assert source.count(COVER_RECITAL.pattern) == 1
    assert source.count(DIRECTOR_ATTRIBUTION.pattern) == 1
    assert source.count(ACCOMPANIES.pattern) == 1
    assert {p.name for p in ABSENCE_REASONS} == {"not_available", "not_received"}


# --- the link: the estimate columns on the package-keyed report row ------------------


class _Capture:
    """A minimal capture over one response body."""

    body = b""
    requested_url = "https://www.govinfo.gov/content/pkg/CRPT-118hrpt53/html/CRPT-118hrpt53.htm"
    resolved_url = requested_url
    byte_size = 21080
    sha256 = "sha256:" + "0" * 64
    observed_at = "2026-09-20T14:57:19Z"


class _Identity:
    """A minimal package identity."""

    package_id = "CRPT-118hrpt53"
    collection = "CRPT"
    congress = 118
    document_type = "hrpt"
    number = "53"


class _Summary:
    """A minimal package summary."""

    title = "Securing the Border for Public Health Act of 2023"
    date_issued = "2023-05-11"
    last_modified = "2023-05-12T00:00:00Z"


class _Part:
    """A report published in one part: the part is the package's own stem, and unnumbered."""

    part_id = "CRPT-118hrpt53"
    part_number = None


class _Body:
    """The three things ``_package_row`` reads and the part the row is, and nothing this test does not need."""

    identity = _Identity()
    summary = _Summary()
    body_capture = _Capture()
    format = "htm"
    part = _Part()

    class body:
        media_type = "text/html"


def report_row(package: str, **kwargs: object) -> dict[str, str | None]:
    """Shape one committee-report row over the given text and capture."""
    text = body(package)
    finding = read_cbo_estimate(text)
    return COMMITTEE_REPORTS.checked(
        shape_committee_report(
            _Body(),
            text_sha256=digest(text),
            estimate=finding,
            recital_bill_id=recital_bill_id(finding, 118),
            **kwargs,
        )
    )


def letter_rows(text: str, *, package: str = "CRPT-118hrpt53") -> list[dict[str, str | None]]:
    """Shape every committee_report_cbo_letters row of one part's text."""
    return [
        COMMITTEE_REPORT_CBO_LETTERS.checked(
            shape_committee_report_cbo_letter(
                letter, package_id=package, part_id=package, seq=seq, last_modified="2023-02-01T00:00:00Z"
            )
        )
        for seq, letter in enumerate(read_cbo_estimate(text).letters)
    ]


def test_a_reprinted_letter_lands_on_its_own_row_with_its_span() -> None:
    """The part row counts the letter; the letter row carries its span, rule fields and self-checking digest."""
    text = body("CRPT-118hrpt53")
    row = report_row("CRPT-118hrpt53")
    assert row["report_states_estimate"] == "true"
    assert row["recital_bill_id"] == "118-hr-801"
    assert row["estimate_rule"] == CBO_ESTIMATE_RULE
    assert row["estimate_rule_version"] == CBO_ESTIMATE_RULE_VERSION
    assert row["cbo_letter_count"] == "1"
    assert row["estimate_absence_reason"] is None
    assert (row["estimate_heading"], row["estimate_heading_rule"]) == (None, None)  # it opens the letter
    (letter,) = letter_rows(text)
    assert COMMITTEE_REPORT_CBO_LETTERS.key(letter) == (
        "CRPT-118hrpt53",
        "CRPT-118hrpt53",
        "2023-02-01T00:00:00Z",
        "0",
    )
    assert letter["estimate_heading_rule"] == "cbo_estimate"
    assert letter["letter_end_rule"] == "director_attribution"
    assert letter["letter_signatory"] == "Phillip L. Swagel"
    assert letter["letter_date"] is None
    # The span indexes into the text the parent's text_sha256 digests, so the pair is self-checking.
    printed = text[int(letter["letter_span_start"]) : int(letter["letter_span_end"])]
    assert letter["letter_text_sha256"] == digest(printed)
    assert row["text_sha256"] == digest(text)


def test_an_omnibus_report_is_one_letter_row_per_letter_with_its_date() -> None:
    """The CRPT-105hrpt149 excerpt's three letters are three rows under one part, each dated by its own letterhead."""
    rows = letter_rows(pdf_body("CRPT-105hrpt149"), package="CRPT-105hrpt149")
    assert [row["letter_seq"] for row in rows] == ["0", "1", "2"]
    assert len({COMMITTEE_REPORT_CBO_LETTERS.key(row) for row in rows}) == 3
    assert [row["letter_date"] for row in rows] == ["1997-06-16", "1997-06-13", "1997-06-16"]


@pytest.mark.parametrize(
    ("dateline", "expected"),
    [
        ("Washington, DC, June 16, 1997.", "1997-06-16"),
        ("Washington, DC, June 16. 1997.", "1997-06-16"),
        ("Washington, DC, June 31, 1997.", None),
        ("Washington, DC, 1997.", None),
    ],
)
def test_the_letter_date_is_the_letterheads_calendar_date_or_null(dateline: str, expected: str | None) -> None:
    """A dateline that is not a calendar date publishes NULL, never a repaired one."""
    head = "U.S. CONGRESS,\nCONGRESSIONAL BUDGET OFFICE,\n" + dateline + "\nHon. A. CHAIR,\n"
    (letter,) = read_cbo_estimate(RECITAL + head + "Sincerely,\nJUNE E. O'NEILL, Director.\n").letters
    assert letter.letter_date == expected


LIVE_PART_HEADINGS = json.loads((FIXTURES / "live_part_headings.json").read_text())


def test_the_fixture_is_every_live_part_heading_that_opens_no_letter() -> None:
    """The fixture is the whole selection from live generation 670476640e83, each excerpt cut from its row's body.

    115 rows: 110 undeclared reports' CBO sections saying no estimate was received and 5 declared reports whose letter
    is not located; 3 of them now have a letter this reader locates elsewhere in the part.
    """
    assert LIVE_PART_HEADINGS["generation"].startswith("sha256:670476640e83")
    parts = LIVE_PART_HEADINGS["parts"]
    assert len(parts) == 115
    assert sum(not part["reportStatesEstimate"] for part in parts.values()) == 110
    assert {name for name, part in parts.items() if part["letters"]} == {
        "CRPT-108hrpt155-pt1",
        "CRPT-108hrpt437",
        "CRPT-111hrpt385-pt1",
    }
    for part in parts.values():
        kept = part["keptRanges"]
        assert all(a < b for a, b in kept) and all(b < c for (_, b), (c, _) in pairwise(kept))
        assert part["excerpt"].endswith(
            f"[omitted: characters {kept[-1][1]}-{part['fullTextChars']} of the full extracted text]\n"
        )


@pytest.mark.parametrize("part_id", sorted(LIVE_PART_HEADINGS["parts"]))
def test_every_live_part_heading_with_no_letter_stays_on_the_part_row(part_id: str) -> None:
    """Dropping the per-letter columns (owner Q2) must not stop publishing a heading no letter opens.

    Each case is a live committee_reports row with estimate_heading set and no letter span.  Its excerpt keeps the
    recital line, the first heading block and every located letter whole; the whole body reads to the same finding
    (ss-uep5 receipt, 2026-10-31).  Where the reader now locates a letter, it opens elsewhere -- on its letterhead or
    on a later CBO heading -- so the committee's own ``COMMITTEE COST ESTIMATE`` heading is still the part's.
    """
    part = LIVE_PART_HEADINGS["parts"][part_id]
    finding = read_cbo_estimate(part["excerpt"])
    row = COMMITTEE_REPORTS.checked(shape_committee_report(_Body(), estimate=finding))
    assert row["estimate_heading"] == part["estimateHeading"]
    assert row["estimate_heading_rule"] is not None
    assert row["report_states_estimate"] == ("true" if part["reportStatesEstimate"] else "false")
    assert row["cbo_letter_count"] == str(part["letters"])
    assert all(letter.heading != part["estimateHeading"] for letter in finding.letters)


def test_a_refused_estimate_lands_with_the_publishers_reason_and_no_span() -> None:
    """A refused estimate lands with the publisher's reason and no span or digest."""
    row = report_row("CRPT-118hrpt18")
    assert row["report_states_estimate"] == "false"
    assert row["cbo_letter_count"] == "0"
    assert letter_rows(body("CRPT-118hrpt18")) == []
    assert row["estimate_absence_rule"] == "not_available"
    assert "was not available" in " ".join(row["estimate_absence_reason"].split())


def test_no_rule_run_is_null_and_not_false() -> None:
    """A row with no rule run is NULL, not false."""
    row = COMMITTEE_REPORTS.checked(shape_committee_report(_Body()))
    assert row["report_states_estimate"] is None
    assert row["estimate_rule"] is None
    assert row["estimate_absence_reason"] is None
    assert row["estimate_heading"] is None
    assert row["cbo_letter_count"] is None


def test_the_nineteen_package_columns_keep_their_order_and_the_rest_are_appended() -> None:
    """The nineteen package columns keep their order, with every estimate column appended after them."""
    assert COMMITTEE_REPORTS.columns[:19] == (
        "package_id",
        "collection",
        "congress",
        "report_type",
        "report_number",
        "chamber",
        "title",
        "date_issued",
        "last_modified",
        "bill_id",
        "format",
        "media_type",
        "requested_url",
        "resolved_url",
        "byte_size",
        "sha256",
        "observed_at",
        "page_count",
        "text_sha256",
    )
    # The part columns came after the estimate columns (decision 29), the
    # body-completeness pair after both (2026-09-25), and the letter count
    # last when the per-letter columns moved to their own table (ss-uep5).
    assert COMMITTEE_REPORTS.columns[-5:] == (
        "part_id",
        "part_number",
        "body_completeness",
        "text_derivation",
        "cbo_letter_count",
    )
    assert COMMITTEE_REPORTS.identity == ("package_id", "part_id", "last_modified")
    assert COMMITTEE_REPORTS.version_column == "last_modified"
    assert len(COMMITTEE_REPORTS.columns) == 32
    # One place per fact: a letter's own columns are on its row and nowhere on the part's.  The heading pair is
    # both tables' with a split meaning (the part's where it opens no letter), so it keeps its live position.
    shared_heading = {"estimate_heading", "estimate_heading_rule"}
    letter_only = set(COMMITTEE_REPORT_CBO_LETTERS.columns) - {"package_id", "part_id", "last_modified"}
    assert letter_only & set(COMMITTEE_REPORTS.columns) == shared_heading
    order = COMMITTEE_REPORTS.columns
    assert order.index("estimate_heading") == order.index("recital_bill_id") + 1
    assert order.index("estimate_heading_rule") + 1 == order.index("estimate_absence_reason")
    assert COMMITTEE_REPORT_CBO_LETTERS.identity == ("package_id", "part_id", "last_modified", "letter_seq")


def test_the_hearing_table_did_not_take_the_estimate_columns() -> None:
    """The hearing table did not take the estimate or part columns; the two share only the body-completeness pair."""
    shared = set(COMMITTEE_REPORTS.columns[19:]) & set(HEARING_TRANSCRIPTS.columns)
    assert shared == {"body_completeness", "text_derivation"}


def test_no_citation_kind_was_added_for_the_estimate() -> None:
    """No citation kind was added for the estimate; the link is a bill join."""
    assert "cbo" not in " ".join(DOCUMENT_CITATIONS.columns)
    assert "cbo_cost_estimate" not in DOCUMENT_CITATIONS.descriptions["cite_kind"]
    for package in sorted(json.loads((FIXTURES / "sources.json").read_text())):
        assert "cbo.gov/publication/" not in body(package)


# --- every letter, every signature: the 1997-2011 closes (ss-uep5) -------------------


def pdf_body(package: str) -> str:
    """The text of one PDF-rendition fixture."""
    return (FIXTURES / "pdf" / f"{package}.txt").read_text(encoding="utf-8")


#: CRPT-105hrpt149 letters 1, 2 and 7 of 11, each excerpt letter measured
#: identical (rules, length, signatory, digest) to the whole body's.
OMNIBUS_LETTERS = [
    (
        "COMMITTEE COST ESTIMATE",
        "committee_cost_estimate",
        "named_director+estimate_approval",
        10974,
        "JUNE E. O'NEILL",
    ),
    (
        "CONGRESSIONAL BUDGET OFFICE COST ESTIMATES",
        "cbo_cost_estimate",
        "for_director+estimate_approval",
        9881,
        "June E. O'Neill",
    ),
    (
        "VII. STATEMENT OF CBO COST ESTIMATE",
        "statement_of_cbo_cost_estimate",
        "for_director_unnamed_title+estimate_approval",
        16797,
        "June E. O'Neill",
    ),
]


def test_an_omnibus_report_returns_every_letter() -> None:
    """CRPT-105hrpt149's excerpt keeps three of its eleven letters, and the reader returns all three in order."""
    text = pdf_body("CRPT-105hrpt149")
    finding = read_cbo_estimate(text)
    assert finding.report_states_estimate is True
    assert len(finding.letters) == len(OMNIBUS_LETTERS)
    for letter, (opening, heading_rule, end_rule, chars, signatory) in zip(
        finding.letters, OMNIBUS_LETTERS, strict=True
    ):
        start, end = letter.span
        assert text[start:end].startswith(opening)
        assert letter.heading_rule == heading_rule
        assert letter.end_rule == end_rule
        assert end - start == chars
        assert letter.signatory == signatory
        assert letter.sha256 == digest(text[start:end])
        assert re.search(r"Analysis\.$", text[start:end])


def test_the_numbered_heading_opens_its_own_letter() -> None:
    """Letter 7 opens on the one numbered heading, ``VII. STATEMENT OF CBO COST ESTIMATE``.

    The action list asked to "pick the numbered heading"; of the 19 vocabulary
    headings in the whole CRPT-105hrpt149 body only this one is numbered, so a
    letter starts at the last heading before its own letterhead instead, which
    picks it here and the unnumbered ones elsewhere.
    """
    letter = read_cbo_estimate(pdf_body("CRPT-105hrpt149")).letters[2]
    assert letter.heading == "STATEMENT OF CBO COST ESTIMATE"


def test_a_heading_that_opens_a_letter_is_the_letters_not_the_parts() -> None:
    """The part's first heading opens letter 0 here, so only the letter carries it: one place per fact."""
    finding = read_cbo_estimate(pdf_body("CRPT-105hrpt149"))
    first = finding.letters[0]
    assert first.heading is not None
    assert (finding.heading, finding.heading_rule) == (None, None)
    assert first.signatory == "JUNE E. O'NEILL"
    assert first.letter_date == "1997-06-16"


def test_an_agency_heads_close_outside_a_cbo_letterhead_is_not_a_letter() -> None:
    """The OMB letter in CRPT-105hrpt149 closes ``FRANKLIN D. RAINES, Director.`` under an OMB dateline."""
    text = pdf_body("CRPT-105hrpt149")
    assert "FRANKLIN D. RAINES, Director." in text
    assert all("RAINES" not in (letter.signatory or "") for letter in read_cbo_estimate(text).letters)
    assert all("RAINES" not in text[slice(*letter.span)] for letter in read_cbo_estimate(text).letters)


def test_a_letter_with_no_heading_above_it_opens_on_its_letterhead() -> None:
    """CRPT-111hrpt385-pt1 prints the letter first and its ``Committee Cost Estimate`` heading after it."""
    text = body("CRPT-111hrpt385-pt1")
    (letter,) = read_cbo_estimate(text).letters
    start, end = letter.span
    assert letter.heading_rule == "letterhead"
    assert letter.heading is None
    assert text[start:end].lstrip().startswith("U.S. Congress,\n")
    assert "(For Douglas W. Elmendorf, Director)." in text[start:end]
    assert text[start:end].endswith("Assistant Director\nfor Budget Analysis.")
    assert letter.end_rule == "for_director+estimate_approval"
    assert letter.signatory == "Douglas W. Elmendorf"
    assert end - start == 8422
    assert text.index("Committee Cost Estimate\n") > end


@pytest.mark.parametrize("package", ["CRPT-118hrpt53", "CRPT-118hrpt780", "CRPT-118hrpt951"])
def test_a_118th_letter_is_still_one_letter_closed_by_the_attribution(package: str) -> None:
    """The 118th HTM letters keep exactly one letter, closed by the unchanged attribution."""
    (letter,) = read_cbo_estimate(body(package)).letters
    assert letter.end_rule == "director_attribution"


@pytest.mark.parametrize("package", ["CRPT-118hrpt53", "CRPT-118hrpt276", "CRPT-118hrpt930", "CRPT-118srpt289"])
def test_a_118th_estimate_approved_by_the_director_stays_the_attribution(package: str) -> None:
    """``Estimate approved by: Phillip L. Swagel, Director, Congressional Budget Office.`` is the attribution's."""
    (letter,) = read_cbo_estimate(pdf_body(package)).letters
    assert letter.end_rule == "director_attribution"


def test_the_118th_summary_table_keeps_its_series_fallback() -> None:
    """CRPT-118srpt298 prints no close at all, so the one letter still ends at the next heading in its series."""
    (letter,) = read_cbo_estimate(body("CRPT-118srpt298")).letters
    assert letter.end_rule == "next_heading_in_series"


RECITAL = "\n      [Including cost estimate of the Congressional Budget Office]\n\n"
LETTERHEAD_LINES = "U.S. CONGRESS,\nCONGRESSIONAL BUDGET OFFICE,\nWashington, DC, June 16, 1997.\nHon. A. CHAIR,\n"


def test_an_addressee_block_naming_the_director_is_not_a_close() -> None:
    """CRPT-105hrpt148 reprints a Joint Committee on Taxation letter *to* the Director; the base reader ended there."""
    text = (
        RECITAL
        + "COST ESTIMATE PREPARED BY THE CONGRESSIONAL BUDGET OFFICE\n"
        + "Mrs. JUNE O'NEILL,\nDirector, Congressional Budget Office, U.S. Congress, Washington, DC.\n"
        + "DEAR MRS. O'NEILL: The staff of the Joint Committee on Taxation has estimated.\n"
    )
    assert read_cbo_estimate(text).letters == ()


def test_an_approval_line_alone_never_opens_a_letter() -> None:
    """An approval line with no transmittal above it is no close: no letter is invented."""
    text = (
        RECITAL
        + "CONGRESSIONAL BUDGET OFFICE COST ESTIMATE\nSummary: no budgetary effect.\n"
        + "Estimate approved by: Paul N. Van de Water, Assistant Director\nfor Budget Analysis.\n"
    )
    assert read_cbo_estimate(text).letters == ()


def test_a_transmittal_with_no_enclosure_line_ends_at_its_close() -> None:
    """Without ``Enclosure.`` the approval that follows is not bridged to, and the end rule says so."""
    letter = LETTERHEAD_LINES + "Sincerely,\nJUNE E. O'NEILL, Director.\n1198\nTABLE\n"
    approval = "Estimate approved by: Paul N. Van de Water, Assistant Director\nfor Budget Analysis.\n"
    (found,) = read_cbo_estimate(RECITAL + letter + approval).letters
    assert found.end_rule == "named_director"
    assert found.heading_rule == "letterhead"


def test_every_enclosed_estimate_runs_to_its_last_approval_before_the_next_letter() -> None:
    """CRPT-105hrpt149's Ways and Means letter encloses three statements, each with its own approval line."""
    first = LETTERHEAD_LINES + "Sincerely,\nJUNE E. O'NEILL, Director.\nEnclosures.\nEstimate one.\n"
    approvals = (
        "Estimate approved by: Paul N. Van de Water, Assistant Director\nfor Budget Analysis.\nStatement two.\n"
        "Estimate approved by.\u2014Joseph Antos, Assistant Director for\nHealth and Human Resources.\n"
    )
    second = LETTERHEAD_LINES + "Sincerely,\nPAUL VAN DE WATER\n(For June E. O'Neill, Director).\n"
    text = RECITAL + first + approvals + second
    one, two = read_cbo_estimate(text).letters
    assert text[slice(*one.span)].endswith("Health and Human Resources.")
    assert one.end_rule == "named_director+estimate_approval"
    assert two.end_rule == "for_director"
    assert two.span[0] == text.rindex("U.S. CONGRESS,")


@pytest.mark.parametrize(
    ("lines", "ends"),
    [
        ("Estimate approved by: Paul N. Van de Water, Assistant Director\nfor Budget Analysis.", "Analysis."),
        ("Estimate approved by.\u2014Joseph Antos, Assistant Director for\nHealth and Human Resources.", "Resources."),
        ("Estimate approved by: Robert A. Sunshine, Deputy Assistant Di-\nrector for Budget Analysis.", "Analysis."),
        (
            (
                "The CBO staff contact is Robin Rudowitz. This\nestimate was approved by Paul N. Van de Water, "
                "Assistant Direc-\ntor for Budget Analysis."
            ),
            "Analysis.",
        ),
        ("Estimated approved by: Joseph Antos, Assistant Director for\nHealth and Human Resources.", "Resources."),
        ("Estimate Approved by: Peter H. Fontaine, Deputy Assistant Di-\nrector for Budget Analysis.", "Analysis."),
        (
            (
                "The CBO staff contact is James Horney. This estimate was ap-\nproved by Paul N. Van de Water, Assistant "
                "Director for Budget\nAnalysis."
            ),
            "Analysis.",
        ),
        (
            (
                "This estimate was prepared by Hester Grippando and approved by G. Thomas Woodward, Assistant\n"
                "Director for Tax Analysis."
            ),
            "Analysis.",
        ),
        # CRPT-106hrpt673-pt1, -106hrpt862-pt1 and -112hrpt80 hyphenate the noun itself.
        (
            (
                "The CBO staff contact for H.R. 4601 is Paul Cullinan. This esti-\nmate was approved by Robert A. "
                "Sunshine, Assistant Director for\nBudget Analysis."
            ),
            "Analysis.",
        ),
        (
            (
                "The CBO staff contact for this estimate is William Ma. The esti-\nmate was approved by Theresa "
                "Gullo, Deputy Assistant Director\nfor Budget Analysis."
            ),
            "Analysis.",
        ),
    ],
)
def test_the_approval_line_ends_at_the_period_that_ends_its_title(lines: str, ends: str) -> None:
    """The approval spellings measured in the 202 retained 105th-119th PDF bodies, wrapped as GPO printed them."""
    found = ESTIMATE_APPROVAL.compiled().search(lines + "\nNEXT HEADING\n")
    assert found is not None
    assert found.group(0).endswith(ends)


def test_a_curly_apostrophe_name_is_kept_as_printed() -> None:
    """``pdftotext`` prints U+2019 where the pipeline prints ASCII; either is part of the name."""
    text = RECITAL + LETTERHEAD_LINES + "Sincerely,\nJUNE E. O\u2019NEILL, Director.\n"
    (letter,) = read_cbo_estimate(text).letters
    assert letter.signatory == "JUNE E. O\u2019NEILL"


def test_a_name_only_close_needs_the_cbo_letterhead() -> None:
    """CRPT-112hrpt80 closes ``DOUGLAS W. ELMENDORF.``; CRPT-106hrpt238's IRS letter closes the same way."""
    close = "Sincerely,\nDOUGLAS W. ELMENDORF.\n"
    (letter,) = read_cbo_estimate(RECITAL + LETTERHEAD_LINES + close).letters
    assert (letter.end_rule, letter.signatory) == ("named_signature", "DOUGLAS W. ELMENDORF")
    irs = "Washington, DC, June 1, 1999.\nHon. A. CHAIR,\nSincerely,\nCHARLES O. ROSSOTTI.\n"
    assert read_cbo_estimate(RECITAL + irs).letters == ()


def test_a_close_with_neither_heading_nor_letterhead_emits_no_letter() -> None:
    """A delegated close with nothing above it to start from is left unlocated, never given an invented start."""
    assert (
        read_cbo_estimate(RECITAL + "Sincerely,\nPAUL VAN DE WATER\n(For June E. O'Neill, Director).\n").letters == ()
    )


def test_no_recital_means_no_letters_whatever_the_closes() -> None:
    """The recital stays the only gate: a letterhead and a close without it are not a letter."""
    assert read_cbo_estimate(LETTERHEAD_LINES + "Sincerely,\nJUNE E. O'NEILL, Director.\n").letters == ()


def test_a_located_close_outranks_the_numbered_series_fallback() -> None:
    """With a close present, the letter ends at it, never at the next heading of a numbered series.

    The series fallback exists only for bodies that print no close at all
    (CRPT-118srpt298, 109hrpt151, 109hrpt545-pt1); removing the close from the
    same body must switch to it, so the precedence is pinned both ways.
    """
    close = "Sincerely,\nJUNE E. O'NEILL, Director.\n"
    opening = RECITAL + "    VII. STATEMENT OF CBO COST ESTIMATE\n\n" + LETTERHEAD_LINES
    trailer = "Letter body continues.\n\n    VIII. OVERSIGHT FINDINGS\n\nText.\n"
    (anchored,) = read_cbo_estimate(opening + close + trailer).letters
    assert (anchored.heading_rule, anchored.end_rule) == ("statement_of_cbo_cost_estimate", "named_director")
    text = opening + trailer
    (fallback,) = read_cbo_estimate(text).letters
    assert fallback.end_rule == "next_heading_in_series"
    assert text[fallback.span[1] :].lstrip().startswith("VIII. OVERSIGHT FINDINGS")


def test_an_enclosure_with_no_approval_line_runs_to_the_next_heading_in_series() -> None:
    """CRPT-106hrpt262: ``(For Dan L. Crippen, Director).`` then ``Enclosure.``, an estimate with no approval line.

    Ending at the transmittal would drop the enclosed estimate the series
    fallback used to capture; the bridge falls back to that series instead.
    An unnumbered heading has no series, so the letter stays at its close.
    """
    close = "Sincerely,\nBARRY B. ANDERSON\n(For Dan L. Crippen, Director).\nEnclosure.\n"
    estimate = "H.J. Res. 57: Disapproving.\nEstimate prepared by: Hester Grippando.\n"
    trailer = "\n    D. COMMITTEE OVERSIGHT FINDINGS\n\nText.\n"
    text = RECITAL + "    C. COST ESTIMATE PREPARED BY THE CONGRESSIONAL BUDGET OFFICE\n\n" + LETTERHEAD_LINES
    (letter,) = read_cbo_estimate(text + close + estimate + trailer).letters
    assert letter.end_rule == "for_director+next_heading_in_series"
    assert (text + close + estimate + trailer)[letter.span[1] :].lstrip().startswith("D. COMMITTEE OVERSIGHT")
    unnumbered = RECITAL + "    COST ESTIMATE PREPARED BY THE CONGRESSIONAL BUDGET OFFICE\n\n" + LETTERHEAD_LINES
    (bare,) = read_cbo_estimate(unnumbered + close + estimate + trailer).letters
    assert bare.end_rule == "for_director"
    assert (unnumbered + close + estimate + trailer)[bare.span[1] :].startswith("\nEnclosure.")


def test_a_dateline_bounds_the_bridge_to_the_approval_lines() -> None:
    """A next letter whose letterhead and close go unrecognized still prints a dateline; the bridge stops there.

    Without the bound the first letter would absorb the second's approval
    line; with it the first ends at its own.
    """
    close = "Sincerely,\nJAMES L. BLUM\n(For June E. O'Neill, Director).\nEnclosure.\n"
    first = "Estimate approved by: Paul N. Van de Water, Assistant Director for Budget Analysis.\n"
    second = (
        "\nCONGRESSIONAL BUDGET 0FFICE\nWashington, DC, June 20, 1997.\nHon. B. CHAIR,\nUnread close.\n"
        "Estimate approved by: Robert A. Sunshine, Deputy Assistant Director for Budget Analysis.\n"
    )
    text = RECITAL + LETTERHEAD_LINES + close + first + second
    (letter,) = read_cbo_estimate(text).letters
    assert letter.end_rule == "for_director+estimate_approval"
    assert text[: letter.span[1]].endswith("for Budget Analysis.") and "June 20" not in text[slice(*letter.span)]


# --- compound headings, cover typo, multi-letter HTML & negative controls (ss-uep5) ---


_CRPT_119HRPT830_EXCERPT = (
    "\n                        [To accompany H.R. 5517]\n\n"
    "      [Including cost estimate of the Congressional Budget Office]\n\n"
    "    The Committee on Homeland Security reports favorably.\n\n"
    "  CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY,\n"
    "          ENTITLEMENT AUTHORITY, AND TAX EXPENDITURES\n\n"
    "    With respect to the requirements of clause 3(c)(2) of rule\n"
    "XIII and section 308(a) of the Congressional Budget Act of\n"
    "1974, the Committee adopts as its own the cost estimate.\n\n"
    "    On the basis of costs of similar activities, CBO expects\n"
    "that implementing the bill would cost less than $500,000.\n"
    "    The CBO staff contact for this estimate is David Rafferty.\n"
    "The estimate was reviewed by Christina Hawley Anthony, Deputy\n"
    "Director of Budget Analysis.\n"
    "                                         Phillip L. Swagel,\n"
    "                             Director, Congressional Budget Office.\n\n"
    "                       FEDERAL MANDATES STATEMENT\n"
)


def test_crpt_119hrpt830_compound_heading_extracts_bounded_letter() -> None:
    """CRPT-119hrpt830 prints a 2-space-indented two-line compound statutory heading over a director close."""
    finding = read_cbo_estimate(_CRPT_119HRPT830_EXCERPT)
    assert finding.report_states_estimate is True
    assert finding.accompanies == "H.R. 5517"
    assert (finding.heading, finding.heading_rule) == (None, None)
    (letter,) = finding.letters
    assert letter.heading == (
        "CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY, ENTITLEMENT AUTHORITY, AND TAX EXPENDITURES"
    )
    assert letter.heading_rule == "cbo_estimate_compound"
    assert letter.end_rule == "director_attribution"
    assert letter.signatory == "Phillip L. Swagel"
    span_text = _CRPT_119HRPT830_EXCERPT[slice(*letter.span)]
    assert span_text.startswith("  CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY,")
    assert span_text.endswith("Director, Congressional Budget Office.")
    assert letter.sha256 == digest(span_text)


@pytest.mark.parametrize(
    ("heading_lines", "expected"),
    [
        # CRPT-119hrpt827: flush-0-indent line 1 followed by 20-space line 2.
        (
            (
                "CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY, ENTITLEMENT\n"
                "                    AUTHORITY, AND TAX EXPENDITURES"
            ),
            "CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY, ENTITLEMENT AUTHORITY, AND TAX EXPENDITURES",
        ),
        # Colon and semicolon compound statutory variants.
        (
            "    CONGRESSIONAL BUDGET OFFICE COST ESTIMATE: NEW BUDGET AUTHORITY AND TAX EXPENDITURES",
            "CONGRESSIONAL BUDGET OFFICE COST ESTIMATE: NEW BUDGET AUTHORITY AND TAX EXPENDITURES",
        ),
        (
            "    Congressional Budget Office Estimate; New Budget Authority, Spending Authority, and Federal Mandates",
            "Congressional Budget Office Estimate; New Budget Authority, Spending Authority, and Federal Mandates",
        ),
    ],
)
def test_compound_heading_variants_extract_with_director_close(heading_lines: str, expected: str) -> None:
    """Bounded compound headings with comma/colon/semicolon statutory clauses locate letters under a close."""
    text = (
        RECITAL
        + heading_lines
        + "\n\n    CBO estimates no significant cost.\n"
        + "                                         Phillip L. Swagel,\n"
        + "                             Director, Congressional Budget Office.\n"
    )
    (letter,) = read_cbo_estimate(text).letters
    assert letter.heading == expected
    assert letter.heading_rule == "cbo_estimate_compound"
    assert letter.end_rule == "director_attribution"
    assert letter.signatory == "Phillip L. Swagel"


def test_compound_heading_requires_director_close_and_rejects_prose_or_oversized() -> None:
    """A compound heading never triggers the close-less series fallback and rejects non-statutory lookalikes."""
    no_close = (
        RECITAL
        + "    VI. CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY, AND TAX EXPENDITURES\n\n"
        + "    Summary table without any director attribution.\n\n"
        + "    VII. CHANGES IN EXISTING LAW\n"
    )
    finding = read_cbo_estimate(no_close)
    assert finding.report_states_estimate is True
    assert finding.letters == ()
    assert finding.heading_rule == "cbo_estimate_compound"

    for bad_heading in (
        "    Congressional Budget Office Cost Estimate, H.R. 2260, at 2",
        "    Congressional Budget Office Estimate, which the Committee requested",
        (
            "    CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY, ENTITLEMENT AUTHORITY, "
            "SPENDING AUTHORITY, CREDIT AUTHORITY, AND TAX EXPENDITURES"
        ),
    ):
        text = (
            RECITAL
            + bad_heading
            + "\n\n    Body.\n"
            + "                                         Phillip L. Swagel,\n"
            + "                             Director, Congressional Budget Office.\n"
        )
        assert read_cbo_estimate(text).letters == ()


_CRPT_119SRPT139_EXCERPT = (
    "\n                         [To accompany S. 3257]\n\n"
    "      [Including cost estimate of the Congressiona Budget Office]\n\n"
    "    The Committee on Commerce, Science, and Transportation reports favorably.\n\n"
    "                            Estimated Costs\n\n"
    "    In accordance with paragraph 11(a) of rule XXVI of the\n"
    "Standing Rules of the Senate and section 403 of the\n"
    "Congressional Budget Act of 1974, the Committee provides the\n"
    "following cost estimate, prepared by the Congressional Budget\n"
    "Office:\n\n"
    "    S. 3257 would require the FAA to review mental health policies.\n"
    "    The estimate was reviewed by H. Samuel Papenfuss, Deputy Director of Budget\n"
    "Analysis.\n"
    "                                         Phillip L. Swagel,\n"
    "                             Director, Congressional Budget Office.\n\n"
    "                      Regulatory Impact Statement\n"
)


def test_crpt_119srpt139_cover_recital_typo_extracts_letter_under_close() -> None:
    """CRPT-119srpt139's reviewed cover typo 'Congressiona Budget Office' locates its corroborated CBO letter."""
    finding = read_cbo_estimate(_CRPT_119SRPT139_EXCERPT)
    assert finding.report_states_estimate is True
    assert finding.accompanies == "S. 3257"
    assert finding.recital_span is not None
    assert _CRPT_119SRPT139_EXCERPT[slice(*finding.recital_span)].strip() == (
        "[Including cost estimate of the Congressiona Budget Office]"
    )
    assert (finding.heading, finding.heading_rule) == (None, None)
    (letter,) = finding.letters
    assert letter.heading == "Estimated Costs"
    assert letter.heading_rule == "estimated_costs"
    assert letter.end_rule == "director_attribution"
    assert letter.signatory == "Phillip L. Swagel"
    span_text = _CRPT_119SRPT139_EXCERPT[slice(*letter.span)]
    assert span_text.startswith("                            Estimated Costs")
    assert span_text.endswith("Director, Congressional Budget Office.")


def test_cover_recital_typo_requires_director_close_and_refuses_other_typos() -> None:
    """A cover-recital typo never falls back to next_heading_in_series without a close, and other typos fail."""
    typo_no_close = (
        "\n      [Including cost estimate of the Congressiona Budget Office]\n\n"
        "    VI. Estimated Costs\n\n"
        "    A table with no director close.\n\n"
        "    VII. Regulatory Impact Statement\n"
    )
    finding = read_cbo_estimate(typo_no_close)
    assert finding.report_states_estimate is True
    assert finding.letters == ()

    for wrong_cover in (
        "\n      [Including cost estimate of the Congression Budget Office]\n\n",
        "\n      [Including cost estimate of the Congress Budget Office]\n\n",
        "The report says [Including cost estimate of the Congressiona Budget Office] inline.\n",
    ):
        text = (
            wrong_cover
            + "                            Estimated Costs\n\n"
            + "    Body.\n"
            + "                                         Phillip L. Swagel,\n"
            + "                             Director, Congressional Budget Office.\n"
        )
        bad = read_cbo_estimate(text)
        assert bad.report_states_estimate is False
        assert bad.letters == ()


_CRPT_106HRPT703_HTML_EXCERPT = (
    "\n                        [To accompany H.R. 4680]\n\n"
    "      [Including cost estimate of the Congressional Budget Office]\n\n"
    "      C. Cost Estimate Prepared by the Congressional Budget Office\n\n"
    "    In compliance with clause 3(c)(3) of rule XIII, the following report is provided.\n\n"
    "                                     U.S. Congress,\n"
    "                               Congressional Budget Office,\n"
    "                                     Washington, DC, June 27, 2000.\n"
    "Hon. Bill Archer,\nChairman, Committee on Ways and Means,\n"
    "    Dear Mr. Chairman: CBO estimates H.R. 4680 as ordered reported.\n"
    "            Sincerely,\n"
    "                                         Barry B. Anderson,\n"
    "                                    (For Dan L. Crippen, Director).\n"
    "    Attachments.\n\n"
    "          ESTIMATED BUDGETARY EFFECT OF THE MEDICARE Rx 2000 ACT\n"
    "Source: Congressional Budget office.\n\n\n"
    "                                     U.S. Congress,\n"
    "                               Congressional Budget Office,\n"
    "                                     Washington, DC, June 27, 2000.\n"
    "Hon. Bill Archer,\nChairman, Committee on Ways and Means,\n"
    "    Dear Mr. Chairman: CBO has prepared the attached table as modified by a Manager's Amendment.\n"
    "            Sincerely,\n"
    "                                          Barry B. Anderson\n"
    "                                    (For Dan L. Crippen, Director).\n"
)


def test_multi_letter_html_report_extracts_distinct_letters_in_order() -> None:
    """CRPT-106hrpt703-pt1 HTML reprints two distinct CBO letters without swallowing the second into the first."""
    finding = read_cbo_estimate(_CRPT_106HRPT703_HTML_EXCERPT)
    assert finding.report_states_estimate is True
    assert finding.accompanies == "H.R. 4680"
    assert len(finding.letters) == 2
    first, second = finding.letters
    assert first.span[1] < second.span[0]
    assert first.heading == "Cost Estimate Prepared by the Congressional Budget Office"
    assert first.heading_rule == "cost_estimate_prepared_by_cbo"
    assert second.heading is None
    assert second.heading_rule == "letterhead"
    assert (first.signatory, second.signatory) == ("Dan L. Crippen", "Dan L. Crippen")
    assert (first.letter_date, second.letter_date) == ("2000-06-27", "2000-06-27")
    assert "Manager's Amendment" not in _CRPT_106HRPT703_HTML_EXCERPT[slice(*first.span)]
    assert "Manager's Amendment" in _CRPT_106HRPT703_HTML_EXCERPT[slice(*second.span)]
    rows = letter_rows(_CRPT_106HRPT703_HTML_EXCERPT, package="CRPT-106hrpt703-pt1")
    assert [row["letter_seq"] for row in rows] == ["0", "1"]


def test_multi_letter_modern_html_separates_spans_and_reads_close_signatory() -> None:
    """Two modern director-attributed letters keep disjoint spans and read the closing Director, not prose mentions."""
    text = (
        RECITAL
        + "               Congressional Budget Office Cost Estimate\n\n"
        + "    Prior work by Keith Hall, Director, Congressional Budget Office, informed this baseline.\n"
        + "                                         Phillip L. Swagel,\n"
        + "                             Director, Congressional Budget Office.\n\n"
        + "  CONGRESSIONAL BUDGET OFFICE ESTIMATE, NEW BUDGET AUTHORITY,\n"
        + "          ENTITLEMENT AUTHORITY, AND TAX EXPENDITURES\n\n"
        + "    Second title estimate body.\n"
        + "                                         Keith Hall,\n"
        + "                             Director, Congressional Budget Office.\n"
    )
    finding = read_cbo_estimate(text)
    assert len(finding.letters) == 2
    first, second = finding.letters
    assert first.span[1] < second.span[0]
    assert (first.heading_rule, second.heading_rule) == ("cbo_cost_estimate", "cbo_estimate_compound")
    assert (first.signatory, second.signatory) == ("Phillip L. Swagel", "Keith Hall")
    assert "Second title" not in text[slice(*first.span)]
    assert "Prior work" not in text[slice(*second.span)]
    assert [row["letter_seq"] for row in letter_rows(text, package="CRPT-119hrpt999")] == ["0", "1"]


def test_heading_before_omb_letter_never_emits_omb_or_swallows_it_into_next_cbo_letter() -> None:
    """An OMB letter under a vocabulary heading emits no CBO letter and is never absorbed by a following CBO letter."""
    omb = (
        "                        Committee Cost Estimate\n\n"
        "                 Executive Office of the President,\n"
        "                           Office of Management and Budget,\n"
        "                                     Washington, DC, June 10, 1997.\n"
        "Hon. William Clay,\n"
        "    Dear Representative Clay: The Administration opposes this provision.\n"
        "            Sincerely,\n"
        "                                      Franklin D. Raines, Director.\n\n"
    )
    # Alone under a vocabulary heading: OMB close must be rejected (kills _NEEDS_LETTERHEAD removal).
    assert read_cbo_estimate(RECITAL + omb).letters == ()
    # Followed by a real CBO letter with no heading of its own: CBO opens on its letterhead, never swallowing OMB.
    cbo = (
        "                                     U.S. Congress,\n"
        "                               Congressional Budget Office,\n"
        "                                     Washington, DC, June 16, 1997.\n"
        "Hon. John R. Kasich,\n"
        "    Dear Mr. Chairman: CBO has prepared the enclosed cost estimate.\n"
        "            Sincerely,\n"
        "                                         June E. O'Neill, Director.\n"
    )
    (letter,) = read_cbo_estimate(RECITAL + omb + cbo).letters
    assert letter.heading_rule == "letterhead"
    assert letter.signatory == "June E. O'Neill"
    assert "Raines" not in (RECITAL + omb + cbo)[slice(*letter.span)]


def test_crpt_119hrpt758_negative_control_preserves_zero_letters_and_bounded_absence_reason() -> None:
    """CRPT-119hrpt758 stays undeclared with zero letters and its exact 422-character absence reason."""
    original = (FIXTURES / "CRPT-119hrpt758.htm").read_bytes()
    assert hashlib.sha256(original).hexdigest() == "bf716d85bc680819ae654c2cd3f0b4e1d2fd309dab1e0bb28f30b63722d052e6"
    text = rendition_text(original, rendition="htm", media_type="text/html").text
    finding = read_cbo_estimate(text)
    assert finding.report_states_estimate is False
    assert finding.letters == ()
    assert finding.absence_rule == "not_received"
    assert finding.absence_reason is not None
    assert len(finding.absence_reason) == 422
    assert finding.absence_reason.startswith("1. Cost of Legislation and the Congressional Budget Act.")
    assert finding.absence_reason.endswith("estimate of this bill.")
