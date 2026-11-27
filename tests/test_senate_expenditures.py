"""The Secretary of the Senate's ruled tables, read from two bounded page ranges.

The fixtures are real page ranges cut from two retained volumes (provenance in the fixtures README), not excerpts;
this module owns the measured facts about the print, the falsifiable totals check against the print's own Totals row,
and the shaped rows the generic contract loop in ``tests/test_table_contracts.py`` runs over."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from functools import cache
from pathlib import Path

import pytest

from spicy_docs.extraction.model import TableObservation
from spicy_docs.schemas import TABLE_CONTRACTS
from spicy_docs.schemas.senate_expenditure_tables import (
    SENATE_EXPENDITURE_RULE_VERSION,
    extract_unruled_amounts,
    funding_year_label,
    grid_kind,
    is_summary_description,
    page_context,
    parse_amount,
    shape_senate_expenditure_rows,
    summary_totals,
    table_period,
)
from spicy_docs.schemas.tables import Row, digest, read_json_column

pytest.importorskip("pymupdf", reason="needs the 'pdf' extra: uv sync --extra pdf")

FIXTURES = Path(__file__).parent / "fixtures/senate_expenditures"

#: The whole SUMMARY OF TRANSACTIONS BY APPROPRIATIONS section of Part I of the
#: 119th Congress's first report, A-1 to A-7, ending on the print's own Totals
#: row.  The one fixture that makes the totals check runnable.
SUMMARY_ONLY = "GPO-CDOC-119sdoc3-1.pages11-17.pdf"
#: A second whole summary section from the other volume and the other reporting
#: period, plus the first six pages of its detailed statement: the other two
#: grids, one office block and its continuation pages.
BOTH_GRIDS = "GPO-CDOC-119sdoc6-2.pages11-22.pdf"

_SOURCES = {one["fixture"]: one for one in json.loads((FIXTURES / "sources.json").read_text())}


@cache
def pages_for(fixture: str):
    """Every ``PageResult`` of one fixture, read once per session with ``tables=True``."""
    from spicy_docs.extraction.api import DocumentExtractor, NativeText

    source = (FIXTURES / fixture).read_bytes()
    extractor = DocumentExtractor(NativeText(), tables=True)
    return tuple(extractor.extract(source, media_type="application/pdf"))


@cache
def rows_for(fixture: str) -> tuple[Row, ...]:
    """Every shaped row of one fixture.

    ``page_count`` and ``pages_read`` are the *volume's*, not the cut's: these
    pages were read out of a 1,335- and a 1,264-page print, which is what makes
    every count taken over these rows a floor and ``pages_capped`` true.
    """
    source = _SOURCES[fixture]
    first, last = source["pages"]
    out: list[Row] = []
    for result in pages_for(fixture):
        context = page_context(result.text)
        for ordinal, table in enumerate(result.tables):
            out.extend(
                shape_senate_expenditure_rows(
                    table,
                    result.text,
                    package_id=source["package_id"],
                    file_name=source["source_file"],
                    table_ordinal=ordinal,
                    page_count=source["source_page_count"],
                    pages_read=last - first + 1,
                    body_rendition="pdf",
                    body_derivation="pdf-extraction-lines",
                    context=context,
                )
            )
    return tuple(out)


def identities_for(fixture: str) -> tuple[tuple[str, ...], ...]:
    """Each row's identity rebuilt from the extraction, never read back out of the row.

    The page, the table ordinal and the row ordinal are walked from the
    ``PageResult`` stream (skipping all-blank rows the shaper omits) and the
    digest is taken from the page text here, so a shaper that mis-keyed a row
    fails rather than agreeing with itself.
    """
    source = _SOURCES[fixture]
    out: list[tuple[str, ...]] = []
    for result in pages_for(fixture):
        page_digest = digest(result.text)
        for ordinal, table in enumerate(result.tables):
            for row_ordinal, row in enumerate(table.cells):
                if all(not (cell or "").strip() for cell in row):
                    continue
                out.append(
                    (
                        source["package_id"],
                        source["source_file"],
                        str(result.metadata["page"]),
                        str(ordinal),
                        str(row_ordinal),
                        page_digest,
                    )
                )
    return tuple(out)


# ---------------------------------------------------------------------------
# What the print actually is, pinned.
# ---------------------------------------------------------------------------


#: Measured 2026-09-20 over 160 pages of these two volumes and reproduced here
#: over the 19 committed ones (with 3 all-blank B-page rows dropped in BOTH_GRIDS:
#: B-1243 row 4, B-1245 row 4, B-1246 row 4).  Receipt:
#: ``~/Work/corpora/supply-2026-09-02/receipts/senate-expenditure-tables-2026-09-20/``.
MEASURED = {
    SUMMARY_ONLY: {"pages": 7, "tables": 7, "rows": 43},
    BOTH_GRIDS: {"pages": 12, "tables": 12, "rows": 68},
}


@pytest.mark.parametrize("fixture", sorted(MEASURED))
def test_every_page_carries_exactly_one_ruled_table(fixture: str) -> None:
    """139 of 139 sampled pages carried one table; never two, never one spanning two."""
    pages = pages_for(fixture)
    assert len(pages) == MEASURED[fixture]["pages"]
    assert [len(page.tables) for page in pages] == [1] * len(pages)
    assert sum(len(page.tables) for page in pages) == MEASURED[fixture]["tables"]
    assert len(rows_for(fixture)) == MEASURED[fixture]["rows"]


def test_the_print_draws_three_grids_and_the_first_row_says_which() -> None:
    kinds = [grid_kind(table) for fixture in MEASURED for page in pages_for(fixture) for table in page.tables]
    assert kinds.count("appropriation_summary") == 13
    assert kinds.count("organization_detail") == 3
    assert kinds.count("payee_detail") == 3
    assert None not in kinds


def test_the_measured_geometry_is_what_these_pages_carry() -> None:
    """The rollup pinned rows 3/5/11 and columns 7/10 min to max over 480 pages."""
    shapes = [
        (table.row_count, table.column_count)
        for fixture in MEASURED
        for page in pages_for(fixture)
        for table in page.tables
    ]
    assert min(rows for rows, _ in shapes) == 3
    assert max(rows for rows, _ in shapes) == 11
    assert sorted({columns for _, columns in shapes}) == [7, 9, 10]


def test_the_print_rules_the_summary_rows_and_not_the_payee_rows() -> None:
    """The decisive measurement: a payee line is a line inside one cell, not a ruled row.

    Every ``appropriation_summary`` entry row has all nine cells; every
    ``organization_detail`` and ``payee_detail`` entry row has exactly one.
    This is why the contract carries no ``payee_name`` or ``amount`` column.
    """
    ruled_by_grid: dict[str, set[bool]] = {}
    for fixture in MEASURED:
        for row in rows_for(fixture):
            if row["row_kind"] != "entry":
                continue
            ruled_by_grid.setdefault(row["grid_kind"], set()).add(row["cells_ruled"] == "true")
    assert ruled_by_grid["appropriation_summary"] == {True}
    assert ruled_by_grid["organization_detail"] == {False}
    assert ruled_by_grid["payee_detail"] == {False}
    for row in rows_for(BOTH_GRIDS):
        if row["row_kind"] == "entry" and row["grid_kind"] != "appropriation_summary":
            assert sum(1 for cell in read_json_column(row["cells_json"]) if cell is not None) == 1


def test_the_governing_header_band_is_the_nearest_one_and_not_the_first() -> None:
    """An organization_detail table has two bands; column 0 changes role between them."""
    table = next(
        table for page in pages_for(BOTH_GRIDS) for table in page.tables if grid_kind(table) == "organization_detail"
    )
    rows = [row for row in rows_for(BOTH_GRIDS) if row["page"] == str(table.page)]
    bands = [read_json_column(row["column_headers_json"]) for row in rows]
    # Row 1 sits under the first band, which names no role for column 0 and
    # names DESCRIPTION at column 3.
    assert bands[1][0] is None
    assert bands[1][3] == "DESCRIPTION"
    # Row 4 sits under the second, which names column 0 DOCUMENT NO. and moves
    # DESCRIPTION to column 7.
    assert bands[4][0] == "DOCUMENT NO."
    assert bands[4][3] is None
    assert bands[4][7] == "DESCRIPTION"
    assert bands[4][-1] == "AMOUNT ($)"


def test_a_second_header_band_inherits_the_first_across_a_body_row() -> None:
    """The band walk looks back past a body row, and this is the case a rewrite breaks.

    `organization_detail` is header, body, header, header, body...: the second
    band's own row states nothing at column 3, and the label there has to come
    from the *first* band, two rows up and across an intervening body row. A
    walk that reset its accumulation at every non-header row would lose it and
    every test but this one would still pass.
    """
    table = next(
        table for page in pages_for(BOTH_GRIDS) for table in page.tables if grid_kind(table) == "organization_detail"
    )
    bands = [
        read_json_column(row["column_headers_json"]) for row in rows_for(BOTH_GRIDS) if row["page"] == str(table.page)
    ]
    # Row 2 is itself a header row; the band governing it is the one above it.
    assert bands[2][3] == "DESCRIPTION"
    assert bands[2][0] is None
    # Row 3 (the START/END sub-band) is governed by row 2's band alone.
    assert bands[3][0] == "DOCUMENT NO."
    # And a body row under both keeps the nearer band's roles, not the first's.
    assert bands[4][0] == "DOCUMENT NO."


def test_the_printed_page_label_is_stated_on_every_table_page() -> None:
    """139 of 139 measured pages state one, and it is what the volume's contents index by."""
    labels = [row["printed_page"] for row in rows_for(SUMMARY_ONLY)]
    assert None not in labels
    assert sorted(set(labels)) == ["A-1", "A-2", "A-3", "A-4", "A-5", "A-6", "A-7"]
    detail = {row["printed_page"] for row in rows_for(BOTH_GRIDS) if row["grid_kind"] != "appropriation_summary"}
    assert detail == {"B-1243", "B-1244", "B-1245", "B-1246", "B-1247", "B-1248"}


