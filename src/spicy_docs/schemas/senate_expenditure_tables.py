"""``senate_expenditures``: one row per ruled row of one of the print's three ruled grids (``appropriation_summary``,
``organization_detail``, ``payee_detail``) on one page of a Report of the Secretary of the Senate, with the cells
exactly as the print states them and the roles its own header band names.

The print does not rule the payee lines (every one of the 171 ``organization_detail``/``payee_detail`` entry rows has
exactly one cell), so no ``payee_name``, ``document_number``, ``date_posted`` or singular amount is published: the blob
lands whole in ``cells_json``, and ``WHERE cells_ruled`` selects exactly the rows whose cells are separate facts.  Every
count is a floor bounded by ``pages_read``, and amounts are decimal strings rather than join keys because the
``dollar_amount`` canonical was measured colliding.  Acquisition is not wired here -- the package-id grammar reaches
neither ``BUDGET-*`` nor ``GPO-CDOC-*`` -- so the shapers are pure over one ``extraction.model.TableObservation`` and
the page text beside it, and any caller that reaches the bytes can fill the table.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from spicy_docs.schemas.tables import (
    Row,
    TableContractError,
    digest,
    flag,
    json_column,
    table_contract,
    text,
)

#: This module's own rule version, the column a merge prefers the larger value
#: of.  Zero-padded decimal because the column is compared as a string, the
#: same spelling ``document_citations.rule_version`` uses.
SENATE_EXPENDITURE_RULE_VERSION = "004"

#: Every header label the print states, whitespace collapsed, exactly as
#: measured.  A cell is a header label when it equals one of these or ends one
#: of :data:`_DATED_HEADERS` -- nothing is inferred from a column's position.
HEADER_LABELS: frozenset[str] = frozenset(
    {
        "APPROPRIATION TITLE",
        "NO.",
        "FUNDING ADJUSTMENTS",
        "SUPPLEMENTALS",
        "TRANSFERS",
        "RESCISSIONS/ WITHDRAWALS",
        "NET EXPENDITURES",
        "REVOLVING FUND RECEIPTS",
        "DOCUMENT NO.",
        "DATE POSTED",
        "PAYEE NAME",
        "OBLIGATION/SERVICE DATES",
        "START",
        "END",
        "DESCRIPTION",
        "AMOUNT ($)",
        "TOTAL FUNDING YTD ($)",
    }
)

#: The header labels that carry a date, matched by prefix because the date is
#: the volume's reporting period and changes every printing.
_DATED_HEADERS: tuple[str, ...] = (
    "FUNDS AVAILABLE AS OF",
    "NET FUNDS AVAILABLE AS OF",
    "UNEXPENDED BALANCE AS OF",
    "NET EXPENDITURES FOR THE PERIOD OF",
)

#: The two section headings the print states above a ruled grid.
SECTION_HEADINGS: tuple[str, ...] = (
    "SUMMARY OF TRANSACTIONS BY APPROPRIATIONS",
    "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES",
)

#: Which grid a table is, decided by the label its own first row states.
_GRID_BY_FIRST_LABEL: tuple[tuple[str, str], ...] = (
    ("APPROPRIATION TITLE", "appropriation_summary"),
    ("DOCUMENT NO.", "payee_detail"),
    ("TOTAL FUNDING YTD ($)", "organization_detail"),
)

#: The print's funding-year line, which states either one year or a span.  A
#: two-year appropriation is spelled ``Funding Year 2021-2023`` and the volume's
#: own contents spell the same block ``FY 21/23``; five of the 83 measured
#: office pages are spans (the Chaplain's, printed B-48 to B-55).  A rule that
#: matched only a single year left those five pages with no office at all, and
#: the documented forward-fill then attributed their rows to the *preceding*
#: office -- a wrong answer that looked like a missing one.
#: Historical and current no-year/revolving appropriations print X in this
#: same field. Keep the literal marker; a compact numeric label such as 0509
#: also remains literal rather than acquiring an inferred century or range.
_FUNDING_YEAR = re.compile(
    r"Funding Year\s+(?:(?P<year>[0-9]{4})(?:\s*-\s*(?P<end>[0-9]{4}))?"
    r"|(?P<no_year>X)(?:\s+\((?:NO-YEAR|REVOLVING)\))?)\Z",
    re.IGNORECASE,
)
_SLASHED = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
_LONG_DATE = re.compile(r"\b([A-Z][a-z]+) (\d{1,2}), (\d{4})\b")
_PERIOD = re.compile(r"PERIOD OF\s+(\d{2}/\d{2}/\d{4})\s+THRU\s+(\d{2}/\d{2}/\d{4})")
#: The print's own page label.  Two forms, both measured: the ledger label
#: ``A-7``, ``B-1243``, ``B-2-146``, which is the only form any of the 139
#: measured *table* pages used, and the front matter's roman numeral ``x`` or
#: ``(iii)``.  Deliberately narrow on both: a bare-integer branch would have
#: accepted any trailing number as a page label, and a loose ``[ivxlc]+``
#: accepts ordinary words (``civil``, ``mix``).  Nothing measured needs either,
#: and an unrecognised last line must land as NULL rather than as a label.
_PRINTED_PAGE = re.compile(r"[A-Z]-\d+(?:-\d+)*|\(?(?=[ivx])x{0,3}(?:ix|iv|v?i{0,3})\)?")
#: The print's own total labels.  ``Totals`` is the appropriation-summary grid's
#: last row; ``ORGANIZATION TOTALS`` is inside the organization block's one cell.
_TOTALS_CELL = "Totals"
_ORGANIZATION_TOTALS = "ORGANIZATION TOTALS"

_MONTHS = {
    "January": "01",
    "February": "02",
    "March": "03",
    "April": "04",
    "May": "05",
    "June": "06",
    "July": "07",
    "August": "08",
    "September": "09",
    "October": "10",
    "November": "11",
    "December": "12",
}

SENATE_EXPENDITURES = table_contract(
    "senate_expenditures",
    grain=(
        "One row per ruled row of one ruled table on one page of a Report of the Secretary of the Senate, with "
        "the cells exactly as the print states them and the roles its own header band names."
    ),
    identity=("package_id", "file_name", "page", "table_ordinal", "row_ordinal", "text_sha256"),
    version_column="extraction_rule_version",
    columns={
        "package_id": (
            "The GovInfo package id the page belongs to, `GPO-CDOC-119sdoc3`.  Not unique on its own: one "
            "package publishes the whole report and each of its parts as separate PDFs, so `file_name` is in "
            "the identity beside it."
        ),
        "file_name": (
            "Which PDF of that package this page is in, `GPO-CDOC-119sdoc3-1.pdf`.  Part of the identity "
            "because the package's two files, `Part I` (-1.pdf) and `Part II` (-2.pdf) as its MODS titles them, "
            "open with the same printed pages -- measured byte-identical extracted text over the first 60 pages "
            "of GPO-CDOC-119sdoc3 -- before Part II goes on to its own half of the B- statement, and keying on the "
            "package alone would collide them."
        ),
        "page": "The one-based PDF page the table was found on, as the extraction states it.",
        "table_ordinal": (
            "Which table on that page, zero-based, in the order the extraction returned them.  Measured 139 of "
            "139 pages carry exactly one, so this is `0` throughout the sample and exists because nothing in "
            "the print guarantees it."
        ),
        "row_ordinal": "Which ruled row of that table, zero-based, top to bottom.",
        "text_sha256": (
            "Digest of the page text this row's context was read from, and part of the identity.  A page, "
            "table and row ordinal mean nothing without it: a re-extraction that finds one more ruled band "
            "moves every ordinal after it, and keying on the digest is what stops two extractions of one page "
            "from colliding on one identity and silently merging.  It pins the text, not the table finder, so "
            "a change in the table finder alone is not visible here."
        ),
        "printed_page": (
            "The print's own page label, the last non-empty line of the page text: `A-7`, `B-1243`, `x`.  "
            "Present on 139 of 139 measured table pages.  This is the locator the volume's table of contents "
            "indexes by; the PDF page number is not."
        ),
        "section_heading": (
            "The section heading the page states, one of `SUMMARY OF TRANSACTIONS BY APPROPRIATIONS` or "
            "`DETAILED AND SUMMARY STATEMENT OF EXPENDITURES`.  NULL on a continuation page, which repeats "
            "neither."
        ),
        "grid_kind": (
            "Which of the print's three ruled grids this table is, decided by the label its own first row "
            "states: `appropriation_summary`, `organization_detail` or `payee_detail`.  NULL where the first "
            "row states none of the three, so an unrecognised grid is visible rather than mislabelled."
        ),
        "row_kind": (
            "What the print makes this row: `header` where at least two of its cells are header labels, "
            "`total` where it is the grid's own `Totals` row or carries `ORGANIZATION TOTALS`, `entry` "
            "otherwise."
        ),
        "cells_ruled": (
            "Whether the print rules this row into more than one cell.  `true` on every "
            "`appropriation_summary` body row (nine cells of nine) and `false` on every "
            "`organization_detail` and `payee_detail` entry row (one of ten, one of seven), so "
            "`WHERE cells_ruled` selects exactly the rows whose cells are separate facts rather than one "
            "block of text."
        ),
        "office": (
            "The office or account the page names between its section heading and its `Funding Year` line, "
            "`SENATOR TIM KAINE`; a label the print wraps over two lines is joined with one space "
            "(`CHAIRMAN MAJORITY POLICY COMMITTEE (D)`, printed with `(D)` on its own line), so the Majority "
            "and Minority Conference chairs are not both `COMMITTEE (D)`.  NULL on a continuation page, which the "
            "print leaves unlabelled; a consumer forward-fills in `printed_page` order."
        ),
        "funding_year": (
            "The funding year the page's own `Funding Year` line states, and the **first** of them where it "
            "states a span, so a single-year block and a multi-year appropriation are comparable on this "
            "column. The no-year or revolving marker remains `X`, and compact numeric labels remain literal. "
            "NULL where the page states no funding-year line, which is every continuation page."
        ),
        "funding_year_end": (
            "The last year of a multi-year appropriation, which the print spells `Funding Year 2021-2023` and "
            "its own contents spell `FY 21/23`.  NULL where the print states one year, so a span and a single "
            "year are told apart rather than folded together.  Five of the 83 measured office pages are "
            "spans -- the Chaplain's, printed B-48 to B-55."
        ),
        "appropriation_title": (
            "The appropriation the page names under its funding year, joined to one line; the module "
            "docstring quotes one in full.  NULL where the page states none."
        ),
        "period_start": (
            "The first day of the period the table's own column headers state, as ISO `2024-10-01`.  Read "
            "from `FUNDS AVAILABLE AS OF October 1, 2024` or from the first date of a `PERIOD OF` header, the "
            "only two spellings measured; NULL where no header states one, which is every `payee_detail` "
            "table."
        ),
        "period_end": (
            "The last day of that period, as ISO `2025-03-31`, from `UNEXPENDED BALANCE AS OF March 31, 2025` "
            "or from the same header's second date.  NULL on the same terms as `period_start`."
        ),
        "column_headers_json": (
            "One entry per column: the header label governing this row at that index, whitespace collapsed "
            "and exactly as the print spells it, or null where the band names none.  The band is the nearest "
            "run of header rows above this one, which is what makes the role correct in an "
            "`organization_detail` table -- it carries two bands, and column 0 goes from the office block to "
            "`DOCUMENT NO.` partway down."
        ),
        "cells_json": (
            "One entry per column: the cell exactly as the print states it, newlines and all, or null where "
            "the extraction found no cell region there.  This is the row; every other content column is a "
            "promotion out of it and none replaces it."
        ),
        "account_title": (
            "The cell whose governing header is `APPROPRIATION TITLE`, which carries the account name with "
            "its fiscal years stacked under it, or `Totals` on the section's own total row.  Filled only "
            "where `cells_ruled`, so it is never a blob cell read as a title."
        ),
        "account_number": (
            "The cell whose governing header is `NO.`, the Senate's four-digit appropriation account number "
            "(`0100`, `4046`).  Filled on the same terms as `account_title`; the print states it empty on the "
            "`Totals` row."
        ),
        "amounts_json": (
            "One entry per column: null where the cell states no amount, otherwise the parsed amounts of that "
            "cell, in printed order, as objects carrying the exact printed amount text and its decimal.  On "
            "ruled money cells each line stacks one amount per fiscal year; on unruled B-page rows trailing "
            "monetary amounts are extracted from non-subtotal lines while the full text stands unchanged in "
            "`cells_json`."
        ),
        "amount_count": "How many amounts this row states across every column; `0` where it states none.",
        "table_row_count": "How many ruled rows the table this row belongs to has.",
        "table_column_count": (
            "How many ruled columns it has.  Measured 7, 9 and 10 across the sample, one value per grid kind."
        ),
        "bbox_x0": (
            "Left edge of the table's bounding box, in normalized displayed-page coordinates from a top-left origin.  "
            "Null with the other three edges where the extraction states no table geometry, as Docling and OCR "
            "table observations can."
        ),
        "bbox_y0": "Top edge of that box, on the same scale.",
        "bbox_x1": "Right edge of that box, on the same scale.",
        "bbox_y1": "Bottom edge of that box, on the same scale.",
        "page_count": "How many pages the whole PDF has, as the extraction states it: 1,335 and 1,264 on the two measured volumes.",
        "pages_read": "How many pages the extraction actually read, which a bounded read makes smaller than `page_count`.",
        "pages_capped": (
            "Whether the read stopped short of the document, so every count taken over these rows is a floor."
        ),
        "body_rendition": "Which rendition the cells were read from; `pdf` for this family, which offers no other.",
        "body_derivation": (
            "How that rendition became cells and text, as the caller states it: `pdf-extraction-lines` for the "
            "`NativeText` read these rows were measured on."
        ),
        "extraction_rule_version": (
            "This module's rule version, so a re-extraction under a corrected rule is attributable; the merge "
            "prefers the larger value.  Zero-padded decimal, because the column is compared as a string."
        ),
    },
)


#: An amount as this print spells it: an optional sign, an optional ``$``,
#: grouped digits, and a decimal point that is **required**.
#: What is left of an amount once the sign, the ``$`` and the grouping commas
#: are off: digits and a decimal point, the point required.  Unsigned on
#: purpose -- the sign is taken off exactly once above, so a second one left in
#: the body (``--5.00``) is a spelling the print does not use and is refused
#: here rather than read as a negative.
_AMOUNT = re.compile(r"\d*\.\d+")


def parse_amount(value: str | None) -> Decimal | None:
    """The print's own amount spelling as a decimal, or ``None`` where it is not one.

    Measured spellings: ``1,234.56``, ``$19.96``, ``.00``, a negative as either ``-12,161,280.90`` or the accounting
    ``(1,234.56)``.  The decimal point is required by measurement: over 160 pages, 1,316 printed lines are amount-shaped
    and every one carries a ``.dd`` tail, while the 143 that do not are appropriation account numbers or fiscal years a
    bare-integer rule would read as money.
    """
    if value is None:
        return None
    body = value.strip()
    if not body:
        return None
    negative = body.startswith("(") and body.endswith(")")
    if negative:
        body = body[1:-1].strip()
    # The sign is taken off before the dollar sign, and exactly once.  The
    # print writes `-$204,348.74` -- 72 distinct sign-first negatives on the
    # 160 measured pages -- and stripping `$` first left the leading `-`
    # stranded, so the whole amount was refused.  Stripping only one sign is
    # what keeps `--5.00` refused rather than read as a negative.
    if body.startswith("-"):
        negative = True
        body = body[1:].strip()
        body = body.removeprefix("$").strip()
    else:
        body = body.removeprefix("$").strip()
        if body.startswith("-"):
            negative = True
            body = body[1:].strip()
    body = body.replace(",", "")
    if _AMOUNT.fullmatch(body) is None:
        return None
    try:
        parsed = Decimal(body)
    except InvalidOperation:  # pragma: no cover - the pattern above already refuses these
        return None
    return -parsed if negative else parsed


def _collapse(cell: str | None) -> str | None:
    return None if cell is None else " ".join(cell.split())


def _is_header_label(collapsed: str | None) -> bool:
    if not collapsed:
        return False
    return collapsed in HEADER_LABELS or collapsed.startswith(_DATED_HEADERS)


def _iso(value: str) -> str | None:
    """``10/01/2024`` or ``October 1, 2024`` as ISO, or ``None`` for any other spelling."""
    slashed = _SLASHED.search(value)
    if slashed is not None:
        month, day, year = slashed.groups()
        return f"{year}-{month}-{day}"
    long = _LONG_DATE.search(value)
    if long is not None:
        name, day, year = long.groups()
        month = _MONTHS.get(name)
        if month is not None:
            return f"{year}-{month}-{int(day):02d}"
    return None


@dataclass(frozen=True, slots=True)
class PageContext:
    """What every row of one page repeats, read off the page text exactly once.

    Taken per page rather than per row: a page with eleven ruled rows would
    otherwise scan and hash the same text eleven times, which is
    ``O(rows * characters)`` for facts that do not change between rows.
    """

    printed_page: str | None
    section_heading: str | None
    office: str | None
    funding_year: str | None
    funding_year_end: str | None
    appropriation_title: str | None
    text_sha256: str | None


def funding_year_label(text: str) -> tuple[str, str | None] | None:
    """Read the printed funding designation without expanding compact labels."""
    found = _FUNDING_YEAR.fullmatch(text)
    if found is None:
        return None
    return found.group("year") or "X", found.group("end")


def page_context(page_text: str) -> PageContext:
    """One page's printed locator and office block, from the page text alone.

    The print states the office, the funding year and the appropriation title as a block ending just before the page
    label, and states them on the first page of an office block only: find the ``Funding Year`` line, take the lines
    between the section heading and it as the office and the lines below up to the page label as the title.  A span (``Funding Year 2021-2023``)
    keeps both ends, with ``funding_year`` the first year either way and ``funding_year_end`` NULL unless the print
    states a second.
    """
    lines = [line.strip() for line in page_text.split("\n") if line.strip()]
    if not lines:
        return PageContext(None, None, None, None, None, None, digest(page_text))
    last = lines[-1]
    printed_page = last if _PRINTED_PAGE.fullmatch(last) else None
    heading = next((line for line in lines if line in SECTION_HEADINGS), None)
    office = year = year_end = title = None
    for index, line in enumerate(lines):
        found = funding_year_label(line)
        if found is None:
            continue
        year, year_end = found
        # A label too long for its line wraps (``CHAIRMAN MAJORITY POLICY COMMITTEE`` / ``(D)``): the office is every
        # line between the section heading and this one, which is one line on 276 of the 312 office pages the host
        # read from the eight files of the four reports it holds (CDOC-118sdoc13, -119sdoc3, -119sdoc5, -119sdoc6;
        # 2026-10-03) and two on the other 36. With no heading above, the line above stands alone.
        start = next((at + 1 for at in range(index - 1, -1, -1) if lines[at] in SECTION_HEADINGS), index - 1)
        office = (" ".join(lines[start:index]) or None) if index else None
        tail = lines[index + 1 : -1] if printed_page is not None else lines[index + 1 :]
        title = " ".join(tail) or None
        break
    return PageContext(printed_page, heading, office, year, year_end, title, digest(page_text))


def _governing_headers(cells: Sequence[Sequence[str | None]]) -> list[list[str | None]]:
    """The header labels governing each row, for the whole table in one pass: a band is a run of consecutive header rows
    and the band governing a row is the run ending at the last header row above it, while a header row is governed by
    the band above it.

    Reading only that run keeps an ``organization_detail`` table's two bands apart; accumulating the band as the walk
    passes is ``O(R * C)`` rather than the ``O(R^2 * C)`` a per-row redetermination measured at up to 3.0x per doubling.
    """
    width = len(cells[0]) if cells else 0
    empty: list[str | None] = [None] * width
    governing: list[list[str | None]] = []
    # The band ending at the last header row seen, and whether that row was the
    # row immediately above the one being visited.
    band: list[str | None] = empty
    previous_was_header = False
    for row in cells:
        governing.append(band)
        if not _is_header_row(row):
            previous_was_header = False
            continue
        # Nearest band row wins at a column both state: the sub-band under
        # FUNDING ADJUSTMENTS names SUPPLEMENTALS, TRANSFERS and RESCISSIONS,
        # and those are the roles, not the span above them.  A header row that
        # continues the run extends its band; one that starts a run begins a
        # new band rather than extending the last one.
        band = list(band) if previous_was_header else list(empty)
        for column, cell in enumerate(row):
            collapsed = _collapse(cell)
            if _is_header_label(collapsed):
                band[column] = collapsed
        previous_was_header = True
    return governing


def _is_header_row(row: Sequence[str | None]) -> bool:
    """Two header labels make a header row; one does not.

    One is not enough because a body cell can hold a word the header vocabulary
    also uses -- the blob cells carry ``DESCRIPTION`` and ``END`` inside
    sentences -- while no measured body row states two of them as whole cells.
    """
    return sum(1 for cell in row if _is_header_label(_collapse(cell))) >= 2


def grid_kind(table: object) -> str | None:
    """Which of the print's three grids a table is, from the label its first row states."""
    cells = table.cells
    first = {_collapse(cell) for cell in cells[0]}
    for label, kind in _GRID_BY_FIRST_LABEL:
        if label in first:
            return kind
    return None


