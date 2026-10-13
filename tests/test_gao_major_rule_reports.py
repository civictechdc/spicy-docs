"""GAO's Congressional Review Act "Reports on Major Rules" listing is read, walked, re-read and merged once.

Pins the retained pages' teasers and "Load More" pager; refusals for a page that is not the one asked for, lies past
the end, or disagrees with the walk; the number rule for what a listed page is; one row per report beside the Month
in Review, with its precedence; and a resumable walk through the real Zyte transport over a fake provider.
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from spicy_docs.sources.gao.listing import GaoListingMovedError, GaoListingSourceError, walk_listing
from spicy_docs.sources.gao.major_rule_reports import (
    B_NUMBERED,
    LISTING,
    LISTING_URL,
    OTHER,
    REPORT,
    SCOPE_KEY,
    GaoMajorRulePage,
    GaoMajorRuleReport,
    collect_major_rule_reports,
    main,
    merge_with_month_in_review,
    parse_major_rule_page,
    parser,
    read_major_rule_run,
)
from spicy_docs.sources.gao.month_in_review import (
    MAJOR_RULE_REPORT,
    GaoListedProduct,
    GaoListingAcquirer,
    GaoListingBudget,
)
from spicy_docs.transport.zyte import ZyteBudget, ZyteTransport
from tests.test_gao_month_in_review import Clock, FakeZyte

FIXTURES = Path(__file__).parent / "fixtures" / "listings" / "gao-major-rules"
PAGES = {index: (FIXTURES / f"page-{index}.html").read_bytes() for index in (0, 1, 276, 362, 363, 364, 440)}


def page(index: int, *, body: bytes | None = None, **expected) -> GaoMajorRulePage:
    return parse_major_rule_page(PAGES[index] if body is None else body, page_index=index, **expected)


def as_page(body: bytes, captured: int, index: int) -> bytes:
    """A captured page served as page ``index``: only its search form's action and "Load More" link change."""

    def action(at):
        return f'reports-on-major-rules{f"?page=%2C{at}" if at else ""}" method="post"'.encode()

    def more(at):
        return f'href="?page=%2C{at}"'.encode()

    assert action(captured) in body
    return body.replace(action(captured), action(index)).replace(more(captured + 1), more(index + 1))


def tail_site() -> dict[str, bytes]:
    """The listing's last three pages, 362-364, as a whole listing of three pages."""
    return {
        LISTING.page_url(index): as_page(PAGES[captured], captured, index)
        for index, captured in enumerate((362, 363, 364))
    }