def test_the_office_block_comes_from_the_page_and_is_null_on_a_continuation_page() -> None:
    """The print states the office on the first page of a block only; the rest are NULL."""
    by_page = {}
    for row in rows_for(BOTH_GRIDS):
        by_page.setdefault(row["printed_page"], row)
    assert by_page["B-1243"]["office"] == "SENATOR JIM JUSTICE"
    assert by_page["B-1243"]["funding_year"] == "2025"
    assert by_page["B-1243"]["appropriation_title"] == ("SENATORS’ OFFICIAL PERSONNEL AND OFFICE EXPENSE ACCOUNT")
    assert by_page["B-1243"]["section_heading"] == "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES"
    assert by_page["B-1244"]["office"] is None
    assert by_page["B-1244"]["section_heading"] is None
    # The summary section names an appropriation, never an office.
    assert by_page["A-1"]["office"] is None
    assert by_page["A-1"]["section_heading"] == "SUMMARY OF TRANSACTIONS BY APPROPRIATIONS"


def test_the_period_is_read_off_the_prints_own_column_headers() -> None:
    periods = {
        (row["grid_kind"], row["period_start"], row["period_end"]) for fixture in MEASURED for row in rows_for(fixture)
    }
    assert ("appropriation_summary", "2024-10-01", "2025-03-31") in periods
    assert ("appropriation_summary", "2025-10-01", "2026-03-31") in periods
    assert ("organization_detail", "2025-10-01", "2026-03-31") in periods
    # A payee_detail table's header states no date at all, and nothing invents one.
    assert ("payee_detail", None, None) in periods