def table_period(table: object) -> tuple[str | None, str | None]:
    """The reporting period the table's own column headers state, as ISO dates.

    Read from the headers and never from the volume's cover: a continuation
    page states no cover, and a ``payee_detail`` table states no date at all,
    which is why both are NULL there rather than filled from somewhere else.
    """
    start = end = None
    for row in table.cells:
        for cell in row:
            collapsed = _collapse(cell)
            if not collapsed:
                continue
            period = _PERIOD.search(collapsed)
            if period is not None:
                start = start or _iso(period.group(1))
                end = end or _iso(period.group(2))
            elif collapsed.startswith(("FUNDS AVAILABLE AS OF", "NET FUNDS AVAILABLE AS OF")):
                start = start or _iso(collapsed)
            elif collapsed.startswith("UNEXPENDED BALANCE AS OF"):
                end = end or _iso(collapsed)
    return start, end


def _row_kind(row: Sequence[str | None]) -> str:
    if _is_header_row(row):
        return "header"
    stated = [cell for cell in row if cell is not None]
    if stated and _collapse(stated[0]) == _TOTALS_CELL:
        return "total"
    if any(_ORGANIZATION_TOTALS in (cell or "") for cell in row):
        return "total"
    return "entry"


#: Keywords that mark a summary or balance description rather than an individual
#: payment line; shared with :mod:`spicy_docs.reading.senate_payment_candidates`.
SUMMARY_DESCRIPTION_KEYWORDS: tuple[str, ...] = ("TOTAL", "BALANCE")

