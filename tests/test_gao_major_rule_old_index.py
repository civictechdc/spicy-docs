"""GAO's old index of its 1996-2000 major-rule reports is read from one pinned capture, and each report from its page.

Pins the Internet Archive capture's reports and what the reader does with its untidy lines, with each rule's refusal
on a changed line; the product page as a one-page scope that admits only its own report; a walk that fetches the
index keyless and the pages through Zyte, resumes, and reads nothing back until every page is retained; and the
reports joining the merge as major-rule reports under their own scope.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import NamedTuple

import httpx
import pytest
from rulespec_artifacts import LocalBlobWriter

from spicy_docs.sources.gao.listing import GaoListingSourceError, walk_listing
from spicy_docs.sources.gao.major_rule_old_index import (
    INDEX,
    INDEX_SHA256,
    INDEX_URL,
    SCOPE_KEY,
    GaoOldIndexRun,
    GaoOldReport,
    main,
    parse_old_index,
    parser,
    read_old_index_run,
    walk_old_index,
)
from spicy_docs.sources.gao.major_rule_reports import (
    REPORT,
    GaoMajorRuleReport,
    merge_with_month_in_review,
)
from spicy_docs.sources.gao.major_rule_reports import SCOPE_KEY as LISTING_SCOPE_KEY
from spicy_docs.sources.gao.month_in_review import MAJOR_RULE_REPORT, GaoListingAcquirer, GaoListingBudget
from spicy_docs.sources.gao.native import gao_product_url
from spicy_docs.transport.zyte import ZyteBudget, ZyteTransport
from tests.test_gao_month_in_review import Clock, FakeZyte

FIXTURES = Path(__file__).parent / "fixtures" / "listings" / "gao-major-rule-old-index"
INDEX_BYTES = (FIXTURES / "majrule-2000-12-15.htm").read_bytes()
PAGE = (FIXTURES / "ogc-96-9.html").read_bytes()
LISTED = parse_old_index(INDEX_BYTES)
MIB = 1024 * 1024
#: The page cut to what the reader reads, each piece as captured: its canonical link, heading and publication block.
#: The walks serve it for every report, so 277 pages parse quickly; a test shows the whole page reads the same.
REDUCED = (
    b"<html><head>"
    + re.search(rb'<link rel="canonical"[^>]*>', PAGE)[0]
    + b"</head><body>"
    + re.search(rb"<h1.*?</h1>", PAGE, re.DOTALL)[0]
    + re.search(rb'<section id="block--post-title-info".*?</section>', PAGE, re.DOTALL)[0]
    + b"</body></html>"
)


def line(marker: bytes) -> bytes:
    """The index's one line that holds ``marker``."""
    (found,) = [row for row in INDEX_BYTES.split(b"\n") if marker in row]
    return found


def changed(marker: bytes, old: bytes, new: bytes) -> bytes:
    """The index with ``old`` replaced once, in the one line that holds ``marker``."""
    row = line(marker)
    assert row.count(old) == 1
    return INDEX_BYTES.replace(row, row.replace(old, new))


def as_report(product_id: str, *, body: bytes = REDUCED) -> bytes:
    """OGC-96-9's captured page served as another report's: only its id and its number change."""
    return body.replace(b"ogc-96-9", product_id.encode()).replace(b"OGC-96-9", product_id.upper().encode())


def site(**replace: bytes) -> dict[str, bytes]:
    """Every listed report's page, each OGC-96-9's page renamed."""
    return {
        gao_product_url(entry.product_id): replace.get(entry.product_id, as_report(entry.product_id))
        for entry in LISTED.entries
    }


def archive(body: bytes = INDEX_BYTES, *, calls: list | None = None, status: int = 200, **headers: str):
    """The Archive as a transport: it answers the capture's address with ``body``."""

    def answer(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(request.url))
        return httpx.Response(status, stream=httpx.ByteStream(body), headers={"content-type": "text/html", **headers})

    return httpx.MockTransport(answer)


