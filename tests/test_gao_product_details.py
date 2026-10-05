"""A product page's recommendation and matter counts, page count, topics and subject terms, read from retained pages.

Fixtures are GAO's own pages from the 2026-10-04 capture (``tests/fixtures/gao_product_pages/README.md``): one whole,
the rest cut to the blocks the reader reads. Refusals are mutations of those bytes; the pager is GAO's own, lifted
from its Month in Review listing (``tests/fixtures/listings/gao-month-in-review/``).
"""

import hashlib
import re
from pathlib import Path

import httpx
import pytest

from spicy_docs.sources.gao.native import gao_product_url
from spicy_docs.sources.gao.product_details import (
    PRODUCT_PAGE_DETAILS_RULE,
    GaoProductDetails,
    GaoProductDetailsError,
    GaoProductPageAcquirer,
    GaoProductPageBudget,
    GaoProductPageUnavailableError,
    read_product_details,
)

FIXTURES = Path(__file__).parent / "fixtures/gao_product_pages"
LISTING = Path(__file__).parent / "fixtures/listings/gao-month-in-review/2026-08-page-0.html"
RECOMMENDATIONS = b'<section class="view--recommendations--block-1">'
MATTERS = b'<section class="view--recommendations--block-3">'


def page(product_id: str) -> bytes:
    return (FIXTURES / f"{product_id}.html").read_bytes()


def mutate(product_id: str, old: bytes, new: bytes, count: int = 1) -> bytes:
    body = page(product_id)
    assert body.count(old) >= 1, old
    return body.replace(old, new, count)


@pytest.mark.parametrize(
    ("product_id", "recommendations", "matters", "agencies", "pages", "topics", "terms"),
    [
        # The whole page: six recommendations to two agencies, one matter (GAO prints its row visually-hidden), and
        # the Full Report's 62 pages beside an online report, a highlights page and an accessible PDF.
        ("gao-26-107711", 6, 1, ("Internal Revenue Service", "Department of Energy"), 62, ("Energy",), 10),
        # 2010: unnumbered rows, three agencies, five matters; "Highlights" and "Accessible Text" beside the report.
        (
            "gao-10-126",
            3,
            5,
            ("Department of Agriculture", "Department of Housing and Urban Development", "Department of Defense"),
            91,
            ("Homeland Security",),
            19,
        ),
        # The R package's largest matter count; no recommendations, so no agency.
        ("ggd-91-26", 0, 35, None, 200, ("Justice and Law Enforcement",), 10),
        # Issued after the package's copy (2026-10-01): what the reader exists to fill.
        (
            "gao-26-107729",
            4,
            0,
            ("General Services Administration", "Department of Health and Human Services", "Department of Agriculture"),
            46,
            ("Health Care",),
            10,
        ),
        ("gao-27-108012", 0, 4, None, 64, ("Economic Development",), 10),
        # The Accessible PDF runs 114 pages; the Full Report's 92 is the count.
        ("gao-16-75sp-0", 0, 0, None, 92, ("Retirement Security",), 10),
        # The package states no page count; the page does.
        ("gao-20-381", 0, 0, None, 65, ("Homeland Security",), 10),
        # 1996: no full-reports group at all, so no page count (the package's 60 came from elsewhere).
        ("rced-96-156", 0, 0, None, None, ("Transportation",), 10),
        # A major-rule report: no Topics block, so neither list is stated.
        ("b-338665", 0, 0, None, 4, None, None),
    ],
)
def test_each_retained_page_states_its_details(product_id, recommendations, matters, agencies, pages, topics, terms):
    details = read_product_details(page(product_id), product_id=product_id)
    assert details == GaoProductDetails(
        product_id, recommendations, matters, agencies, pages, topics, details.subject_terms
    )
    assert details.subject_terms is None if terms is None else len(details.subject_terms) == terms