#: Exact two-decimal monetary token accepted inside unruled B-page text blocks.
#: Requiring ``.dd`` and valid comma grouping rejects page labels, fiscal years,
#: account numbers, dates and multi-decimal non-monetary ratios while matching
#: every measured positive and negative spelling (2011--2026, with or without ``$``).
_MONETARY_TOKEN = re.compile(
    r"(?:(?:-?\$?|\$-?)(?:\d{1,3}(?:,\d{3})+|\d+|)\.\d{2}"
    r"|\(\$?(?:\d{1,3}(?:,\d{3})+|\d+|)\.\d{2}\))\Z"
)

#: Payroll and object-class subtotal lines printed inside unruled B-page entry
#: cells.  Excluding them from ``entry`` row amounts prevents double-counting
#: category or payroll totals alongside the itemized payment/salary lines.
_SUBTOTAL_LABELS: frozenset[str] = frozenset(
    {
        "PERSONNEL COMP. FULL-TIME PERMANENT",
        "PERSONNEL COMPENSATION",
        "PERSONNEL BENEFITS",
        "OTHER PERSONNEL COMPENSATION",
        "RE-EMPLOYED ANNUITANTS",
        "REEMPLOYED ANNUITANT",
        "REEMPLOYED ANNUITANTS",
        "BENEFITS FOR NON SENATE/FORMER PERSONNEL",
        "WHEN ACTUALLY EMPLOYED (WAE)",
        "EMPLOYEE WITHHOLDINGS",
        "SPECIAL PERSONNEL SERVICES",
        "NET PAYROLL EXPENSES",
        "TRAVEL AND TRANSPORTATION OF PERSONS",
        "TRANSPORTATION OF THINGS",
        "RENT, COMMUNICATIONS AND UTILITIES",
        "PRINTING AND REPRODUCTION",
        "OTHER CONTRACTUAL SERVICES",
        "SUPPLIES AND MATERIALS",
        "ACQUISITION OF ASSETS",
        "MEMBER PROTECTION EXPENSES",
        "NET REVENUES",
        "GRANTS, SUBSIDIES AND CONTRIBUTIONS",
        "INSURANCE CLAIMS AND INDEMNITIES",
        "OTHER SERVICES",
    }
)
_SUMMARY_WORD = re.compile(r"\b(?:SUB)?TOTALS?\b|\bBALANCE\b")


