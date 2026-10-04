"""What a GAO major-rule report's letter states in prose: the agency, the RINs and the Federal Register citation.

GAO's listing (``major_rule_reports``) states none of the three; each report's letter does, in its opening paragraph
(owner ruling 2026-10-04, measurement in ``corpora/fork-execution-2026-09-21/gao-cra-major-rules/letters-2026-10-04/``)::

    Pursuant to section 801(a)(2)(A) of title 5, United States Code, this is our report on a major rule promulgated
    by the Environmental Protection Agency (EPA), entitled "..." (RIN: 2040-AB75). We received the rule on January
    17, 2001. It was published in the Federal Register as a final rule on January 22, 2001. 66 Fed. Reg. 6976.

The letter comes from the report's product page, which prints it under "View Decision" (the block
``decision_pages.decision_paragraphs`` reads, a lone ``<br>`` continuing a paragraph), or, where the page prints none,
from the report's PDF through the shared PDF text derivation (``extraction.body_text.rendition_text``), one paragraph
per blank-line block. Format characters GAO's markup leaves in the prose (a zero-width joiner inside ``91 Fed. Reg.
1043``, b-338079) are removed first. Only the opening is read: from "Pursuant to section 801(a)(2)(A)", which the
letter states once, to the end of its paragraph, and the paragraph after it for the publication sentence alone
(OGC-99-12, 1998, states it there):

- **agency**: the words between "promulgated by" and "entitled" (or "titled"), as printed, whitespace collapsed and
  a leading "the" dropped, abbreviations kept (``Department of Transportation (DOT), Federal Aviation
  Administration``); words holding a colon (``the following agencies: ...``) are ``unreadable``;
- **RINs**: every RIN the shared ``rin`` citation rule reads inside the parenthesis that holds the opening's first
  ``RIN`` or ``RINs`` label (``(RIN: 2040-AB75)``, ``(Docket No. R-1316 and RIN: 3804-AA94)``), folded as that rule
  folds it (``1545–BP21`` is ``1545-BP21``); a ``ZRIN`` is no RIN;
- **Federal Register citation**: the first citation the shared ``federal_register_cite`` rule reads after "published
  in the Federal Register", in that paragraph, or alone in the paragraph after it (gao-09-211r); keyed
  ``{volume}-{page}``.

Each value keeps where it was read: the letter text, its digest, and the value's character span (and PDF page). A
field the letter does not state in that form is empty with a status saying why, never a guess: a docket where the
RIN would be (``FCC 07-109``) is ``not-stated``; a ``RIN`` label with nothing the shared rule reads (GAO's typo
``7100-AF 45``) is ``unreadable``; "will not be published in the Federal Register" is ``not-published``. A page that
is not the product's refuses, and so does a letter whose heading states another report's number (b-330560's page
printed B-330546's letter on 2026-10-04) or a PDF that does not state the listed number.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from spicy_docs.interpretation.citations import CitationFinding, find_citations, page_starts
from spicy_docs.schemas.tables import digest
from spicy_docs.sources.gao.decision_pages import GaoDecisionPageError, decision_paragraphs
from spicy_docs.sources.gao.native import gao_product_id

#: The rule a host records beside the values it keeps from this reader.
LETTER_RULE: Final = "gao-major-rule-letter/1"
#: Where a letter's text came from: the product page's View Decision block, or the report's PDF.
PAGE_LETTER: Final = "product-page"
PDF_LETTER: Final = "report-pdf"
#: A field's status: ``stated``, or why it holds no value. ``no-opening`` (no paragraph begins "Pursuant to section
#: 801(a)(2)(A)") and ``two-openings`` apply to every field.
STATED: Final = "stated"
STATUSES: Final = (
    STATED,
    "no-opening",
    "two-openings",
    "no-agency-clause",
    "not-stated",
    "unreadable",
    "no-publication-statement",
    "not-published",
    "no-citation",
)

_OPENING: Final = re.compile(r"Pursuant\s+to\s+section\s+801\s*\(a\)\s*\(2\)\s*\(A\)")
#: The opening's own words, as GAO varies them: a footnote mark (``report[1]``, ``rule[1]``), ``major final rules``,
#: an aside (``a major rule (hereinafter "announcement")``) and ``promulgated jointly by``.
_AGENCY: Final = re.compile(
    r"report(?:\s*\[\d+\])?\s+on\s+(?:a\s+|two\s+|three\s+)?major\s+(?:final\s+)?rules?(?:\s*\[\d+\])?"
    r"(?:\s*\([^()]*\))?\s+promulgated\s+(?:jointly\s+)?by\s+(?:the\s+)?(?P<agency>.+?)[\s,;]+(?:en)?titled\b",
    re.DOTALL,
)
_RIN_LABEL: Final = re.compile(r"(?<![A-Za-z])(?<![Zz][-–‑])RIN[Ss]?\b")
_PUBLISHED: Final = re.compile(r"published\s+in\s+the\s+Federal\s*Register")
#: Numbers a letter's heading states (its B-file number, a GAO- or OGC- report number).
_NUMBERS: Final = re.compile(r"\b(?:B-\d{6}(?:\.\d+)?|(?:GAO|OGC)-\d{2}-\d+R?)\b")
#: Zero-width and soft-hyphen characters: format, not prose.
_FORMAT: Final = re.compile("[\u00ad\u200b-\u200d\u2060\ufeff]")
_NEGATION: Final = re.compile(r"\b(?:not|never)\b")
#: A PDF paragraph ends at a blank line.
_PDF_BREAK: Final = re.compile(r"\n[ \t]*\n\s*")
_LABEL: Final = "GAO major-rule letter"


class GaoMajorRuleLetterError(ValueError):
    """A page or PDF that cannot be this report's letter; ``reason`` names which check failed."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(f"{_LABEL}: {message}")
        self.reason = reason