def walk(tmp_path, zyte: FakeZyte, *, requests: int = 10) -> tuple[int, list[dict]]:
    budget = ZyteBudget(requests)
    transport = ZyteTransport(zyte, max_bytes=4 * 1024 * 1024, timeout_seconds=30, budget=budget)
    clock = Clock()
    code = walk_listing(
        [LISTING],
        acquirers=lambda: GaoListingAcquirer(
            budget=GaoListingBudget(min_request_interval_seconds=0, timeout_seconds=30, max_last_page_index=999),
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
    return code, [json.loads(line) for line in (tmp_path / "receipts.jsonl").read_text().splitlines()]


def test_the_first_page_is_the_bare_url_and_later_pages_its_load_more_query():
    """Page N is the "Load More" link GAO prints, ``?page=%2CN``: the view's pager is element 1."""
    assert (
        LISTING.page_url(0)
        == LISTING_URL
        == "https://www.gao.gov/legal/congressional-review-act/reports-on-major-rules"
    )
    assert LISTING.page_url(364) == f"{LISTING_URL}?page=%2C364" and LISTING.key == SCOPE_KEY


def test_a_page_states_six_teasers_as_spelled_and_that_another_page_follows():
    """Each teaser's page, number, whole title and issue date; a "Load More" leaves the last page open."""
    first = page(0)
    assert first.last_page_index is None and len(first.entries) == 6
    teaser = first.entries[0]
    assert (teaser.product_id, teaser.product_number, teaser.link, teaser.published) == (
        "b-338659",
        "B-338659",
        "/products/b-338659",
        "2026-09-25",
    )
    assert teaser.title == (
        "Department of Transportation, Federal Aviation Administration: "
        "Requirements for Interference-Tolerant Radio Altimeter Systems"
    )
    assert page(1).entries[1].title.endswith("and Updates to the IRF Quality Reporting Program")


def test_gaos_issue_date_is_kept_as_printed():
    """B-338665's "Published: Aug 26, 2027" is GAO's own (the Month in Review says released 2026-08-27)."""
    assert page(1).entries[0].published == "2027-08-26"


def test_the_last_page_links_no_next_page_and_is_its_own_last():
    """Five teasers and no "Load More": the listing ends here, with GAO's older number forms."""
    last = page(364)
    assert last.last_page_index == 364
    assert [entry.product_number for entry in last.entries] == [
        "OGC-99-12",
        "GGD-98-102R",
        "AIMD-96-32R",
        "AIMD-96-31R",
        "GGD-95-116R",
    ]


def test_a_page_past_the_end_is_refused_not_read_as_the_end():
    """GAO answers 200 with no view past the last page; an empty page says nothing about where the listing ends."""
    with pytest.raises(GaoListingSourceError, match="lists no teaser"):
        page(440)


@pytest.mark.parametrize(("captured", "asked"), [(1, 2), (0, 1), (364, 0)])
def test_a_page_answering_another_query_refuses(captured, asked):
    """The search form echoes the query the page answered; a page for another index is not this page."""
    with pytest.raises(GaoListingSourceError, match=f"answers another query than page {asked}'s"):
        parse_major_rule_page(PAGES[captured], page_index=asked)


def test_a_load_more_link_to_any_page_but_the_next_refuses():
    body = PAGES[1].replace(b'href="?page=%2C2"', b'href="?page=%2C3"')
    with pytest.raises(GaoListingSourceError, match="does not link page 2 next"):
        page(1, body=body)


def test_a_teaser_linking_a_page_other_than_its_number_refuses():
    body = PAGES[364].replace(b'href="/products/ogc-99-12"', b'href="/products/ogc-99-13"')
    with pytest.raises(GaoListingSourceError, match="teaser 0 links a page other than its product number"):
        page(364, body=body)


def test_a_teaser_linking_off_the_product_pages_refuses():
    body = PAGES[364].replace(b'href="/products/ogc-99-12"', b'href="/legal/ogc-99-12"')
    with pytest.raises(GaoListingSourceError, match="does not link one product page"):
        page(364, body=body)


FIRST_TEASER = b'<article class="node node--type-product node--view-mode-teaser-title grid node node--type-product">'


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (FIRST_TEASER, b'<article class="node node--type-page">', "teaser that is not a product"),
        (
            b'<div class="field field--name-field-product-number',
            b'<div class="field--name-field-product-number x"></div><div class="field field--name-field-product-number',
            "repeats its number",
        ),
        (
            (
                b"<p>Department of Transportation, Federal Aviation Administration: Requirements for "
                b"Interference-Tolerant Radio Altimeter Systems</p>"
            ),
            b"<p> </p>",
            "teaser 0 lacks a title",
        ),
    ],
)
def test_a_teaser_gao_did_not_shape_as_a_product_teaser_refuses(old, new, message):
    assert PAGES[0].count(old) >= 1
    with pytest.raises(GaoListingSourceError, match=message):
        page(0, body=PAGES[0].replace(old, new, 1))


def test_gaos_newer_theme_prints_the_pages_own_node_as_an_article_which_is_no_teaser():
    """By 2026-10-04 GAO printed the node wrapping the view as an ``article`` (a ``div`` on 2026-09-29)."""
    body = (FIXTURES / "page-0-2026-10-04.html").read_bytes()
    own = b'<article class="node node--type-page node--view-mode-full">'
    assert own in body and own not in PAGES[0]
    listed = parse_major_rule_page(body, page_index=0)
    assert listed.last_page_index is None
    assert [entry.product_number for entry in listed.entries][:2] == ["B-338762", "B-338659"]
    stray = body.replace(own, b'<article class="node node--type-product node--view-mode-full">', 1)
    with pytest.raises(GaoListingSourceError, match="outside the listing's view"):
        parse_major_rule_page(stray, page_index=0)


def test_a_pager_past_the_bound_refuses():
    """A "Load More" whose next page lies past ``max_last_page_index`` is refused rather than walked."""
    with pytest.raises(GaoListingSourceError, match="runs past page index 1"):
        page(1, max_last_page_index=1)
    assert page(364, max_last_page_index=364).last_page_index == 364