def is_summary_description(description: str) -> bool:
    """True when a payment-column description states a summary or balance label."""
    upper = " ".join(description.upper().split())
    return any(keyword in upper for keyword in SUMMARY_DESCRIPTION_KEYWORDS)


def _is_blank_row(row: Sequence[str | None]) -> bool:
    """True when every cell in a table observation row is absent or whitespace-only."""
    return all(not (cell or "").strip() for cell in row)


def _is_noise_line(stripped: str) -> bool:
    """True for page headings, exact column header labels, page labels and funding-year lines."""
    if stripped in SECTION_HEADINGS or stripped.startswith("SUMMARY OF TRANSACTIONS BY APPROPRIATIONS"):
        return True
    if _collapse(stripped) in HEADER_LABELS:
        return True
    if _PRINTED_PAGE.fullmatch(stripped) is not None:
        return True
    return funding_year_label(stripped) is not None


def _is_entry_subtotal_prefix(prefix: str) -> bool:
    """True when the label before an entry amount is a subtotal, summary or header rather than a payment."""
    collapsed = " ".join(prefix.upper().split())
    if not collapsed:
        return True
    if _is_header_label(collapsed) or collapsed in _SUBTOTAL_LABELS:
        return True
    if collapsed.startswith("UNEXPENDED BALANCE AS OF"):
        return True
    # Guard summary/total lines (sharing SUMMARY_DESCRIPTION_KEYWORDS semantics)
    # without dropping dated voucher rows whose payee name contains "TOTAL".
    return _SLASHED.search(collapsed) is None and _SUMMARY_WORD.search(collapsed) is not None


