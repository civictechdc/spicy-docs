"""OLRC classification tables prove their own Congress, session and rows.

The fixtures are bounded cuts of the 2026-09-19 captures in
`corpora/supply-2026-09-02/receipts/olrc-classification-2026-09-19/`: the
whole index minus its site menu, and the 2nd-session table's column header
plus nine of its 583 data lines, chosen to reach a quoted new-section act
section, a page span with no statviewer link and a bare ``nt`` row. What the
fixture run proves is the readers' refusals and the shape of one row; the
whole-page facts (583 rows in both orders, same multiset, 38 stated laws) are
receipted in that directory's ``parse_check.out``, which ran the same readers
over both full pages. Two whole archived session tables (1st session as of
2025-12-28, 2nd as of 2026-02-19) hold every row the page-column tests read.
"""

from __future__ import annotations

import re
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.uscode import UsCodeSourceError
from spicy_docs.sources.uscode.acquisition import UsCodeAcquirer, UsCodeAcquisitionBudget
from spicy_docs.sources.uscode.classification import (
    CLASSIFICATION_INDEX_URL,
    INDEX_TITLE,
    classification_table_file_name,
    classification_table_locator,
    parse_classification_index,
    parse_classification_table,
)

FIXTURES = Path(__file__).parent / "fixtures" / "uscode"
INDEX = (FIXTURES / "classification-tables-index.shtml").read_bytes()
TABLE = (FIXTURES / "classification-tbl119pl_2nd-head.htm").read_bytes()
BUDGET = UsCodeAcquisitionBudget(2, 1 << 20, 7, 0)


def cut_pre_block(body: bytes, *kept_lines: bytes) -> bytes:
    """Replace the page's ``<PRE>`` payload with the given lines."""
    start = body.index(b"<PRE>") + len(b"<PRE>")
    end = body.index(b"</pre>")
    lines = body[start:end].split(b"\n")
    header = next(line for line in lines if b"Title" in line and b"Stat." in line)
    return body[:start] + b"\n".join((header,) + kept_lines) + b"\n" + body[end:]


def test_the_index_lists_the_current_congress_tables_in_page_order():
    index = parse_classification_index(INDEX)
    assert index.title == INDEX_TITLE
    assert index.identity_basis == ("title:native",)
    assert [(link.congress, link.session, link.order) for link in index.tables] == [
        (119, 2, "public-law"),
        (119, 2, "code"),
        (119, 1, "public-law"),
        (119, 1, "code"),
    ]
    assert index.tables[0].url == "https://uscode.house.gov/classification/tbl119pl_2nd.htm"


def test_a_page_that_is_not_the_index_is_refused_rather_than_read_as_table_free():
    challenge = b"<html><head><title>Access Denied</title></head><body></body></html>"
    with pytest.raises(UsCodeSourceError, match="does not state the expected title"):
        parse_classification_index(challenge)


def test_an_index_with_the_right_title_but_no_tables_is_refused():
    bare = b"<html><head><title>UNITED STATES CODE CLASSIFICATION TABLES</title></head><body></body></html>"
    with pytest.raises(UsCodeSourceError, match="links no session tables"):
        parse_classification_index(bare)


def test_the_table_file_name_is_the_publishers_grammar():
    assert classification_table_file_name(119, 2) == "tbl119pl_2nd.html"
    assert classification_table_file_name(119, 1, "code") == "tbl119cd_1st.html"
    assert classification_table_locator(119, 2) == "https://uscode.house.gov/classification/tbl119pl_2nd.html"
    with pytest.raises(UsCodeSourceError, match="session must be 1 or 2"):
        classification_table_file_name(119, 3)
    with pytest.raises(UsCodeSourceError, match="order must be"):
        classification_table_file_name(119, 2, "popular")  # type: ignore[arg-type]


def test_the_table_proves_the_congress_and_session_its_caption_states():
    table = parse_classification_table(TABLE, congress=119, session=2)
    assert table.source == "classification-table"
    assert (table.congress, table.session, table.order) == (119, 2, "public-law")
    assert table.identity_basis == ("congress:native", "session:native")
    assert table.heading == "TABLE OF CLASSIFICATIONS FOR PUBLIC LAWS"
    assert table.stated_laws == "Public Law 119-70 and Public Laws 119-74 through 119-110"
    assert len(table.stated_law_numbers) == 38
    assert table.stated_law_numbers[0] == "119-70" and table.stated_law_numbers[-1] == "119-110"
    assert table.statutes_at_large_volume == "140"
    assert table.prepared_date == "September 16, 2026"