def walk_pages(tmp_path, zyte: FakeZyte, *, requests: int = 400) -> tuple[int, list[dict]]:
    """The report pages' walk, as the command runs it, over a fake Zyte."""
    budget = ZyteBudget(requests)
    transport = ZyteTransport(zyte, max_bytes=4 * MIB, timeout_seconds=30, budget=budget)
    clock = Clock()
    code = walk_listing(
        [GaoOldReport(entry.product_id) for entry in LISTED.entries],
        acquirers=lambda: GaoListingAcquirer(
            budget=GaoListingBudget(min_request_interval_seconds=0, timeout_seconds=30, max_last_page_index=1),
            transport=transport,
            clock=clock,
        ),
        store=tmp_path / "store",
        receipts=tmp_path / "receipts.jsonl",
        zyte_budget=budget,
        proxy_record=transport.record_for,
        spacing_seconds=0,
        clock=clock,
        sleep=clock.sleep,
    )
    return code, [json.loads(row) for row in (tmp_path / "receipts.jsonl").read_text().splitlines()]


def read(tmp_path):
    return read_old_index_run(tmp_path / "receipts.jsonl", tmp_path / "store")


class Walked(NamedTuple):
    """One walk, stopped at its budget once and resumed, and what it read back each time."""

    root: Path
    rows: list[dict]
    calls: list[str]
    unfinished: GaoOldIndexRun
    run: GaoOldIndexRun


@pytest.fixture(scope="module")
def walked(tmp_path_factory) -> Walked:
    """The index, then every report's page in two runs; OGC-01-13's page states no day."""
    root = tmp_path_factory.mktemp("old-index")
    assert walk_old_index(store=root / "store", receipts=root / "receipts.jsonl", transport=archive()) == 0
    undated = as_report("ogc-01-13", body=REDUCED.replace(b"Apr 26, 1996", b""))
    zyte = FakeZyte(site(**{"ogc-01-13": undated}))
    walk_pages(root, zyte, requests=3)
    unfinished = read(root)
    code, rows = walk_pages(root, zyte, requests=300)
    assert code == 0
    return Walked(root, rows, zyte.calls, unfinished, read(root))


def test_the_capture_lists_each_report_once_keyed_by_the_number_its_files_spell():
    """277 reports, OGC-01-13 down to OGC-96-9, each with its own pair of files; the page is its own last."""
    assert (LISTED.page_index, LISTED.last_page_index, len(LISTED.entries)) == (0, 0, 277)
    assert len({entry.product_id for entry in LISTED.entries}) == 277
    first, last = LISTED.entries[0], LISTED.entries[-1]
    assert (first.product_id, first.product_number, first.issued, first.html_file, first.pdf_file) == (
        "ogc-01-13",
        "OGC-01-13",
        "2000-11-16",
        "og01013.htm",
        "og01013.pdf",
    )
    assert first.title.endswith("Revisions to Payment Policies Under the Physician Fee Schedule for Calendar Year 2001")
    assert (last.product_number, last.issued, last.title) == (
        "OGC-96-9",
        "1996-04-26",
        "Revision of Fee Schedules; 100% Fee Recovery, FY 1966",
    )


def test_an_entry_that_states_no_date_has_none():
    """OGC-99-12 and OGC-99-29 end at the comma after their number; nothing is guessed."""
    assert [entry.product_number for entry in LISTED.entries if entry.issued is None] == ["OGC-99-29", "OGC-99-12"]


def test_stray_repeats_and_later_numbers_are_counted_not_read():
    """Nine lines repeat a report under links that are not its files, and eight state GAO's later ``GAO-`` numbers."""
    assert (LISTED.strays, LISTED.later_numbered) == (9, 8)
    assert b"og00041.htm~" in INDEX_BYTES and b'"#d01200r2.htm#"' in INDEX_BYTES and b"GAO-01-193r" in INDEX_BYTES
    by_number = {entry.product_number: entry for entry in LISTED.entries}
    # The stray OGC-00-41 lines state the letter's B-number, before the title too; the report keeps neither.
    assert by_number["OGC-00-41"].title == (
        "Securities and Exchange Commission: Privacy of Consumer Financial Information (Regulation S-P)"
    )
    assert not any(entry.product_number.startswith("GAO-") for entry in LISTED.entries)