def test_subject_terms_keep_gao_order_and_spelling():
    assert read_product_details(page("gao-26-107711"), product_id="gao-26-107711").subject_terms == (
        "Carbon dioxide",
        "Construction",
        "Emissions",
        "Tax credit",
        "Tax expenditures",
        "Taxpayers",
        "Tax returns",
        "Carbon",
        "Compliance oversight",
        "Individual retirement accounts",
    )


def test_an_agency_named_twice_is_listed_once_in_page_order():
    """gao-10-126's three recommendations name three agencies; repeating the first row adds none and counts four."""
    body = page("gao-10-126")
    start = body.index(b"<tbody>", body.index(b'<section class="view--recommendations--block-1">')) + len(b"<tbody>")
    end = body.index(b"</tr>", start) + len(b"</tr>")
    doubled = body[:start] + body[start:end] + body[start:end] + body[end:]
    details = read_product_details(doubled, product_id="gao-10-126")
    assert details.recommendation_count == 4
    assert details.agencies_affected == read_product_details(body, product_id="gao-10-126").agencies_affected


@pytest.mark.parametrize(
    ("product_id", "old", "new", "reason"),
    [
        ("gao-10-126", b"view--recommendations--block-3", b"view--recommendations--block-2", "unknown-view"),
        ("gao-10-126", b"<h2>Matter for Congressional Consideration</h2>", b"<h2>Matters</h2>", "changed-view"),
        ("gao-10-126", b'scope="col">Matter</th>', b'scope="col">Matter text</th>', "changed-view"),
        ("gao-26-107729", b'sort by Agency Affected">Agency Affected<', b'sort by Agency">Agency<', "changed-view"),
        ("gao-26-107729", b"</table>", b'</table><nav class="pager"></nav>', "paged"),
        ("gao-26-107729", b"</table>", b"</table><table></table>", "changed-view"),
        ("gao-26-107729", b"(46 pages)", b"(forty-six pages)", "unreadable-page-count"),
        ("gao-26-107729", b"(46 pages)", b"(0 pages)", "unreadable-page-count"),
        ("gao-16-75sp-0", b">Accessible PDF<", b">Full Report<", "conflicting-page-count"),
        ("gao-20-381", b"<span>Homeland security</span>", b"<span>Homeland<span>security</span></span>", "nested-text"),
        (
            "rced-96-156",
            b"https://www.gao.gov/products/rced-96-156",
            b"https://www.gao.gov/products/rced-96-157",
            "not-this-page",
        ),
    ],
)
def test_a_page_this_reader_cannot_read_refuses_with_its_reason(product_id, old, new, reason):
    with pytest.raises(GaoProductDetailsError) as raised:
        read_product_details(mutate(product_id, old, new), product_id=product_id)
    assert raised.value.reason == reason


def doubled(body: bytes, marker: bytes, tag: bytes) -> bytes:
    """``body`` with the element that opens at ``marker`` printed twice, its end found by counting its own tags."""
    start, depth = body.index(marker), 0
    for match in re.finditer(rb"<(/?)" + tag + rb"[\s>]", body[body.index(marker) :]):
        depth += -1 if match[1] else 1
        if depth == 0:
            end = body.index(b">", start + match.start()) + 1
            return body[:end] + body[start:end] + body[end:]
    raise AssertionError("unclosed element")


@pytest.mark.parametrize(
    ("product_id", "marker", "tag", "reason"),
    [
        ("gao-10-126", b'<section class="view--recommendations--block-1">', b"section", "repeated-view"),
        (
            "gao-20-381",
            b'<div class="views-element-container block block-views block-views-blockproducts-block-8"',
            b"div",
            "repeated-block",
        ),
        ("gao-20-381", b'<section  class="js-endpoint-full-report full-reports-group">', b"section", "repeated-block"),
    ],
)
def test_a_block_printed_twice_refuses(product_id, marker, tag, reason):
    with pytest.raises(GaoProductDetailsError) as raised:
        read_product_details(doubled(page(product_id), marker, tag), product_id=product_id)
    assert raised.value.reason == reason