def test_a_table_for_another_session_is_refused_by_name():
    with pytest.raises(UsCodeSourceError, match="another Congress or session"):
        parse_classification_table(TABLE, congress=119, session=1)


def test_a_table_whose_caption_states_another_congress_is_refused():
    relabelled = TABLE.replace(b"119th Congress, 2nd Session", b"118th Congress, 2nd Session", 1)
    with pytest.raises(UsCodeSourceError, match="another Congress or session"):
        parse_classification_table(relabelled, congress=119, session=2)


def test_a_page_without_its_column_header_or_pre_block_is_refused():
    headerless = TABLE.replace(b"Title", b"Titlz", 1)
    with pytest.raises(UsCodeSourceError, match="lacks its column header"):
        parse_classification_table(headerless, congress=119, session=2)
    preless = TABLE[: TABLE.index(b"<PRE>")] + b"</body></html>"
    with pytest.raises(UsCodeSourceError, match="exactly one <PRE> block"):
        parse_classification_table(preless, congress=119, session=2)


def test_an_empty_or_truncated_table_is_refused_not_read_as_a_session_that_classified_nothing():
    empty = cut_pre_block(TABLE)
    with pytest.raises(UsCodeSourceError, match="states no rows"):
        parse_classification_table(empty, congress=119, session=2)
    with pytest.raises(UsCodeSourceError, match="not closed by </html>"):
        parse_classification_table(TABLE[:4096], congress=119, session=2)


def test_more_rows_than_max_rows_is_a_refusal():
    with pytest.raises(UsCodeSourceError, match="more rows than max_rows"):
        parse_classification_table(TABLE, congress=119, session=2, max_rows=5)


def test_rows_sliced_at_the_headers_offsets_and_their_law_numbers_held_to_the_caption_congress():
    table = parse_classification_table(TABLE, congress=119, session=2)
    first = table.records[0]
    assert (first.seq, first.usc_title, first.usc_section, first.description) == (0, "42", "5301", "nt new")
    assert (first.law_number, first.act_section) == ("119-70", "1")
    assert first.statutes_at_large_page == "3"
    assert (first.link_volume, first.link_page) == ("140", "3")
    # A page span keeps the printed column whole and states no statviewer link.
    spanned = next(record for record in table.records if record.link_volume is None)
    assert (spanned.usc_title, spanned.usc_section) == ("42", "1396a")
    assert spanned.description is None
    assert spanned.act_section == "6101(a)-(b)(2)"
    assert spanned.statutes_at_large_page == "637, 638"


def _first_data_line(body: bytes) -> bytes:
    start = body.index(b"<PRE>") + len(b"<PRE>")
    lines = body[start : body.index(b"</pre>")].split(b"\n")
    header = next(i for i, line in enumerate(lines) if b"Title" in line and b"Stat." in line)
    return lines[header + 2]


SESSION_1 = (FIXTURES / "classification-tbl119pl_1st-20251228.htm").read_bytes()
SESSION_2 = (FIXTURES / "classification-tbl119pl_2nd-20260219.htm").read_bytes()
#: The page column as the legend describes it: one page, or pages joined by a comma or a dash.
PAGE_TOKEN = re.compile(r"\d+(?:[–-]\d+)?(?:, \d+(?:[–-]\d+)?)*")


def test_an_act_section_reaching_past_the_header_label_stays_whole():
    """OLRC prints the ``139 Stat.`` label at column 67 and every page at column 70 or later, so the page cell
    starts where the row's own statviewer link does; slicing at the label cut these three 23-character sections.
    The unlinked span row reads at the table's usual link column."""
    table = parse_classification_table(SESSION_1, congress=119, session=1)
    read = [
        (row.law_number, row.usc_title, row.usc_section, row.act_section, row.statutes_at_large_page, row.link_page)
        for row in (table.records[160], table.records[360], table.records[573])
    ]
    assert read == [
        ("119-21", "14", "1181", '40001(a) "Subchapter V"', "127", "127"),
        ("119-21", "26", "250", "70323(a)(3)(A)(i), (ii)", "205", "205"),
        ("119-21", "26", "4471", '70604(a) "Subchapter C"', "285", "285"),
    ]
    span = next(r for r in table.records if r.act_section == "2207(a)-(e)")
    assert (span.law_number, span.statutes_at_large_page, span.link_page) == ("119-4", "43, 44", None)