def test_a_title_keeps_the_comma_gao_typed():
    assert {entry.title for entry in LISTED.entries} >= {"Federal Communications Commission: Non-Voice,"}


@pytest.mark.parametrize(
    ("old", "new", "refusal"),
    [
        (b"OGC-96-9,", b"OGC-96-8,", "states OGC-96-8 for OGC-96-9's files"),
        (b"OGC-96-9,", b"GAO-01-9R,", "states GAO-01-9R for OGC-96-9's files"),
        (b'"og96009.pdf"', b'"og96010.pdf"', "not one report's HTML and PDF"),
        (b'"og96009.pdf"', b'"og96009.htm"', "not one report's HTML and PDF"),
        (b'"og96009.pdf"', b'"majrule7.htm"', "not one report's HTML and PDF"),
        (b", OGC-96-9, April 26, 1996", b"", "not two links and 'Title, number, date'"),
        (b"April 26, 1996", b"April 31, 1996", "no calendar day"),
        (b'<a href="og96009.pdf">', b"<b>", "not two links and 'Title, number, date'"),
    ],
)
def test_a_line_the_rules_do_not_cover_refuses(old, new, refusal):
    """OGC-96-9's line with a number its files do not spell, a mismatched pair, or another shape."""
    with pytest.raises(GaoListingSourceError, match=refusal):
        parse_old_index(changed(b'"og96009.htm"', old, new))


def test_one_reports_files_listed_twice_refuse():
    twice = INDEX_BYTES.replace(line(b'"og96009.htm"'), line(b'"og96009.htm"') * 2)
    with pytest.raises(GaoListingSourceError, match="lists OGC-96-9's files twice"):
        parse_old_index(twice)


def test_a_page_listing_no_report_refuses():
    with pytest.raises(GaoListingSourceError, match="lists no report"):
        parse_old_index(INDEX_BYTES.replace(b"<li>", b"<p>"))


@pytest.mark.parametrize(
    ("marker", "old", "new"),
    [
        (b'"og015.htm"', b"October 16, 2000", b"October 17, 2000"),
        (b'"og015.htm"', b"OGC-01-5,", b"OGC-01-6,"),
        (b'"og015.htm"', b"Fair Market Rents:", b"Unfair Market Rents:"),
        (b'"og0041.htm"', b"Privacy of Consumer", b"Secrecy of Consumer"),
        (b'"og0041.htm"', b"July 12, 2000", b"July 13, 2000"),
    ],
)
def test_a_stray_line_that_repeats_no_listed_report_refuses(marker, old, new):
    """A stray is passed over only as a repeat: the same date, a title the report's begins with, and its number."""
    with pytest.raises(GaoListingSourceError, match="repeats no listed report"):
        parse_old_index(changed(marker, old, new))


def test_a_stray_may_cut_the_title_it_repeats():
    """``#d01200r2.htm#`` repeats OGC-01-13 with its title cut at "Health Care Financing Admin"."""
    assert b"Health Care Financing Admin, OGC-01-13" in line(b'"#d01200r2.htm#"')


def test_the_scope_is_the_pinned_capture_and_refuses_any_other_bytes():
    """A capture does not change: the Archive answering other bytes at its address is another document."""
    assert (INDEX.key, INDEX.page_url(0)) == (SCOPE_KEY, INDEX_URL) and "20001215164700id_" in INDEX_URL
    page = INDEX.parse_page(INDEX_BYTES, page_index=0, max_bytes=MIB)
    assert page == LISTED
    with pytest.raises(GaoListingSourceError, match=f"not the capture of 2000-12-15: its digest is not {INDEX_SHA256}"):
        INDEX.parse_page(INDEX_BYTES + b"\n", page_index=0, max_bytes=MIB)
    with pytest.raises(GaoListingSourceError, match="is one page"):
        INDEX.parse_page(INDEX_BYTES, page_index=1, max_bytes=MIB)