def test_a_page_cut_off_mid_teaser_refuses_as_incomplete():
    cut = PAGES[0][: PAGES[0].index(b"<article") + 400]
    with pytest.raises(GaoListingSourceError, match="markup is incomplete"):
        page(0, body=cut)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (b"<title>Reports on Major Rules | U.S. GAO</title>", b"<title>Search | U.S. GAO</title>", "is not titled"),
        (
            b'rel="canonical" href="https://www.gao.gov/legal/',
            b'rel="canonical" href="https://www.gao.gov/x/',
            "canonical",
        ),
    ],
)
def test_a_page_that_is_not_the_listing_refuses(old, new, message):
    assert old in PAGES[0]
    with pytest.raises(GaoListingSourceError, match=message):
        page(0, body=PAGES[0].replace(old, new))


def test_a_page_that_disagrees_with_the_walk_means_the_listing_moved():
    """Six teasers before the last page, and on re-read, a "Load More" exactly where the walk found one."""
    with pytest.raises(GaoListingMovedError, match="holds 6 teasers where the first page held 5"):
        page(0, expected_page_size=5)
    with pytest.raises(GaoListingMovedError, match="364 ends without a next page, where the walk ended at 365"):
        page(364, expected_last_page_index=365)
    with pytest.raises(GaoListingMovedError, match="363 links a next page, where the walk ended at 363"):
        page(363, expected_last_page_index=363)
    assert page(364, expected_last_page_index=364, expected_page_size=6).last_page_index == 364


def test_the_number_decides_what_a_listed_page_is():
    """GAO- and OGC- numbers are reports; a B-number waits on the Month in Review's label; any other is kept apart."""
    reports, _ = collect_major_rule_reports(page(index) for index in (362, 363, 364))
    kinds = {report.product_number: report.kind for report in reports}
    assert kinds["GAO-01-200R"] == kinds["OGC-99-12"] == REPORT
    assert kinds["B-286338"] == B_NUMBERED
    assert kinds["AIMD-00-159R"] == kinds["GGD-98-102R"] == OTHER
    assert GaoMajorRuleReport("p00459", None, "Untitled", None, (0,)).kind == OTHER


def shifted(pages: list[GaoMajorRulePage]) -> list[GaoMajorRulePage]:
    """The second page as read after one new report entered at the top: page 0's last teaser, read again first."""
    first, second = pages
    return [first, GaoMajorRulePage(second.page_index, None, (first.entries[-1], *second.entries[:-1]))]


def test_a_teaser_read_again_after_the_listing_shifted_is_one_report_and_a_repeat():
    reports, repeats = collect_major_rule_reports(shifted([page(0), page(1)]))
    assert repeats == 1 and len(reports) == 11
    assert next(report for report in reports if report.product_id == "b-338672").pages == (0, 1)


def test_one_page_listed_with_differing_fields_refuses():
    first, second = shifted([page(0), page(1)])
    changed = GaoMajorRulePage(1, None, (replace(second.entries[0], published="2026-09-01"), *second.entries[1:]))
    with pytest.raises(GaoListingSourceError, match="B-338672 with differing fields"):
        collect_major_rule_reports([first, changed])


def test_a_suffixed_twin_page_with_the_same_fields_is_one_report():
    last = page(364)
    twin = replace(last.entries[0], product_id="ogc-99-12-0", link="/products/ogc-99-12-0")
    reports, repeats = collect_major_rule_reports([last, GaoMajorRulePage(365, 365, (twin,))])
    assert [report.product_id for report in reports].count("ogc-99-12") == 1 and repeats == 0
    assert "ogc-99-12-0" not in {report.product_id for report in reports}


#: As the Month in Review walk of 2026-09-28 read them: GAO-09-313R's heading cut, GAO-09-298R's whole.
CUT = (
    "Department of Energy: Energy Conservation Program for Commercial and Industrial Equipment: Energy Conservation "
    "Standards for Commercial Ice-Cream Freezers; Self-Contained Commercial Refrigerators, Com..."
)
WHOLE = (
    "Department of Transportation, Federal Aviation Administration: Washington, DC Metropolitan Area Special Flight "
    "Rules Area"
)