@pytest.mark.parametrize(
    ("body", "session"), [(SESSION_1, 1), (SESSION_2, 2)], ids=["1st-2025-12-28", "2nd-2026-02-19"]
)
def test_every_row_of_a_whole_archived_table_reads_a_page_and_a_whole_act_section(body, session):
    """Over every row of a whole session table: the page cell is a page token, equals the link's page where the row
    links one, and the act section closes every quote and parenthesis it opens."""
    table = parse_classification_table(body, congress=119, session=session)
    for row in table.records:
        assert PAGE_TOKEN.fullmatch(row.statutes_at_large_page or ""), row
        assert row.link_page in (None, row.statutes_at_large_page), row
        act = row.act_section or ""
        assert act.count('"') % 2 == 0 and act.count("(") == act.count(")"), row


def test_a_section_that_touches_or_passes_its_page_link_is_cut_at_the_link():
    """Pub. L. 119-60 §7201(c) prints 25-, 26- and 27-character sections, the first touching the page at column 70
    and the others pushing it to 71 and 72. OLRC's site served maintenance pages and no archive holds that table,
    so these lines are rebuilt from the published law_code_sections rows (laws generation c1ed486d, session 1,
    seq 2541-2543) at the page's own column offsets; the link starts right after the closing quote, as the
    published cut (``I"1677``) shows."""
    link = '<a href="/statviewer.htm?volume=139&page=1677">1677</a>'
    lines = [
        f"14    {section:<13}prec new         119-60   {act}{link}".encode()
        for section, act in (
            ("301", '7201(c)(1) "Subchapter I"'),
            ("302", '7201(c)(2) "Subchapter II"'),
            ("331", '7201(c)(3) "Subchapter III"'),
        )
    ]
    table = parse_classification_table(cut_pre_block(SESSION_1, *lines), congress=119, session=1)
    assert [(r.usc_section, r.act_section, r.statutes_at_large_page) for r in table.records] == [
        ("301", '7201(c)(1) "Subchapter I"', "1677"),
        ("302", '7201(c)(2) "Subchapter II"', "1677"),
        ("331", '7201(c)(3) "Subchapter III"', "1677"),
    ]


def test_a_table_with_no_links_keeps_the_header_column():
    """With no statviewer link to say where pages start, the label's column stands; short sections read the same."""
    linked = parse_classification_table(SESSION_2, congress=119, session=2)
    bare = re.sub(rb'<a href="/statviewer\.htm\?[^"]*">([^<]*)</a>', rb"\1", SESSION_2)
    unlinked = parse_classification_table(bare, congress=119, session=2)
    assert all(row.link_page is None for row in unlinked.records)
    assert [(r.act_section, r.statutes_at_large_page) for r in unlinked.records] == [
        (r.act_section, r.statutes_at_large_page) for r in linked.records
    ]


def test_a_statviewer_link_left_of_the_act_section_column_is_refused():
    line = b'42    5301         nt new           119-70 <a href="/statviewer.htm?volume=140&page=3">3</a>'
    with pytest.raises(UsCodeSourceError, match="left of the act-section column"):
        parse_classification_table(cut_pre_block(TABLE, line), congress=119, session=2)
    blank_target = (
        b'42    5301         nt new           119-70 <a target="_blank" href="/statviewer.html?volume=140&page=3">3</a>'
    )
    with pytest.raises(UsCodeSourceError, match="left of the act-section column"):
        parse_classification_table(cut_pre_block(TABLE, blank_target), congress=119, session=2)


@pytest.mark.parametrize(
    "anchor",
    [
        b'<a target="_blank" href="/statviewer.html?volume=140&page=3">3</a>',
        b'<a href="/statviewer.html?volume=140&page=3" target="_blank">3</a>',
        b'<a class="stat" target="_blank" href="/statviewer.html?volume=140&page=3" rel="noopener">3</a>',
        b'<a target="_blank" href="/statviewer.htm?volume=140&page=3">3</a>',
    ],
    ids=["target-before", "target-after", "attrs-both-sides", "htm-with-target"],
)
def test_statviewer_links_with_attributes_and_html_extension_parse_cleanly(anchor):
    line = b"42    5301         nt new           119-70   1                        " + anchor
    table = parse_classification_table(cut_pre_block(TABLE, line), congress=119, session=2)
    [row] = table.records
    assert (row.usc_title, row.usc_section, row.description, row.law_number, row.act_section) == (
        "42",
        "5301",
        "nt new",
        "119-70",
        "1",
    )
    assert (row.statutes_at_large_page, row.link_volume, row.link_page) == ("3", "140", "3")


def test_live_statviewer_html_table_matches_legacy_links_and_allows_unlinked_rows():
    live_shaped = TABLE.replace(b'href="/statviewer.htm?', b'target="_blank" href="/statviewer.html?')
    assert parse_classification_table(live_shaped, congress=119, session=2) == parse_classification_table(
        TABLE, congress=119, session=2
    )
    unlinked_line = b"42    5301         nt new           119-70   1                        3"
    [row] = parse_classification_table(cut_pre_block(TABLE, unlinked_line), congress=119, session=2).records
    assert (row.statutes_at_large_page, row.link_volume, row.link_page) == ("3", None, None)