def _decimal_text(amount: Decimal) -> str:
    return "0.00" if amount == 0 and amount.is_signed() else str(amount)


def extract_unruled_amounts(cell: str, *, row_kind: str) -> list[dict[str, str]]:
    """Signed monetary amounts stated inside one unruled B-page cell, in printed order.

    ``header`` rows yield nothing.  ``entry`` rows require a single trailing
    two-decimal monetary token preceded by a non-subtotal payment/payroll label
    (excluding headers, page numbers, bare integers, payroll/object-class
    subtotals and summary lines).  ``total`` rows (the ``organization_detail``
    summary block) keep every trailing monetary column on each summary line.
    """
    if row_kind == "header":
        return []
    found: list[dict[str, str]] = []
    for line in cell.split("\n"):
        stripped = line.strip()
        if not stripped or _is_noise_line(stripped):
            continue
        tokens = stripped.split()
        tail = len(tokens)
        while tail > 0 and _MONETARY_TOKEN.fullmatch(tokens[tail - 1]) is not None:
            tail -= 1
        money_tokens = tokens[tail:]
        if not money_tokens:
            continue
        if row_kind == "entry":
            if len(money_tokens) != 1:
                continue
            prefix = " ".join(tokens[:tail])
            if _is_entry_subtotal_prefix(prefix):
                continue
        for token in money_tokens:
            amount = parse_amount(token)
            if amount is not None:
                found.append({"text": token, "amount": _decimal_text(amount)})
    return found