def test_the_account_columns_are_filled_only_where_the_print_rules_the_cells() -> None:
    filled = [row for fixture in MEASURED for row in rows_for(fixture) if row["account_title"] is not None]
    assert {row["grid_kind"] for row in filled} == {"appropriation_summary"}
    assert all(row["cells_ruled"] == "true" for row in filled)
    first = next(row for row in rows_for(SUMMARY_ONLY) if row["row_kind"] == "entry")
    assert first["account_title"] == "COMPENSATION OF\nMEMBERS\n2023\n2024\n2025"
    assert first["account_number"] == "0100"


# ---------------------------------------------------------------------------
# The check that can fail.
# ---------------------------------------------------------------------------


#: What each fixture's section states on its own Totals row, read off the print
#: by eye so the check compares against something this code did not compute.
STATED_TOTALS = {
    SUMMARY_ONLY: {2: "1771557289.86", 6: "-649330011.60", 7: "1944352.28", 8: "1124171630.54"},
    BOTH_GRIDS: {2: "2055856462.50", 6: "-627015388.75", 7: "1693153.22", 8: "1430534226.97"},
}


@pytest.mark.parametrize("fixture", sorted(MEASURED))
def test_the_parsed_amounts_sum_to_the_prints_own_totals_row(fixture: str) -> None:
    """Seven money columns, 93 stacked amounts over 28 account rows, to the cent.

    This is the one check this family offers that can fail: a dropped cell, a
    column read one place over, or an amount parsed loosely all move a sum, and
    none of them would look like an error anywhere else.
    """
    checks = summary_totals(rows_for(fixture))
    assert len(checks) == 7
    for check in checks:
        assert check.agrees, f"column {check.column} ({check.header}): {check.stated} != {check.summed}"
    by_column = {check.column: check for check in checks}
    for column, stated in STATED_TOTALS[fixture].items():
        assert by_column[column].stated == Decimal(stated)
        assert by_column[column].summed == Decimal(stated)


def test_the_totals_check_notices_a_dropped_row() -> None:
    """The check above passes trivially if it cannot fail; prove it bites."""
    rows = list(rows_for(SUMMARY_ONLY))
    dropped = next(
        index
        for index, row in enumerate(rows)
        if row["grid_kind"] == "appropriation_summary" and row["row_kind"] == "entry" and row["amount_count"] != "0"
    )
    del rows[dropped]
    assert any(not check.agrees for check in summary_totals(rows))