def test_a_reports_page_states_its_number_heading_and_day():
    """The page's own number, GAO's heading for it now (the index typed "FY 1966"), and the day its block states."""
    scope = GaoOldReport("ogc-96-9")
    assert (scope.key, scope.page_url(0)) == ("ogc-96-9", "https://www.gao.gov/products/ogc-96-9")
    page = scope.parse_page(PAGE, page_index=0, max_bytes=MIB)
    (heading,) = page.entries
    assert (page.page_index, page.last_page_index) == (0, 0)
    assert (heading.product_id, heading.product_number, heading.published_date) == (
        "ogc-96-9",
        "OGC-96-9",
        "1996-04-26",
    )
    assert heading.title == "NRC Revision of Fee Schedules to Recover FY 1996 Appropriated Funds"
    assert scope.parse_page(REDUCED, page_index=0, max_bytes=MIB) == page


@pytest.mark.parametrize(
    ("product_id", "old", "new", "refusal"),
    [
        ("ogc-96-11", b"", b"", "canonical link is not https://www.gao.gov/products/ogc-96-11"),
        ("ogc-96-9", b"<strong>OGC-96-9</strong>", b"<strong>OGC-96</strong>", "states OGC-96, not OGC-96-9"),
        ("ogc-96-9", b"<strong>OGC-96-9</strong>", b"<strong>B-271810</strong>", "as its number"),
        ("ogc-96-9", b"<strong>OGC-96-9</strong>", b"OGC-96-9", "as its number"),
        ("ogc-96-9", b'<h1 class="split-headings">', b'<h2 class="split-headings">', "exactly one nonempty heading"),
    ],
)
def test_a_page_that_is_not_the_reports_own_refuses(product_id, old, new, refusal):
    """Another report's page, a number that is not the page's own, no heading: none is this report's page."""
    assert not old or PAGE.count(old) == 1
    with pytest.raises(ValueError, match=refusal):
        GaoOldReport(product_id).parse_page(PAGE.replace(old, new) if old else PAGE, page_index=0, max_bytes=MIB)


def test_an_empty_page_refuses():
    with pytest.raises(GaoListingSourceError, match="is empty"):
        GaoOldReport("ogc-96-9").parse_page(b"", page_index=0, max_bytes=MIB)


@pytest.mark.parametrize("key", ["gao-01-193r", "ogc-96-09", "OGC-96-9", "2026-08", "ogc-96-9/../x"])
def test_a_scope_that_is_no_ogc_reports_page_refuses(key):
    with pytest.raises(GaoListingSourceError, match="nor an OGC report's page"):
        GaoOldReport(key)


def test_the_index_is_fetched_keyless_once_and_never_again(tmp_path):
    """One request to the capture's address; a second run finds it retained and asks for nothing."""
    calls: list[str] = []
    for _ in range(2):
        assert (
            walk_old_index(
                store=tmp_path / "store", receipts=tmp_path / "receipts.jsonl", transport=archive(calls=calls)
            )
            == 0
        )
    assert calls == [INDEX_URL]
    rows = [json.loads(row) for row in (tmp_path / "receipts.jsonl").read_text().splitlines()]
    (page,) = [row for row in rows if row["kind"] == "page"]
    assert (page["scope"], page["entries"], page["sha256"], page["zyte_request_id"]) == (
        SCOPE_KEY,
        277,
        INDEX_SHA256,
        None,
    )
    run = read(tmp_path)
    assert not run.complete and run.reports == () and len(run.entries) == 277 and len(run.missing) == 277