def test_an_unfinished_block_refuses():
    body = page("gao-27-108012")
    with pytest.raises(GaoProductDetailsError) as raised:
        read_product_details(body[: body.index(b"</tbody>")], product_id="gao-27-108012")
    assert raised.value.reason == "incomplete"


def test_a_page_past_its_byte_bound_refuses():
    with pytest.raises(GaoProductDetailsError):
        read_product_details(page("b-338665"), product_id="b-338665", max_bytes=100)


def refusal(body: bytes, product_id: str) -> str:
    with pytest.raises(GaoProductDetailsError) as raised:
        read_product_details(body, product_id=product_id)
    return raised.value.reason


def rewrapped(body: bytes, opening: bytes, tag: bytes) -> bytes:
    """``body`` with the section that ``opening`` opens printed as a ``tag`` element instead, its class kept."""
    start = body.index(opening)
    end = body.index(b"</section>", start)
    inside = body[start + len(opening) : end]
    return body[:start] + opening.replace(b"<section", b"<" + tag) + inside + b"</" + tag + b">" + body[end + 10 :]


def emptied(body: bytes, opening: bytes) -> bytes:
    """``body`` with every row of the view that ``opening`` opens removed, its heading and columns left."""
    start = body.index(b"<tbody>", body.index(opening)) + len(b"<tbody>")
    return body[:start] + body[body.index(b"</tbody>", start) :]


def test_the_rule_is_the_one_that_refuses_what_rule_1_read_as_none():
    assert PRODUCT_PAGE_DETAILS_RULE == "gao-product-page-details/2"


@pytest.mark.parametrize(
    ("product_id", "altered"),
    [
        # Rule /1 read each of these as 0 recommendations (or 0 matters): the view is there, out of the reader's sight.
        ("gao-26-107729", lambda body: rewrapped(body, RECOMMENDATIONS, b"div")),
        ("gao-26-107729", lambda body: body.replace(RECOMMENDATIONS, b'<section class="recommendations--block-1">')),
        ("gao-27-108012", lambda body: rewrapped(body, MATTERS, b"article")),
        ("gao-10-126", lambda body: body.replace(MATTERS, b'<section class="matters--block-3">')),
        # The heading in another heading element, where a theme also moved it.
        (
            "gao-26-107729",
            lambda body: (
                rewrapped(body, RECOMMENDATIONS, b"div")
                .replace(b"<h2>Recommendations for", b"<h3>Recommendations for")
                .replace(b"Executive Action</h2>", b"Executive Action</h3>")
            ),
        ),
        # A view that prints its heading and columns over no row at all.
        ("gao-26-107729", lambda body: emptied(body, RECOMMENDATIONS)),
        ("gao-27-108012", lambda body: emptied(body, MATTERS)),
        # The heading printed a second time, outside the view read.
        (
            "gao-26-107729",
            lambda body: body.replace(
                b"</body>", b"<h2>Recommendations for Executive Action</h2><table></table></body>"
            ),
        ),
    ],
    ids=[
        "recommendations-in-a-div",
        "recommendations-class-renamed",
        "matters-in-an-article",
        "matters-class-renamed",
        "heading-as-h3",
        "recommendations-without-rows",
        "matters-without-rows",
        "heading-twice",
    ],
)
def test_a_view_heading_with_no_row_read_under_it_refuses(product_id, altered):
    """A 0 is a value a host writes. A page that prints neither heading states none (b-338665, rced-96-156 above)."""
    body = altered(page(product_id))
    assert body != page(product_id)
    assert refusal(body, product_id) == "unread-section"


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        # Rule /1 read no page count: the Full Report heading and its 46 pages are there, under another class.
        (b"js-endpoint-full-report full-reports-group", b"js-endpoint-full-report reports", "unread-section"),
        # Rule /1 read no topic and no subject term.
        (b"block-views block-views-blockproducts-block-8", b"block-views block-topics", "unread-section"),
        # Rule /1 read four recommendations and no agency: each row's Agency cell under another class.
        (
            b'headers="view-name-table-column-1486476" class="views-field views-field-name"',
            b'headers="view-name-table-column-1486476" class="views-field views-field-agency"',
            "changed-view",
        ),
    ],
    ids=["full-report-class-renamed", "topics-class-renamed", "agency-cell-renamed"],
)
def test_a_section_printed_out_of_this_readers_sight_refuses(old, new, reason):
    """A page with no Full Report heading (rced-96-156) or no Topics heading (b-338665) states none, as above."""
    body = page("gao-26-107729")
    assert body.count(old) >= 1
    assert refusal(body.replace(old, new), "gao-26-107729") == reason