def test_the_totals_check_refuses_rather_than_agreeing_with_nothing() -> None:
    """No stated total is not agreement, and must not read as one."""
    without = [row for row in rows_for(SUMMARY_ONLY) if row["row_kind"] != "total"]
    assert summary_totals(without) == []
    assert summary_totals([]) == []


# ---------------------------------------------------------------------------
# The helpers, directly.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("1,234.56", Decimal("1234.56")),
        ("$19.96", Decimal("19.96")),
        (".00", Decimal("0.00")),
        ("-12,161,280.90", Decimal("-12161280.90")),
        ("(1,234.56)", Decimal("-1234.56")),
        ("0.00", Decimal(0)),
        # The sign before the dollar sign: how the print writes every negative
        # in an organization summary, 72 distinct of them on the measured
        # pages. Stripping `$` first stranded the `-` and refused the amount.
        ("-$204,348.74", Decimal("-204348.74")),
        ("-$8,819.25", Decimal("-8819.25")),
        ("$-8,819.25", Decimal("-8819.25")),
    ],
)
def test_every_amount_spelling_the_print_uses_parses(printed: str, expected: Decimal) -> None:
    assert parse_amount(printed) == expected


@pytest.mark.parametrize(
    "printed",
    ["", "   ", "-", "—", "Totals", "2025", None, "X (REVOLVING)", "B-1243", "--5.00", "-$-5.00", "$"],
)
def test_a_string_the_print_does_not_mean_as_an_amount_refuses(printed: str | None) -> None:
    """A bare year, a dash and a label are not amounts; guessing would publish an invention.

    A doubled sign refuses too: the sign comes off exactly once, so `--5.00`
    is not quietly read as a negative five.
    """
    assert parse_amount(printed) is None


def test_a_bare_year_inside_an_account_title_is_not_counted_as_an_amount() -> None:
    """The title cell stacks 2023/2024/2025 under the account name; none is money."""
    row = next(row for row in rows_for(SUMMARY_ONLY) if row["account_number"] == "0100")
    amounts = read_json_column(row["amounts_json"])
    assert amounts[0] is None
    assert [one["amount"] for one in amounts[2]] == ["798584.35", "687246.58", "24949150.00"]
    # Seven money columns, three fiscal years stacked in each: 21, and not the
    # 25 a rule accepting bare integers would give -- it read the three years
    # in the title cell *and* the `0100` in the account-number cell as money.
    assert row["amount_count"] == "21"


def test_the_page_context_reads_nothing_out_of_an_empty_page() -> None:
    empty = page_context("")
    assert empty.printed_page is None and empty.office is None
    assert empty.funding_year is None and empty.funding_year_end is None
    assert empty.text_sha256 == digest("")


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("Funding Year X", ("X", None)),
        ("Funding Year X (NO-YEAR)", ("X", None)),
        ("Funding Year X (REVOLVING)", ("X", None)),
        ("FUNDING YEAR X", ("X", None)),
        ("Funding Year 0509", ("0509", None)),
        ("Funding Year 2021-2023", ("2021", "2023")),
        ("Funding Year X-2009", None),
        ("Funding Year 2008-", None),
        ("Funding Year XX", None),
        ("Funding Year X (UNREVIEWED)", None),
    ],
)
def test_funding_designations_preserve_literals_and_refuse_unread_formats(literal, expected):
    assert funding_year_label(literal) == expected


def test_no_year_source_block_retains_office_and_appropriation():
    # The retained Apr–Sep2008 PartI p271 prints this block, including X.
    context = page_context(
        "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES\n"
        "EMERGENCY APPROPRIATION PUBLIC LAW 109-13\n"
        "Funding Year X\nMISCELLANEOUS ITEMS\nB-252"
    )
    assert (context.office, context.funding_year, context.funding_year_end, context.appropriation_title) == (
        "EMERGENCY APPROPRIATION PUBLIC LAW 109-13",
        "X",
        None,
        "MISCELLANEOUS ITEMS",
    )


#: Printed page B-48 of `GPO-CDOC-119sdoc3-1.pdf` (PDF page 66), verbatim from
#: the retained dump. A two-year appropriation, which is the spelling that
#: broke the first funding-year rule.
B48_PAGE_TAIL = (
    "AMOUNT ($)\n"
    "START\n"
    "END\n"
    "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES\n"
    "CHAPLAIN\n"
    "Funding Year          2021-2023\n"
    "SALARIES, OFFICERS AND EMPLOYEES\n"
    "B-48"
)