@pytest.mark.parametrize(
    "transport",
    [
        archive(INDEX_BYTES.replace(b"Fri Dec 15", b"Sat Dec 16")),
        archive(b"", status=302, location="https://web.archive.org/web/20010208144131id_/x"),
    ],
    ids=["other-bytes", "redirect-to-the-nearest-capture"],
)
def test_another_capture_at_the_indexs_address_is_not_retained(tmp_path, transport):
    """Other bytes, or the Archive's redirect to its nearest capture, stop the walk with the failure recorded."""
    assert walk_old_index(store=tmp_path / "store", receipts=tmp_path / "receipts.jsonl", transport=transport) == 1
    rows = [json.loads(row) for row in (tmp_path / "receipts.jsonl").read_text().splitlines()]
    assert [row["kind"] for row in rows] == ["started", "failed", "stopped"]
    assert read(tmp_path).entries == ()


def test_a_walk_retains_every_page_and_reads_back_reports_titled_and_dated_by_their_pages(walked):
    pages = [row for row in walked.rows if row["kind"] == "page"]
    assert len(pages) == 278 and walked.rows[-1]["kind"] == "complete"
    assert {row["proxied_client"] for row in pages[1:]} == {"zyte"} and pages[0]["proxied_client"] is None
    run = walked.run
    assert run.complete and run.missing == () and len(run.pages) == 278 and len(run.reports) == 277
    assert run.pages[0].capture.requested_url == INDEX_URL and run.pages[0].capture.sha256 == INDEX_SHA256
    assert [page.capture.requested_url for page in run.pages[1:]] == [
        gao_product_url(report.product_id) for report in run.reports
    ]
    assert [report.product_id for report in run.reports] == [entry.product_id for entry in run.entries]
    assert run.reports[1] == GaoMajorRuleReport(
        "ogc-01-12",
        "OGC-01-12",
        "NRC Revision of Fee Schedules to Recover FY 1996 Appropriated Funds",
        "1996-04-26",
        (0,),
        SCOPE_KEY,
    )
    assert {report.kind for report in run.reports} == {REPORT} and {report.scope for report in run.reports} == {
        SCOPE_KEY
    }


def test_a_walk_stopped_at_its_budget_reads_nothing_and_resumes_without_asking_twice(walked):
    unfinished = walked.unfinished
    assert not unfinished.complete and unfinished.pages == () and unfinished.reports == ()
    assert len(unfinished.entries) == 277 and len(unfinished.missing) == 274 and unfinished.missing[0] == "OGC-01-10"
    assert len(walked.calls) == len(set(walked.calls)) == 277


def test_the_indexs_date_stands_only_where_the_page_states_no_day(walked):
    """Every captured page states its day; the fixture's OGC-01-13 states none and takes the index's date."""
    first, second = walked.run.reports[:2]
    assert (first.product_id, first.published) == ("ogc-01-13", "2000-11-16") and second.published == "1996-04-26"


def test_a_failed_page_leaves_the_run_unfinished_until_it_is_retried(tmp_path):
    assert walk_old_index(store=tmp_path / "store", receipts=tmp_path / "receipts.jsonl", transport=archive()) == 0
    failing = gao_product_url("ogc-01-13")
    code, rows = walk_pages(tmp_path, FakeZyte(site(), fail={failing}))
    assert code == 1 and [row["kind"] for row in rows].count("failed") == 1
    assert read(tmp_path).missing[:1] == ("OGC-01-13",)


def test_a_retained_page_the_index_does_not_list_refuses(tmp_path, walked):
    """OGC-96-10 is no major-rule report by the index's word; a walk holding its page is not this index's walk."""
    unlisted = as_report("ogc-96-10")
    stored = LocalBlobWriter(walked.root / "store").put([unlisted], max_bytes=MIB)
    row = dict(next(row for row in walked.rows if row.get("scope") == "ogc-96-9"))
    row.update(
        scope="ogc-96-10",
        request_url=gao_product_url("ogc-96-10"),
        resolved_url=gao_product_url("ogc-96-10"),
        bytes=len(unlisted),
        sha256="sha256:" + hashlib.sha256(unlisted).hexdigest(),
        blob_path=stored.object_key,
    )
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text((walked.root / "receipts.jsonl").read_text() + json.dumps(row) + "\n")
    with pytest.raises(GaoListingSourceError, match="retains pages the index does not list"):
        read_old_index_run(receipts, walked.root / "store")