def _row_amounts(
    row: Sequence[str | None], *, ruled: bool = True, row_kind: str = "entry"
) -> tuple[list[list[dict[str, str]] | None], int]:
    """Every amount the row states, per column, in printed order.

    On ruled rows a money cell stacks one amount per fiscal year, so the unit is
    the whole line.  On unruled B-page rows (``ruled=False``), trailing monetary
    amounts are extracted from each non-subtotal line inside the blob cell.  A
    line that does not parse contributes nothing and stands unchanged in
    ``cells_json``.
    """
    columns: list[list[dict[str, str]] | None] = []
    total = 0
    for cell in row:
        if cell is None:
            columns.append(None)
            continue
        if ruled:
            found = [
                {"text": line.strip(), "amount": str(amount)}
                for line in cell.split("\n")
                if (amount := parse_amount(line)) is not None
            ]
        else:
            found = extract_unruled_amounts(cell, row_kind=row_kind)
        total += len(found)
        columns.append(found or None)
    return columns, total


def shape_senate_expenditure_rows(
    table: object,
    page_text: str,
    *,
    package_id: str,
    file_name: str,
    table_ordinal: int,
    page_count: int,
    pages_read: int,
    body_rendition: str,
    body_derivation: str,
    context: PageContext | None = None,
) -> list[Row]:
    """Every published row of one ruled table, pure over the observation and the page text.

    ``table`` is an ``extraction.model.TableObservation`` read structurally, so this module stays the stdlib-only leaf
    ``schemas`` is.  ``context`` is :func:`page_context`'s output, passed in when a caller shapes several tables from
    one page so the text is scanned and hashed once; for a table of ``R`` rows and ``C`` columns this is
    ``O(N + R * C)``.
    """
    for attribute in ("page", "bbox", "row_count", "column_count", "cells"):
        if not hasattr(table, attribute):
            raise TableContractError(f"a table observation must state {attribute}")
    if context is None:
        context = page_context(page_text)
    cells = table.cells
    kind = grid_kind(table)
    period_start, period_end = table_period(table)
    capped = pages_read < page_count
    bbox = table.bbox
    bands = _governing_headers(cells)
    rows: list[Row] = []
    for ordinal, row in enumerate(cells):
        if _is_blank_row(row):
            continue
        headers = bands[ordinal]
        row_kind = _row_kind(row)
        ruled = sum(1 for cell in row if cell is not None) > 1
        amounts, amount_count = _row_amounts(row, ruled=ruled, row_kind=row_kind)
        promoted = {
            "account_title": None,
            "account_number": None,
        }
        if ruled:
            for column, label in enumerate(headers):
                if label == "APPROPRIATION TITLE":
                    promoted["account_title"] = row[column]
                elif label == "NO.":
                    promoted["account_number"] = row[column]
        rows.append(
            {
                "package_id": text(package_id),
                "file_name": text(file_name),
                "page": text(table.page),
                "table_ordinal": text(table_ordinal),
                "row_ordinal": text(ordinal),
                "text_sha256": text(context.text_sha256),
                "printed_page": text(context.printed_page),
                "section_heading": text(context.section_heading),
                "grid_kind": text(kind),
                "row_kind": text(row_kind),
                "cells_ruled": flag(ruled),
                "office": text(context.office),
                "funding_year": text(context.funding_year),
                "funding_year_end": text(context.funding_year_end),
                "appropriation_title": text(context.appropriation_title),
                "period_start": text(period_start),
                "period_end": text(period_end),
                "column_headers_json": json_column(headers),
                "cells_json": json_column(list(row)),
                "account_title": text(promoted["account_title"]),
                "account_number": text(promoted["account_number"]),
                "amounts_json": json_column(amounts),
                "amount_count": text(amount_count),
                "table_row_count": text(table.row_count),
                "table_column_count": text(table.column_count),
                "bbox_x0": text(bbox.x0 if bbox is not None else None),
                "bbox_y0": text(bbox.y0 if bbox is not None else None),
                "bbox_x1": text(bbox.x1 if bbox is not None else None),
                "bbox_y1": text(bbox.y1 if bbox is not None else None),
                "page_count": text(page_count),
                "pages_read": text(pages_read),
                "pages_capped": flag(capped),
                "body_rendition": text(body_rendition),
                "body_derivation": text(body_derivation),
                "extraction_rule_version": text(SENATE_EXPENDITURE_RULE_VERSION),
            }
        )
    return rows