def test_a_multi_year_funding_block_states_its_office_like_any_other() -> None:
    """The regression the fixtures cannot reach, because both end before page 66.

    Five of the 83 office pages in the measured range spell a span --
    `Funding Year 2021-2023`, the Chaplain's blocks at printed B-48, B-49,
    B-51, B-53 and B-55. A rule matching only `\\d{4}` read no office on any of
    them, and because `office` is documented as forward-filled by the consumer,
    those rows would have been attributed to the *preceding* office: a wrong
    answer wearing a missing one's clothes.
    """
    context = page_context(B48_PAGE_TAIL)

    assert context.office == "CHAPLAIN"
    assert context.funding_year == "2021"
    assert context.funding_year_end == "2023"
    assert context.appropriation_title == "SALARIES, OFFICERS AND EMPLOYEES"
    assert context.section_heading == "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES"
    assert context.printed_page == "B-48"


def test_a_single_year_funding_block_states_no_span() -> None:
    """`funding_year_end` is NULL for one year, so a span is told apart rather than folded."""
    single = B48_PAGE_TAIL.replace("2021-2023", "2023").replace("B-48", "B-50")
    context = page_context(single)

    assert context.office == "CHAPLAIN"
    assert context.funding_year == "2023"
    assert context.funding_year_end is None
    assert context.printed_page == "B-50"


@pytest.mark.parametrize(
    ("last_line", "expected"),
    [
        ("A-7", "A-7"),
        ("B-1243", "B-1243"),
        ("B-2-146", "B-2-146"),
        ("x", "x"),
        ("(iii)", "(iii)"),
        ("viii", "viii"),
        # Not page labels: an ordinary word of roman letters, a bare number,
        # and the cover's own last line. Each must land as NULL rather than be
        # published as a locator.
        ("civil", None),
        ("mix", None),
        ("2025", None),
        ("MAY 14, 2025—Ordered to lie on the table", None),
        ("$8,301,439.18", None),
    ],
)
def test_only_a_page_label_the_print_uses_is_read_as_one(last_line: str, expected: str | None) -> None:
    assert page_context(f"SOMETHING\n{last_line}").printed_page == expected


def test_the_table_period_refuses_a_spelling_the_print_does_not_use() -> None:
    class _Table:
        cells = (("FUNDS AVAILABLE AS OF the first of October",), ("UNEXPENDED BALANCE AS OF 2025-03-31",))

    assert table_period(_Table()) == (None, None)


def test_a_table_observation_missing_a_field_refuses_rather_than_shaping_a_row() -> None:
    from spicy_docs.schemas.tables import TableContractError

    class _NotATable:
        page = 1

    with pytest.raises(TableContractError, match="must state bbox"):
        shape_senate_expenditure_rows(
            _NotATable(),
            "",
            package_id="GPO-CDOC-119sdoc3",
            file_name="GPO-CDOC-119sdoc3-1.pdf",
            table_ordinal=0,
            page_count=1,
            pages_read=1,
            body_rendition="pdf",
            body_derivation="pdf-extraction-lines",
        )


def test_every_row_states_the_read_was_capped_and_names_the_rule_version() -> None:
    """These pages come out of a 1,335-page print, so every count over them is a floor."""
    rows = rows_for(SUMMARY_ONLY)
    assert {row["pages_capped"] for row in rows} == {"true"}
    assert {row["page_count"] for row in rows} == {"1335"}
    assert {row["pages_read"] for row in rows} == {"7"}
    assert {row["extraction_rule_version"] for row in rows} == {SENATE_EXPENDITURE_RULE_VERSION}


def test_one_package_publishes_two_files_of_the_same_pages() -> None:
    """Why ``file_name`` is in the identity: the package id alone would collide them.

    ``GPO-CDOC-119sdoc3.pdf`` (the Full Report) and ``GPO-CDOC-119sdoc3-1.pdf``
    (Part I) are two files of one package whose first sixty pages extract to
    byte-identical text, measured on the rollup's own retained extracts.
    """
    contract = TABLE_CONTRACTS["senate_expenditures"]
    assert "file_name" in contract.identity
    row = dict(rows_for(SUMMARY_ONLY)[0])
    twin = dict(row, file_name="GPO-CDOC-119sdoc3.pdf")
    assert contract.key(row) != contract.key(twin)


#: PDF pages 29 and 32 (printed B-13, B-16) of Part I of the report for October 1, 2025 - March 31, 2026: two office
#: labels the print wraps over two lines (round 5, B5-2; provenance in the fixtures README).
WRAPPED_OFFICES = "GPO-CDOC-119sdoc6-1.pages29-32.pdf"