def test_receipts_of_another_scope_refuse(tmp_path, walked):
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text((walked.root / "receipts.jsonl").read_text().replace('"ogc-96-9"', '"2026-08"'))
    with pytest.raises(GaoListingSourceError, match="nor an OGC report's page"):
        read_old_index_run(receipts, walked.root / "store")


def test_the_reports_join_the_merge_as_major_rule_reports_under_the_indexs_scope(walked):
    added = {product.product_id: product for product in merge_with_month_in_review([], walked.run.reports)}
    assert len(added) == 277
    product = added["ogc-96-9"]
    assert (product.product_number, product.label, product.published, product.released, product.topics) == (
        "OGC-96-9",
        MAJOR_RULE_REPORT,
        "1996-04-26",
        None,
        (),
    )
    assert product.scopes == (SCOPE_KEY,) and product.title.startswith("Federal Agency Major Rule Report: NRC Revision")


def test_a_report_both_listings_state_is_one_row_the_first_listings_with_both_scopes():
    """OGC-99-12 is on "Reports on Major Rules" and in the old index: one product, the listing's, both scopes."""
    listed = GaoMajorRuleReport("ogc-99-12", "OGC-99-12", "IRS, PWBA, HCFA: Group Health Plans", "1998-12-08", (364,))
    indexed = GaoMajorRuleReport("ogc-99-12", "OGC-99-12", "The page's heading", "1998-12-09", (0,), SCOPE_KEY)
    only = GaoMajorRuleReport("ogc-96-9", "OGC-96-9", "NRC: Revision of Fee Schedules", "1996-04-26", (0,), SCOPE_KEY)
    both, early = merge_with_month_in_review([], [listed, indexed, only])
    assert (both.heading, both.published, both.scopes) == (
        "IRS, PWBA, HCFA: Group Health Plans",
        "1998-12-08",
        (LISTING_SCOPE_KEY, SCOPE_KEY),
    )
    assert early.scopes == (SCOPE_KEY,) and listed.scope == LISTING_SCOPE_KEY
    renumbered = GaoMajorRuleReport("ogc-99-12", "OGC-99-12R", "The page's heading", "1998-12-08", (0,), SCOPE_KEY)
    with pytest.raises(GaoListingSourceError, match="number ogc-99-12 OGC-99-12 and OGC-99-12R"):
        merge_with_month_in_review([], [listed, renumbered])


def test_the_polite_defaults_are_one_worker_and_the_sites_crawl_delay():
    args = parser().parse_args(["walk", "--store", "s", "--receipts", "r", "--max-zyte-requests", "1"])
    assert (args.delay_seconds, args.concurrency, args.max_consecutive_failures) == (420, 1, 1)


def test_the_command_reads_a_walk_and_walks_the_index_before_it_needs_a_token(tmp_path, walked, monkeypatch, capsys):
    root = walked.root
    output = tmp_path / "reports.jsonl"
    assert (
        main(
            [
                "read",
                "--store",
                str(root / "store"),
                "--receipts",
                str(root / "receipts.jsonl"),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    rows = [json.loads(row) for row in output.read_text().splitlines()]
    assert len(rows) == 277 and {row["kind"] for row in rows} == {REPORT} and rows[-1]["product_number"] == "OGC-96-9"
    assert json.loads(capsys.readouterr().err) == {
        "pages": 278,
        "listed": 277,
        "reports": 277,
        "missing": 0,
        "complete": True,
    }
    monkeypatch.delenv("ZYTE_TOKEN", raising=False)
    calls: list[str] = []
    args = ["walk", "--store", str(tmp_path / "s"), "--receipts", str(tmp_path / "r"), "--max-zyte-requests", "1"]
    assert main(args, archive=archive(calls=calls)) == 1 and "ZYTE_TOKEN" in capsys.readouterr().err
    assert calls == [INDEX_URL] and len(read_old_index_run(tmp_path / "r", tmp_path / "s").entries) == 277