@pytest.mark.parametrize(
    "landmark",
    [
        MATTERS,  # before both views: rule /1 read 0 recommendations and 0 matters, no page count, no topic
        b'<section  class="js-endpoint-full-report full-reports-group">',  # after the views: no page count, no topic
        b'<div class="views-element-container block block-views block-views-blockproducts-block-8"',  # no topic
        b"</body>",  # every value read, and still not the whole page
        b"</html>",
    ],
    ids=["before-the-views", "before-full-report", "before-topics", "before-body-end", "before-html-end"],
)
def test_a_page_cut_outside_the_blocks_refuses(landmark):
    """The whole page, cut where no block is open, so only its missing end shows the cut."""
    body = page("gao-26-107711")
    assert refusal(body[: body.rindex(landmark)], "gao-26-107711") == "incomplete"


def test_a_page_ends_at_its_html_end_tag_whatever_space_or_comment_follows():
    body = page("gao-26-107711")
    whole = read_product_details(body, product_id="gao-26-107711")
    assert read_product_details(body.rstrip() + b"\n<!-- cache -->\n\n", product_id="gao-26-107711") == whole
    assert refusal(body + b"<p>more</p>", "gao-26-107711") == "incomplete"
    assert refusal(body + b"more", "gao-26-107711") == "incomplete"


def without_first_row(body: bytes, opening: bytes) -> bytes:
    start = body.index(b"<tr", body.index(b"<tbody>", body.index(opening)))
    return body[:start] + body[body.index(b"</tr>", start) + len(b"</tr>") :]


@pytest.mark.parametrize(
    ("product_id", "altered"),
    [
        # A table one row short of the count GAO prints under it: 35 matters stated, 34 on the page.
        ("ggd-91-26", lambda body: without_first_row(body, MATTERS)),
        ("gao-26-107711", lambda body: without_first_row(body, RECOMMENDATIONS)),
        ("gao-26-107711", lambda body: body.replace(b"See All 6 Recommendations", b"See All 7 Recommendations")),
        # gao-10-126's button counts its 5 matters; 8 would be the page's matters and recommendations together.
        ("gao-10-126", lambda body: body.replace(b"See All 5 Recommendations", b"See All 8 Recommendations")),
        # The button outside the view it counts: no rows read to hold it against.
        (
            "gao-26-107729",
            lambda body: body.replace(b"</body>", b'<a href="#" class="button">See All 4 Recommendations</a></body>'),
        ),
    ],
    ids=["a-matter-missing", "a-recommendation-missing", "states-more", "states-the-page-total", "outside-a-view"],
)
def test_a_see_all_count_that_is_not_its_views_rows_refuses(product_id, altered):
    body = altered(page(product_id))
    assert body != page(product_id)
    assert refusal(body, product_id) == "conflicting-row-count"