def test_a_wrapped_office_label_is_read_whole() -> None:
    """The rule read only the line above ``Funding Year``, so the Majority and Minority Conference chairs were both
    ``COMMITTEE (D)`` and the Majority Policy chair was ``(D)``."""
    raw = (FIXTURES / WRAPPED_OFFICES).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == _SOURCES[WRAPPED_OFFICES]["sha256"]
    contexts = {
        context.printed_page: context
        for context in (page_context(result.text) for result in pages_for(WRAPPED_OFFICES))
    }
    assert contexts["B-13"].office == "CHAIRMAN MAJORITY CONFERENCE COMMITTEE (D)"
    assert contexts["B-16"].office == "CHAIRMAN MAJORITY POLICY COMMITTEE (D)"
    for context in contexts.values():
        assert context.funding_year == "2024"
        assert context.section_heading == "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES"


def test_an_office_block_with_no_heading_reads_the_line_above_alone() -> None:
    page = "COLUMN HEADS\nSENATOR TIM KAINE\nFunding Year          2025\nSENATORS' OFFICIAL PERSONNEL\nB-1101"
    assert page_context(page).office == "SENATOR TIM KAINE"
    # A page that is one line of office and nothing above it still states it.
    assert page_context("SENATOR TIM KAINE\nFunding Year          2025\nB-1101").office == "SENATOR TIM KAINE"


def test_a_heading_directly_above_the_funding_year_states_no_office() -> None:
    page = "AMOUNT ($)\nDETAILED AND SUMMARY STATEMENT OF EXPENDITURES\nFunding Year          2025\nSALARIES\nB-7"
    context = page_context(page)
    assert context.office is None
    assert context.funding_year == "2025"


def test_context_corrections_move_the_rule_version() -> None:
    """A merge can replace older wrapped-office, no-year, blank-row and unruled-amount readings."""
    assert SENATE_EXPENDITURE_RULE_VERSION == "004"


def test_shared_table_without_geometry_retains_null_bbox_and_cell_values() -> None:
    table = TableObservation(1, None, 1, 2, (("A17", "1,500.00"),), ((None, None),))
    rows = shape_senate_expenditure_rows(
        table,
        "",
        package_id="GPO-CDOC-119sdoc3",
        file_name="report.pdf",
        table_ordinal=0,
        page_count=1,
        pages_read=1,
        body_rendition="pdf",
        body_derivation="ocr-observations",
    )
    assert len(rows) == 1
    assert rows[0]["cells_json"] == '["A17","1,500.00"]'
    assert all(rows[0][key] is None for key in ("bbox_x0", "bbox_y0", "bbox_x1", "bbox_y1"))


# ---------------------------------------------------------------------------
# Rule 004: drop all-blank rows and extract unruled B-page amounts.
# ---------------------------------------------------------------------------


def test_all_blank_rows_are_dropped_with_deterministic_row_ordinals() -> None:
    """Every emitted row carries at least one non-whitespace cell, and row_ordinal stays monotonic."""
    for fixture in (SUMMARY_ONLY, BOTH_GRIDS, WRAPPED_OFFICES):
        for row in rows_for(fixture):
            cells = read_json_column(row["cells_json"])
            assert any((cell or "").strip() for cell in cells), row

    # B-1243 originally has 7 rows with row 4 blank (['', None, ...]).
    b1243 = [row for row in rows_for(BOTH_GRIDS) if row["printed_page"] == "B-1243"]
    assert [row["row_ordinal"] for row in b1243] == ["0", "1", "2", "3", "5", "6"]

    # B-1246 (INTERN COMPENSATION - JUSTICE) has an empty payment box at row 4.
    b1246 = [row for row in rows_for(BOTH_GRIDS) if row["printed_page"] == "B-1246"]
    assert [row["row_ordinal"] for row in b1246] == ["0", "1", "2", "3"]

    # Synthetic table with empty, whitespace-only, and None rows interleaved.
    table = TableObservation(
        1,
        None,
        5,
        3,
        (
            ("DOCUMENT NO.", "DESCRIPTION", "AMOUNT ($)"),
            ("", None, None),
            ("   \n\t  ", None, ""),
            ("DJST20250194 10/07/2025 ERAJ SHIRVANI 08/05/2025 08/06/2025 STAFF INCIDENTALS $13.20", None, None),
            (None, None, None),
        ),
        tuple((None, None, None) for _ in range(5)),
    )
    shaped = shape_senate_expenditure_rows(
        table,
        "B-1243",
        package_id="GPO-CDOC-119sdoc6",
        file_name="GPO-CDOC-119sdoc6-2.pdf",
        table_ordinal=0,
        page_count=1,
        pages_read=1,
        body_rendition="pdf",
        body_derivation="pdf-extraction-lines",
    )
    assert [row["row_ordinal"] for row in shaped] == ["0", "3"]
    assert shaped[1]["amount_count"] == "1"