def test_a_multi_link_page_span_keeps_the_full_printed_span_and_first_link_target():
    span_line = (
        b"42    1396a                         119-75   6101(a)-(b)(2)           "
        b'<a target="_blank" href="/statviewer.html?volume=140&page=637">637</a>, '
        b'<a target="_blank" href="/statviewer.html?volume=140&page=638">638</a>'
    )
    [row] = parse_classification_table(cut_pre_block(TABLE, span_line), congress=119, session=2).records
    assert (row.usc_title, row.usc_section, row.law_number, row.act_section) == (
        "42",
        "1396a",
        "119-75",
        "6101(a)-(b)(2)",
    )
    assert (row.statutes_at_large_page, row.link_volume, row.link_page) == ("637, 638", "140", "637")


@pytest.mark.parametrize(
    "bad_anchor",
    [
        b'<a target="_blank" href="/other.html?volume=140&page=3">3</a>',
        b'<a target="_blank" href="https://uscode.house.gov/statviewer.html?volume=140&page=3">3</a>',
        b'<a target="_blank" href="/statviewer.xhtml?volume=140&page=3">3</a>',
        b'<a target="_blank" href="/statviewer.html">3</a>',
        b'<a data-href="/statviewer.html?volume=140&page=3">3</a>',
        b'<a target="_blank" href="/statviewer.html?volume=140&page=3"><b>3</b></a>',
        b'<a href="/other.html">x</a> <a target="_blank" href="/statviewer.html?volume=140&page=3">3</a>',
    ],
    ids=[
        "non-statviewer-path",
        "absolute-url",
        "wrong-extension",
        "missing-query",
        "data-href-only",
        "nested-markup-in-text",
        "extra-non-statviewer-link",
    ],
)
def test_non_statviewer_or_extra_markup_links_are_still_refused(bad_anchor):
    line = b"42    5301         nt new           119-70   1                        " + bad_anchor
    with pytest.raises(UsCodeSourceError, match="markup other than a statviewer link"):
        parse_classification_table(cut_pre_block(TABLE, line), congress=119, session=2)


def test_a_row_named_for_another_congress_is_refused():
    stray = cut_pre_block(TABLE, _first_data_line(TABLE).replace(b"119-70", b"118-70"))
    with pytest.raises(UsCodeSourceError, match="names a law of another Congress"):
        parse_classification_table(stray, congress=119, session=2)
    numberless = cut_pre_block(TABLE, _first_data_line(TABLE).replace(b"119-70", b"      "))
    with pytest.raises(UsCodeSourceError, match="states no public law number"):
        parse_classification_table(numberless, congress=119, session=2)


def test_the_index_and_table_arrive_through_the_acquirer_with_evidence():
    class Transport(httpx.MockTransport):
        def __init__(self, *responses):
            self.responses = iter(responses)
            self.calls = []
            super().__init__(self.handle)

        def handle(self, request):
            self.calls.append(request)
            return next(self.responses)

    transport = Transport(
        httpx.Response(200, stream=httpx.ByteStream(INDEX), headers={"content-type": "text/html;charset=UTF-8"}),
        httpx.Response(200, stream=httpx.ByteStream(TABLE), headers={"content-type": "text/html;charset=UTF-8"}),
    )
    with UsCodeAcquirer(budget=BUDGET, transport=transport) as source:
        index = source.acquire_classification_index()
        table = source.acquire_classification_table(119, 2)
    assert index.result.title == INDEX_TITLE and index.capture.byte_size == len(INDEX)
    assert index.capture.requested_url == CLASSIFICATION_INDEX_URL
    assert index.operation == "classification-index" and index.selection is None
    assert (table.result.congress, table.result.session) == (119, 2)
    assert table.operation == "classification-table"
    assert table.selection == {"congress": 119, "session": 2, "order": "public-law"}
    assert table.capture.requested_url == classification_table_locator(119, 2)
    assert index.request_count == 1 and table.request_count == 1  # per capture call


def test_moved_index_keeps_native_links_and_legacy_replay():
    moved = INDEX.replace(INDEX_TITLE.encode(), b"Classification Tables - US Code").replace(b'.htm"', b'.html"')
    index = parse_classification_index(moved)
    assert index.title == "Classification Tables - US Code"
    assert index.tables[0].href.endswith(".html")
    assert len(index.tables) == len(parse_classification_index(INDEX).tables)
    assert CLASSIFICATION_INDEX_URL.endswith("/tables.html")