def listed(product_id: str, number: str, heading: str, released: str) -> GaoListedProduct:
    return GaoListedProduct(product_id, number, MAJOR_RULE_REPORT, heading, None, released, ("Other",), ("2009",))


def boundary_reports() -> tuple[GaoMajorRuleReport, ...]:
    return collect_major_rule_reports([page(276), page(364), page(362)])[0]


def test_a_report_both_listings_state_is_one_row_the_month_in_reviews_first():
    """The Month in Review's row wins; this listing adds the heading it cut and the issue date it lacks."""
    month = [
        listed("gao-09-313r", "GAO-09-313R", CUT, "2009-01-26"),
        listed("gao-09-298r", "GAO-09-298R", WHOLE, "2009-01-08"),
    ]
    merged = {product.product_id: product for product in merge_with_month_in_review(month, boundary_reports())}
    assert list(merged).count("gao-09-313r") == 1
    whole = merged["gao-09-313r"]
    assert whole.heading.startswith(CUT.removesuffix("...")) and whole.heading.endswith(
        "Commercial Refrigerator-Freezers"
    )
    assert (whole.label, whole.released, whole.published, whole.topics) == (
        MAJOR_RULE_REPORT,
        "2009-01-26",
        "2009-01-26",
        ("Other",),
    )
    assert whole.scopes == ("2009", SCOPE_KEY) and merged["gao-09-298r"].heading == WHOLE


def test_a_heading_the_month_in_review_did_not_cut_stays_its_own():
    month = [listed("gao-09-298r", "GAO-09-298R", "A heading GAO spelled otherwise", "2009-01-08")]
    (product, *_) = merge_with_month_in_review(month, boundary_reports())
    assert product.heading == "A heading GAO spelled otherwise"


def test_a_report_only_this_listing_states_is_a_major_rule_product_when_its_number_says_so():
    """GAO-09-269R (2008) and OGC-99-12 (1998) join as major-rule reports; B-286338 does not join."""
    added = {product.product_id: product for product in merge_with_month_in_review([], boundary_reports())}
    assert added["ogc-99-12"] == GaoListedProduct(
        "ogc-99-12",
        "OGC-99-12",
        MAJOR_RULE_REPORT,
        "IRS, PWBA, HCFA: Group Health Plans and Health Insurance Issuers Under the Newborns' and Mothers' Health "
        "Protection Act",
        "1998-12-08",
        None,
        (),
        (SCOPE_KEY,),
    )
    assert "gao-09-269r" in added and added["gao-09-269r"].title.startswith("Federal Agency Major Rule Report: ")
    assert "b-286338" not in added


def test_a_numbered_other_page_is_an_ordinary_product_without_the_major_rule_label():
    """Owner ruling 2026-10-04: the AIMD- and GGD- pages of the listing's tail are GAO products, not major-rule reports."""
    added = {product.product_id: product for product in merge_with_month_in_review([], boundary_reports())}
    others = {product_id: product for product_id, product in added.items() if product.label != MAJOR_RULE_REPORT}
    assert set(others) == {report.product_id for report in boundary_reports() if report.kind == OTHER} and {
        "aimd-00-159r",
        "ggd-98-102r",
        "ggd-95-116r",
    } <= set(others)
    assert others["ggd-98-102r"] == GaoListedProduct(
        "ggd-98-102r",
        "GGD-98-102R",
        None,
        "Regulatory Reform: Major Rules Submitted for Congressional Review During the First 2 Years",
        "1998-04-24",
        None,
        (),
        (SCOPE_KEY,),
    )
    assert (
        others["ggd-98-102r"].title
        == "Regulatory Reform: Major Rules Submitted for Congressional Review During the First 2 Years"
    )


def test_a_page_with_no_number_stays_apart():
    unnumbered = GaoMajorRuleReport("p00459", None, "Untitled", "1999-01-01", (364,))
    assert unnumbered.kind == OTHER and merge_with_month_in_review([], [unnumbered]) == ()


def test_listings_numbering_one_page_differently_refuse():
    month = [listed("gao-09-313r", "GAO-09-313", CUT, "2009-01-26")]
    with pytest.raises(GaoListingSourceError, match="number gao-09-313r GAO-09-313 and GAO-09-313R"):
        merge_with_month_in_review(month, boundary_reports())