@dataclass(frozen=True, slots=True)
class LetterValue:
    """One value and where the letter states it: ``text[start:end]`` of the letter is ``printed``."""

    value: str
    printed: str
    start: int
    end: int
    #: The one-based PDF page the value starts on; None for the product page's letter, which states no pages.
    page: int | None


@dataclass(frozen=True, slots=True)
class LetterField:
    """A field's values, empty unless ``status`` is ``stated``."""

    status: str
    values: tuple[LetterValue, ...] = ()

    @property
    def value(self) -> str | None:
        """The first value, for the single-valued fields (agency, citation); None when the letter states none."""
        return self.values[0].value if self.values else None


@dataclass(frozen=True, slots=True)
class GaoMajorRuleLetter:
    """What one letter states, with the text the spans index and that text's digest."""

    product_id: str
    source: str
    text: str
    text_sha256: str
    agency: LetterField
    rins: LetterField
    federal_register: LetterField
    rule: str = LETTER_RULE


def _paragraphs(text: str, source: str) -> list[tuple[int, int]]:
    """Each paragraph's span: a line of the page's letter, or a blank-line block of the PDF's text."""
    breaks = re.finditer(r"\n", text) if source == PAGE_LETTER else _PDF_BREAK.finditer(text)
    spans, start = [], 0
    for found in breaks:
        spans.append((start, found.start()))
        start = found.end()
    spans.append((start, len(text)))
    return [(begin, end) for begin, end in spans if text[begin:end].strip()]


def _value(value: str, start: int, end: int, text: str, starts: Sequence[int] | None) -> LetterValue:
    page = None if starts is None else bisect.bisect_right(starts, start)
    return LetterValue(value, text[start:end], start, end, page)


def _agency(text: str, opening: tuple[int, int], starts: Sequence[int] | None) -> LetterField:
    found = _AGENCY.search(text, *opening)
    if found is None:
        return LetterField("no-agency-clause")
    if ":" in found["agency"]:
        return LetterField("unreadable")
    start, end = found.span("agency")
    return LetterField(STATED, (_value(" ".join(found["agency"].split()), start, end, text, starts),))


def _enclosing(text: str, at: int, begin: int, end: int) -> tuple[int, int] | None:
    """The span of the parenthesis around offset ``at``, within ``begin``..``end``; None if ``at`` is outside one."""
    depth = 0
    for index in range(at - 1, begin - 1, -1):
        if text[index] == ")":
            depth += 1
        elif text[index] == "(":
            if depth == 0:
                break
            depth -= 1
    else:
        return None
    opened, depth = index, 0
    for index in range(at, end):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            if depth == 0:
                return opened, index + 1
            depth -= 1
    return None


def _rins(
    text: str, opening: tuple[int, int], findings: Sequence[CitationFinding], starts: Sequence[int] | None
) -> LetterField:
    label = _RIN_LABEL.search(text, *opening)
    if label is None:
        return LetterField("not-stated")
    around = _enclosing(text, label.start(), *opening)
    if around is None:
        return LetterField("unreadable")
    values = tuple(
        _value(finding.target_key, finding.span_start, finding.span_end, text, starts)
        for finding in findings
        if finding.kind == "rin" and label.start() < finding.span_start and finding.span_end <= around[1]
    )
    return LetterField(STATED, values) if values else LetterField("unreadable")