def gao_pager() -> bytes:
    """The pager GAO's theme prints, from its Month in Review listing: ``usa-pagination`` and ``js-pager__items``."""
    listing = LISTING.read_bytes()
    start = listing.index(b'<nav aria-label="Pagination" class="usa-pagination">')
    pager = listing[start : listing.index(b"</nav>", start) + len(b"</nav>")]
    assert b"js-pager__items" in pager and b'href="?page=1"' in pager
    return pager


@pytest.mark.parametrize(
    "pager",
    [
        gao_pager(),
        # What rule /1 read through: no class containing "pager".
        gao_pager().replace(b" js-pager__items", b""),
        b'<nav aria-label="Pagination" class="usa-pagination"><ul class="usa-pagination__list"></ul></nav>',
        b'<a class="button" href="?page=1" rel="next">Load more</a>',
        b'<a class="button" href="?order=name&amp;sort=asc&amp;page=1">Load more</a>',
        b'<a class="button" href="#" rel="nofollow next">Load more</a>',
    ],
    ids=["gao-pager", "gao-pager-without-js-class", "usa-pagination", "next-link", "page-query", "rel-next"],
)
def test_a_pager_under_a_view_refuses(pager):
    assert refusal(mutate("gao-26-107729", b"</table>", b"</table>" + pager), "gao-26-107729") == "paged"


def test_a_link_inside_a_row_is_not_a_pager():
    """A row's cell may cite a listing page; only a link out of the rows pages the view."""
    body = page("gao-26-107729")
    cell = body.index(b"<td", body.index(b"<td", body.index(b"<tbody>", body.index(RECOMMENDATIONS))) + 1)
    inside = body.index(b">", cell) + 1
    cited = (
        body[:inside] + b'<a href="/reports-testimonies/month-in-review?page=2" rel="next">listed</a>' + body[inside:]
    )
    assert read_product_details(cited, product_id="gao-26-107729") == read_product_details(
        body, product_id="gao-26-107729"
    )


class Transport(httpx.MockTransport):
    def __init__(self, response: httpx.Response):
        self.calls: list[httpx.Request] = []
        super().__init__(lambda request: self.calls.append(request) or response)


def html(body: bytes, status: int = 200, content_type: str = "text/html; charset=UTF-8") -> httpx.Response:
    return httpx.Response(status, stream=httpx.ByteStream(body), headers={"content-type": content_type})


BUDGET = GaoProductPageBudget(min_request_interval_seconds=0)


def test_the_acquirer_reads_the_products_own_page_once_and_keeps_its_bytes():
    body = page("gao-26-107729")
    transport = Transport(html(body))
    with GaoProductPageAcquirer(budget=BUDGET, transport=transport) as acquirer:
        details, capture = acquirer.acquire_details("gao-26-107729")
    assert [str(call.url) for call in transport.calls] == [gao_product_url("gao-26-107729")]
    assert details.recommendation_count == 4 and capture.sha256 == "sha256:" + hashlib.sha256(body).hexdigest()


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (html(b"gone", status=404), GaoProductPageUnavailableError),
        (html(b"<html>challenge</html>", content_type="application/json"), GaoProductDetailsError),
        (html(page("gao-26-107711")), GaoProductDetailsError),
        (html(page("gao-26-107729"), status=203), GaoProductDetailsError),
    ],
    ids=["unavailable", "not-html", "another-products-page", "not-200"],
)
def test_a_refused_answer_carries_its_operation(response, error):
    with (
        GaoProductPageAcquirer(budget=BUDGET, transport=Transport(response)) as acquirer,
        pytest.raises(error) as raised,
    ):
        acquirer.acquire_details("gao-26-107729")
    assert raised.value.__dict__["gao_product_page_acquisition"]["product_id"] == "gao-26-107729"


def test_the_default_spacing_is_robots_txt_crawl_delay_and_the_budget_is_checked():
    assert GaoProductPageBudget().min_request_interval_seconds == 420.0
    with pytest.raises(TypeError):
        GaoProductPageAcquirer(budget=object(), transport=Transport(html(b"")))  # type: ignore[arg-type]