def test_unruled_b_page_positive_payments_totals_and_continuation_extract_cleanly() -> None:
    """Real B-1243..B-1248 unruled rows populate amounts while excluding payroll subtotals."""
    by_page_row = {(row["printed_page"], row["row_ordinal"]): row for row in rows_for(BOTH_GRIDS)}

    # B-1243 row 1 (organization_detail total): all 22 figures including closing balance.
    b1243_total = by_page_row[("B-1243", "1")]
    assert b1243_total["cells_ruled"] == "false" and b1243_total["row_kind"] == "total"
    assert b1243_total["amount_count"] == "22"
    total_amounts = read_json_column(b1243_total["amounts_json"])[3]
    assert total_amounts[0] == {"text": "3,168,980.00", "amount": "3168980.00"}
    assert {"text": "-$204,348.74", "amount": "-204348.74"} in total_amounts
    assert total_amounts[-1] == {"text": "$1,059,196.50", "amount": "1059196.50"}

    # B-1243 row 5 (payroll subtotal block: PERSONNEL BENEFITS / Net Payroll Expenses): excluded.
    b1243_payroll_sub = by_page_row[("B-1243", "5")]
    assert b1243_payroll_sub["row_kind"] == "entry" and b1243_payroll_sub["amount_count"] == "0"

    # B-1243 row 6 (5 voucher groups, 11 itemized positive payments verified visually).
    b1243_entries = by_page_row[("B-1243", "6")]
    assert b1243_entries["cells_ruled"] == "false" and b1243_entries["amount_count"] == "11"
    entry_amounts = read_json_column(b1243_entries["amounts_json"])[0]
    assert [one["amount"] for one in entry_amounts] == [
        "13.20",
        "165.89",
        "291.72",
        "15.27",
        "185.87",
        "872.42",
        "70.05",
        "586.66",
        "91.16",
        "141.40",
        "427.00",
    ]
    assert sum(Decimal(one["amount"]) for one in entry_amounts) == Decimal("2860.64")

    # B-1244 row 2 (continuation payee_detail): top itinerary unpriced, 27 positive payments extracted.
    b1244 = by_page_row[("B-1244", "2")]
    assert b1244["office"] is None and b1244["grid_kind"] == "payee_detail"
    assert b1244["amount_count"] == "27"
    b1244_amounts = read_json_column(b1244["amounts_json"])[0]
    assert b1244_amounts[0] == {"text": "$99.40", "amount": "99.40"}
    assert b1244_amounts[-1] == {"text": "$710.50", "amount": "710.50"}
    assert sum(Decimal(one["amount"]) for one in b1244_amounts) == Decimal("5007.16")

    # B-1246 row 1 (INTERN COMPENSATION total): all 8 figures including closing $48,300.00.
    b1246_total = by_page_row[("B-1246", "1")]
    assert b1246_total["amount_count"] == "8"
    assert read_json_column(b1246_total["amounts_json"])[3][-1] == {"text": "$48,300.00", "amount": "48300.00"}

    # B-1248 row 2 (employee payroll lines) extracted; row 3 (payroll subtotals) excluded.
    assert by_page_row[("B-1248", "2")]["amount_count"] == "9"
    assert by_page_row[("B-1248", "3")]["amount_count"] == "0"