def _federal_register(
    text: str, windows: Sequence[tuple[int, int]], findings: Sequence[CitationFinding], starts: Sequence[int] | None
) -> LetterField:
    """The first citation after "published in the Federal Register" in the opening, else in the paragraph after it.

    ``windows`` are the opening and the paragraphs after it; the phrase is looked for in the first two, and a
    citation the phrase's paragraph lacks may stand alone in the next.
    """
    cites = [finding for finding in findings if finding.kind == "federal_register_cite"]
    for at, (begin, end) in enumerate(windows[:2]):
        phrase = _PUBLISHED.search(text, begin, end)
        if phrase is None:
            continue
        stop = text.rfind(". ", begin, phrase.start())
        if _NEGATION.search(text, begin if stop < 0 else stop + 2, phrase.start()):
            return LetterField("not-published")
        cite = next((c for c in cites if phrase.end() <= c.span_start and c.span_end <= end), None)
        if cite is None and at + 1 < len(windows):
            after = windows[at + 1]
            alone = [c for c in cites if after[0] <= c.span_start and c.span_end <= after[1]]
            if len(alone) == 1 and not text[after[0] : after[1]].replace(alone[0].matched_text, "").strip(" .\t"):
                cite = alone[0]
        if cite is None:
            return LetterField("no-citation")
        return LetterField(STATED, (_value(cite.target_key, cite.span_start, cite.span_end, text, starts),))
    return LetterField("no-publication-statement")


def read_letter_text(
    text: str, *, product_id: str, product_number: str, source: str, pages: Sequence[str] | None = None
) -> GaoMajorRuleLetter:
    """The three fields one letter's text states; ``pages`` is a PDF's per-page split of ``text``, proved, not trusted.

    ``product_number`` is the number GAO's listing states. Where the heading before the opening states numbers of
    its kind (a B-number for a B-numbered report, a GAO- or OGC- number otherwise) and not it, the letter is another
    report's and refuses (``not-this-letter``); a GAO-numbered letter's B-file number is not its product number and
    is not compared. O(T) in the letter's length: one pass of the shared citation rules, then the opening's spans.
    """
    product_id = gao_product_id(product_id)
    if source not in (PAGE_LETTER, PDF_LETTER):
        raise ValueError(f"source must be {PAGE_LETTER!r} or {PDF_LETTER!r}")
    text = _FORMAT.sub("", text)
    pages = None if pages is None else [_FORMAT.sub("", page) for page in pages]
    findings = find_citations(text, pages=pages, kinds=("federal_register_cite", "rin"))
    starts = None if pages is None else page_starts(pages)
    openings = list(_OPENING.finditer(text))
    if len(openings) != 1:
        none = LetterField("no-opening" if not openings else "two-openings")
        return GaoMajorRuleLetter(product_id, source, text, digest(text), none, none, none)
    kind = product_number.startswith("B-")
    stated = {number for number in _NUMBERS.findall(text, 0, openings[0].start()) if number.startswith("B-") == kind}
    if stated and product_number not in stated:
        raise GaoMajorRuleLetterError(
            "not-this-letter", f"the letter's heading states {sorted(stated)}, not {product_number}"
        )
    paragraphs = _paragraphs(text, source)
    index = next(at for at, (_, end) in enumerate(paragraphs) if openings[0].start() < end)
    opening = (openings[0].start(), paragraphs[index][1])
    return GaoMajorRuleLetter(
        product_id,
        source,
        text,
        digest(text),
        _agency(text, opening, starts),
        _rins(text, opening, findings, starts),
        _federal_register(text, [opening, *paragraphs[index + 1 : index + 3]], findings, starts),
    )


def read_page_letter(body: bytes, *, product_id: str, product_number: str) -> GaoMajorRuleLetter | None:
    """The letter a product page prints under View Decision; None where the page prints no such block.

    Refuses (``reason``) a page that is not the product's (``not-this-page``), prints two blocks
    (``two-decision-blocks``) or prints another report's letter (``not-this-letter``). A page without the block
    states its letter only in its Full Report PDF (``product_metadata.full_report_path``).
    """
    try:
        paragraphs = decision_paragraphs(body, product_id=product_id)
    except GaoDecisionPageError as error:
        raise GaoMajorRuleLetterError(error.reason, str(error)) from error
    if not paragraphs:
        return None
    return read_letter_text(
        "\n".join(paragraphs), product_id=product_id, product_number=product_number, source=PAGE_LETTER
    )


def read_pdf_letter(body: bytes, *, product_id: str, product_number: str, extractor=None) -> GaoMajorRuleLetter:
    """The letter in a report's PDF, its text derived by the shared PDF branch (``rendition_text``).

    ``product_number`` is the number GAO's listing states (``B-336972``); a PDF whose text does not state it is
    another report's and refuses (``not-this-letter``). ``extractor`` replaces the default native-text extraction.
    """
    from spicy_docs.extraction.body_text import rendition_text

    derived = rendition_text(body, rendition="pdf", extractor=extractor)
    if not product_number or product_number not in derived.text:
        raise GaoMajorRuleLetterError("not-this-letter", f"the PDF's text does not state {product_number!r}")
    return read_letter_text(
        derived.text, product_id=product_id, product_number=product_number, source=PDF_LETTER, pages=derived.pages
    )


__all__ = [
    "LETTER_RULE",
    "PAGE_LETTER",
    "PDF_LETTER",
    "STATED",
    "STATUSES",
    "GaoMajorRuleLetter",
    "GaoMajorRuleLetterError",
    "LetterField",
    "LetterValue",
    "read_letter_text",
    "read_page_letter",
    "read_pdf_letter",
]