@dataclass(frozen=True, slots=True)
class ColumnTotal:
    """One column of the print's own ``Totals`` row against the rows it totals."""

    column: int
    header: str | None
    stated: Decimal
    summed: Decimal

    @property
    def agrees(self) -> bool:
        return self.stated == self.summed


def summary_totals(rows: Sequence[Row]) -> list[ColumnTotal]:
    """The print's stated ``Totals`` row against the entry rows above it, column by column.

    Each money column is the sum of every line of every cell in that column over every entry row of the section, across
    pages, since a cell stacks one amount per fiscal year.  Refuses to answer rather than answering weakly: zero or more
    than one ``total`` row returns an empty list, so "nothing to check" cannot read as agreement; an entry row narrower
    than the total row contributes nothing to the columns it lacks rather than raising.
    """
    from spicy_docs.schemas.tables import read_json_column

    summary = [row for row in rows if row["grid_kind"] == "appropriation_summary"]
    totals = [row for row in summary if row["row_kind"] == "total"]
    if len(totals) != 1:
        return []
    stated_row = totals[0]
    stated_amounts = read_json_column(stated_row["amounts_json"])
    headers = read_json_column(stated_row["column_headers_json"])
    entries = [read_json_column(row["amounts_json"]) for row in summary if row["row_kind"] == "entry"]
    out: list[ColumnTotal] = []
    for column, found in enumerate(stated_amounts):
        if not found:
            continue
        stated = sum((Decimal(one["amount"]) for one in found), Decimal(0))
        summed = Decimal(0)
        for amounts in entries:
            cell = amounts[column] if column < len(amounts) else None
            if cell:
                summed += sum((Decimal(one["amount"]) for one in cell), Decimal(0))
        out.append(ColumnTotal(column, headers[column] if column < len(headers) else None, stated, summed))
    return out


__all__ = [
    "HEADER_LABELS",
    "SECTION_HEADINGS",
    "SENATE_EXPENDITURES",
    "SENATE_EXPENDITURE_RULE_VERSION",
    "SUMMARY_DESCRIPTION_KEYWORDS",
    "ColumnTotal",
    "PageContext",
    "extract_unruled_amounts",
    "funding_year_label",
    "grid_kind",
    "is_summary_description",
    "page_context",
    "parse_amount",
    "shape_senate_expenditure_rows",
    "summary_totals",
    "table_period",
]