def test_a_walk_retains_every_page_reads_open_pages_until_the_last_and_reads_back_verified(tmp_path):
    zyte = FakeZyte(tail_site())
    code, rows = walk(tmp_path, zyte)
    pages = [row for row in rows if row["kind"] == "page"]
    assert code == 0 and zyte.calls == [LISTING.page_url(index) for index in range(3)]
    assert [row["last_page_index"] for row in pages] == [None, None, 2] and rows[-1]["kind"] == "complete"
    run = read_major_rule_run(tmp_path / "receipts.jsonl", tmp_path / "store")
    assert run.complete and len(run.pages) == 3 and len(run.reports) == 17 and run.repeats == 0
    assert [page.capture.sha256 for page in run.pages] == [row["sha256"] for row in pages]


def test_a_walk_stopped_at_its_budget_resumes_where_it_stopped_and_reads_nothing_until_finished(tmp_path):
    zyte = FakeZyte(tail_site())
    walk(tmp_path, zyte, requests=2)
    unfinished = read_major_rule_run(tmp_path / "receipts.jsonl", tmp_path / "store")
    assert not unfinished.complete and unfinished.pages == () and unfinished.reports == ()
    code, rows = walk(tmp_path, zyte, requests=2)
    assert (
        code == 0 and zyte.calls == [LISTING.page_url(index) for index in range(3)] and rows[-1]["kind"] == "complete"
    )
    assert read_major_rule_run(tmp_path / "receipts.jsonl", tmp_path / "store").complete


def test_a_failed_page_stops_the_walk_and_is_retried_on_resume(tmp_path):
    site = tail_site()
    code, rows = walk(tmp_path, FakeZyte(site, fail={LISTING.page_url(1)}))
    assert code == 1 and rows[-1]["kind"] == "stopped" and [row["kind"] for row in rows].count("failed") == 1
    zyte = FakeZyte(site)
    code, rows = walk(tmp_path, zyte)
    assert code == 0 and zyte.calls == [LISTING.page_url(1), LISTING.page_url(2)]


def test_a_page_past_the_end_stops_the_walk_named(tmp_path):
    """A listing that shrank under the walk leaves a page with no view: a named failure, never a finished walk."""
    site = tail_site()
    site[LISTING.page_url(2)] = as_page(PAGES[440], 440, 2)
    code, rows = walk(tmp_path, FakeZyte(site))
    assert code == 1 and rows[-2]["kind"] == "failed" and "lists no teaser" in rows[-2]["error"]
    assert not read_major_rule_run(tmp_path / "receipts.jsonl", tmp_path / "store").complete


def test_receipts_of_another_scope_refuse(tmp_path):
    walk(tmp_path, FakeZyte(tail_site()))
    receipts = tmp_path / "receipts.jsonl"
    receipts.write_text(receipts.read_text().replace(f'"{SCOPE_KEY}"', '"2026-08"'))
    with pytest.raises(GaoListingSourceError, match="not the major-rule listing's"):
        read_major_rule_run(receipts, tmp_path / "store")


def test_the_polite_defaults_are_one_worker_and_the_sites_crawl_delay():
    args = parser().parse_args(["walk", "--store", "s", "--receipts", "r", "--max-zyte-requests", "1"])
    assert (args.delay_seconds, args.concurrency, args.max_consecutive_failures) == (420, 1, 1)


def test_the_command_reads_a_walk_and_refuses_a_walk_without_a_token(tmp_path, monkeypatch, capsys):
    walk(tmp_path, FakeZyte(tail_site()))
    output = tmp_path / "reports.jsonl"
    assert (
        main(
            [
                "read",
                "--store",
                str(tmp_path / "store"),
                "--receipts",
                str(tmp_path / "receipts.jsonl"),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    rows = [json.loads(line) for line in output.read_text().splitlines()]
    assert {row["kind"] for row in rows} == {REPORT, B_NUMBERED, OTHER} and len(rows) == 17
    summary = json.loads(capsys.readouterr().err)
    assert (summary["pages"], summary["report"], summary["complete"]) == (3, 4, True)
    monkeypatch.delenv("ZYTE_TOKEN", raising=False)
    args = ["walk", "--store", str(tmp_path / "s"), "--receipts", str(tmp_path / "r"), "--max-zyte-requests", "1"]
    assert main(args) == 1 and "ZYTE_TOKEN" in capsys.readouterr().err