def test_unruled_b_page_negative_adjustments_and_category_subtotals() -> None:
    """Negative adjustments/credits parse with sign preserved while category subtotals are excluded."""
    # Verbatim lines from visually reviewed GPO-CDOC-119sdoc6-2.pdf p.786 (B-2012).
    b2012_blob = (
        "0002883827 02/20/2026 SERGEANT AT ARMS 10/01/2025 10/31/2025 VOICE AND DATA COMM EQUIPMENT -$32,398.80\n"
        "DSHH20260041 01/08/2026 CITIBANK - PURCHASE CARD 11/19/2025 11/20/2025 IT SUPPORTIVE EQUIPMENT $509.56\n"
        "DSHH20260049 01/06/2026 CITIBANK - PURCHASE CARD 12/07/2025 12/07/2025 VOICE AND DATA COMM EQUIPMENT $178.26\n"
        "DSHH20260231 03/17/2026 CITIBANK - PURCHASE CARD 03/02/2026 03/02/2026 VOICE AND DATA COMM EQUIPMENT $73.58\n"
        "ACQUISITION OF ASSETS $761.40"
    )
    table = TableObservation(
        786,
        None,
        4,
        7,
        (
            (
                "DOCUMENT NO.",
                "DATE\nPOSTED",
                "PAYEE NAME",
                "OBLIGATION/SERVICE\nDATES",
                None,
                "DESCRIPTION",
                "AMOUNT ($)",
            ),
            (None, None, None, "START", "END", None, None),
            (b2012_blob, None, None, None, None, None, None),
            ("", None, None, None, None, None, None),
        ),
        tuple((None,) * 7 for _ in range(4)),
    )
    rows = shape_senate_expenditure_rows(
        table,
        "B-2012",
        package_id="GPO-CDOC-119sdoc6",
        file_name="GPO-CDOC-119sdoc6-2.pdf",
        table_ordinal=0,
        page_count=1264,
        pages_read=1264,
        body_rendition="pdf",
        body_derivation="pdf-extraction-lines",
    )
    assert len(rows) == 3  # blank row 3 dropped
    entry = rows[2]
    assert entry["row_ordinal"] == "2" and entry["amount_count"] == "4"
    extracted = read_json_column(entry["amounts_json"])[0]
    assert extracted == [
        {"text": "-$32,398.80", "amount": "-32398.80"},
        {"text": "$509.56", "amount": "509.56"},
        {"text": "$178.26", "amount": "178.26"},
        {"text": "$73.58", "amount": "73.58"},
    ]

    # Verbatim lines from visually reviewed GPO-CDOC-119sdoc6-2.pdf p.1099 (B-2325).
    b2325_blob = (
        "0002877577 11/14/2025 SERGEANT AT ARMS 08/01/2025 08/31/2025 FEDERAL AUDIO, VISUAL RECORDNG -$583.85\n"
        "0002879034 12/17/2025 SERGEANT AT ARMS 09/01/2025 09/30/2025 FEDERAL AUDIO, VISUAL RECORDNG -$3,856.45\n"
        "0002880044 01/05/2026 SERGEANT AT ARMS 10/01/2025 10/31/2025 FEDERAL AUDIO, VISUAL RECORDNG -$2,602.00\n"
        "0002880637 01/08/2026 SERGEANT AT ARMS 11/01/2025 11/30/2025 FEDERAL AUDIO, VISUAL RECORDNG -$1,369.00\n"
        "0002883570 02/20/2026 SERGEANT AT ARMS 12/01/2025 12/31/2025 FEDERAL AUDIO, VISUAL RECORDNG -$3,039.15\n"
        "0002884733 03/11/2026 SERGEANT AT ARMS 01/01/2026 01/31/2026 FEDERAL AUDIO, VISUAL RECORDNG -$1,371.30\n"
        "OTHER CONTRACTUAL SERVICES -$12,821.75"
    )
    extracted_b2325 = extract_unruled_amounts(b2325_blob, row_kind="entry")
    assert len(extracted_b2325) == 6
    assert sum(Decimal(item["amount"]) for item in extracted_b2325) == Decimal("-12821.75")


def test_unruled_amount_guards_exclude_noise_and_keep_valid_spellings() -> None:
    """Headers, page labels, non-monetary decimals, lone amounts and subtotals are excluded."""
    blob = (
        "DETAILED AND SUMMARY STATEMENT OF EXPENDITURES\n"
        "Funding Year 2025\n"
        "AMOUNT ($)\n"
        "B-1243\n"
        "CHARLESTON TO MARTINSBURG ROUTE 66 AND RETURN\n"
        "MASS MAIL RATIO 0.051046\n"
        "VERSION 2.5\n"
        "ACCOUNT 0100 FISCAL YEAR 2025\n"
        "$56,594.00\n"
        "SUBTOTAL $500.00\n"
        "ORGANIZATION TOTALS $1,000.00\n"
        "UNEXPENDED BALANCE AS OF 03/31/2026 $1,059,196.50\n"
        "TRAVEL AND TRANSPORTATION OF PERSONS $69.89\n"
        "Net Payroll Expenses $1,341,829.67\n"
        "SUMMARY TWO COLUMNS 100.00 200.00\n"
        # Valid positive, negative, accounting-parens, historical no-$, and vendor named TOTAL:
        "JE150000224 03/04/2015 02/27/2015 02/27/2015 TRAINING FEES -1,763.00\n"
        "NUNZIATA, GREGG T POLICY COUNSEL 56,622.67\n"
        "CREDIT ADJUSTMENT ($125.50)\n"
        "CREDIT ADJUSTMENT TWO $-45.00\n"
        "DJST20250999 01/15/2026 TOTAL WIRELESS INC 01/01/2026 01/10/2026 TELECOM $125.00"
    )
    assert extract_unruled_amounts(blob, row_kind="header") == []
    assert extract_unruled_amounts(blob, row_kind="entry") == [
        {"text": "-1,763.00", "amount": "-1763.00"},
        {"text": "56,622.67", "amount": "56622.67"},
        {"text": "($125.50)", "amount": "-125.50"},
        {"text": "$-45.00", "amount": "-45.00"},
        {"text": "$125.00", "amount": "125.00"},
    ]
    assert is_summary_description("ORGANIZATION TOTALS")
    assert is_summary_description("UNEXPENDED BALANCE AS OF 03/31/2026")
    assert not is_summary_description("STAFF TRANSPORTATION")
