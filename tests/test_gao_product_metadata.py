"""Qualified source heading/date reading does not infer days or accept wrong identities."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from spicy_docs.sources.gao.files import gao_report_pdf_locator
from spicy_docs.sources.gao.native import (
    GaoProductSourceError,
    gao_product_url,
    iter_gao_product_pages,
    parse_gao_product_page_response,
)
from spicy_docs.sources.gao.product_metadata import (
    PRODUCT_PAGE_METADATA_RULE,
    GaoProductHeading,
    product_page_metadata,
    read_product_heading,
)
from spicy_docs.sources.zyte import ZyteHttpResponse

PRODUCT = "gao-17-317"
FIXTURE = Path(__file__).parent / "fixtures/gao_metadata/product-page.zip"


def test_retained_product_page_heading_and_published_date():
    metadata = product_page_metadata(FIXTURE.read_bytes(), PRODUCT)
    assert (
        metadata.title
        == "High-Risk Series: Progress on Many High-Risk Areas, While Substantial Efforts Needed on Others"
    )
    assert metadata.published_date == "2017-02-15"
    # The page's own Full Report link path, on the file host that serves it keyless.
    assert metadata.pdf_url == "https://files.gao.gov/assets/gao-17-317.pdf"
    assert metadata.pdf_url == gao_report_pdf_locator(PRODUCT)
    with pytest.raises(ValueError, match="different product"):
        product_page_metadata(FIXTURE.read_bytes(), "gao-17-999")


def changed_page(old, new, *, also=(b"", b"")):
    with ZipFile(FIXTURE) as archive:
        body = archive.read("product.html").replace(old, new).replace(*also)
    url = "https://www.gao.gov/products/" + PRODUCT
    return next(
        iter_gao_product_pages(
            lambda _: ZyteHttpResponse(url, url, 200, "text/html", body), query_scope={"productIds": [PRODUCT]}
        )
    ).response_bytes


def test_month_only_date_does_not_infer_day_or_use_public_release():
    raw = changed_page(b"Published: Feb 15, 2017.", b"Published: February 2017.")
    assert product_page_metadata(raw, PRODUCT).published_date is None


def test_conflicting_dates_refuse():
    raw = changed_page(b"Published: Feb 15, 2017.", b"Published: Feb 15, 2017. Published: Feb 16, 2017.")
    with pytest.raises(ValueError, match="conflicting"):
        product_page_metadata(raw, PRODUCT)


def test_missing_heading_and_invalid_evidence_refuse():
    raw = changed_page(b'<h1 class="split-headings">', b'<h2 class="split-headings">')
    with pytest.raises(ValueError, match="heading"):
        product_page_metadata(raw, PRODUCT)
    with pytest.raises(ValueError):
        product_page_metadata(b"<h1>Unqualified HTML</h1>", PRODUCT)


@pytest.mark.parametrize(
    "href",
    [
        "/assets/690/683460.pdf",
        "https://www.gao.gov/assets/690/683460.pdf",
        "https://files.gao.gov/assets/690/683460.pdf",
    ],
)
def test_pdf_url_is_the_path_the_page_labels_full_report(href):
    """Synthetic: a Full Report link to another asset path keeps the page's path, not one built from the id."""
    raw = changed_page(b'<a href="/assets/gao-17-317.pdf">', f'<a href="{href}">'.encode())
    assert product_page_metadata(raw, PRODUCT).pdf_url == "https://files.gao.gov/assets/690/683460.pdf"


@pytest.mark.parametrize(
    "href",
    ["/assets/gao-17-317.pdf#page=2", "https://www.gao.gov/assets/gao-17-317.pdf#toc", "/assets/gao-17-317.pdf#"],
)
def test_a_fragment_addresses_the_same_file(href):
    """Synthetic: a fragment names a place in the PDF, not another PDF, so it is dropped rather than refused."""
    raw = changed_page(b'<a href="/assets/gao-17-317.pdf">', f'<a href="{href}">'.encode())
    assert product_page_metadata(raw, PRODUCT).pdf_url == "https://files.gao.gov/assets/gao-17-317.pdf"


@pytest.mark.parametrize(
    "href",
    ["https://www.gao.gov/assets/gao-17-317.pdf", "https://files.gao.gov/assets/gao-17-317.pdf#page=1"],
)
def test_one_pdf_linked_twice_is_one_full_report_link(href):
    """Synthetic: the Highlights link relabelled Full Report and pointed at the same PDF another way is still one."""
    raw = changed_page(
        b'<a href="/assets/gao-17-317-highlights.pdf">',
        f'<a href="{href}">'.encode(),
        also=(b">Highlights Page</div>", b">Full Report</div>"),
    )
    with ZipFile(BytesIO(raw)) as archive:
        assert archive.read("product.html").count(b">Full Report</div>") == 2
    assert product_page_metadata(raw, PRODUCT).pdf_url == "https://files.gao.gov/assets/gao-17-317.pdf"


@pytest.mark.parametrize(
    "href",
    ["https://example.com/assets/gao-17-317.pdf", "/products/gao-17-317", "/assets/gao-17-317.pdf?download=1"],
)
def test_a_full_report_link_off_the_gao_asset_paths_refuses(href):
    raw = changed_page(b'<a href="/assets/gao-17-317.pdf">', f'<a href="{href}">'.encode())
    with pytest.raises(ValueError, match="not an asset path"):
        product_page_metadata(raw, PRODUCT)


@pytest.mark.parametrize(
    "old, new",
    [
        (b">Full Report</div>", b">Report</div>"),  # no link labelled Full Report
        (b">Highlights Page</div>", b">Full Report</div>"),  # two different Full Report links
    ],
    ids=["none", "two"],
)
def test_a_page_without_exactly_one_full_report_link_refuses(old, new):
    raw = changed_page(old, new)
    with pytest.raises(ValueError, match="exactly one Full Report"):
        product_page_metadata(raw, PRODUCT)


#: GAO's FY2021 Bid Protest Annual Report page, exact bytes as Zyte returned them on 2026-10-03: no topic field, and a
#: publication block stating ``GAO-22-900379`` then ``Nov 16, 2021`` with no label (README).
ANNUAL = "gao-22-900379"
ANNUAL_PAGE = Path(__file__).parent / "fixtures/gao_metadata/annual-report-gao-22-900379.html"


def qualified(body: bytes, product: str = ANNUAL) -> bytes:
    """The evidence ZIP the product-page release builds for ``body``, or its refusal."""
    url = gao_product_url(product)
    response = ZyteHttpResponse(url, url, 200, "text/html; charset=UTF-8", body)
    return next(iter_gao_product_pages(lambda _: response, query_scope={"productIds": [product]})).response_bytes


def test_a_page_that_states_no_topic_is_admitted_and_its_unlabeled_date_read():
    """RED before rule 1.1: the release refused the page whole, so no title, date or PDF could be read from it."""
    raw = qualified(ANNUAL_PAGE.read_bytes())
    assert parse_gao_product_page_response(raw)["results"][0]["publisherTopic"] is None
    metadata = product_page_metadata(raw, ANNUAL)
    assert metadata.title == "GAO Bid Protest Annual Report to Congress for Fiscal Year 2021"
    assert metadata.published_date == "2021-11-16"
    # The page links ``/assets/./gao-22-900379.pdf``; the dot segment resolves to the product-id path.
    assert metadata.pdf_url == "https://files.gao.gov/assets/gao-22-900379.pdf" == gao_report_pdf_locator(ANNUAL)


def test_a_page_with_a_topic_is_read_as_before():
    """The labeled date and the topic of a page that states one are unchanged by the topic-less rule."""
    record = parse_gao_product_page_response(FIXTURE.read_bytes())["results"][0]
    assert record["publisherTopic"]["slug"] and record["publisherTopic"]["href"].startswith("/topics/")
    assert product_page_metadata(FIXTURE.read_bytes(), PRODUCT).published_date == "2017-02-15"


@pytest.mark.parametrize(
    ("old", "new", "refusal"),
    [
        (b"Nov 16, 2021", b"November 2021", "topic anchor"),  # month only: no day to read
        (b"Nov 16, 2021", b"Nov 16, 2021 (Updated)", "topic anchor"),  # anything beside the one date
        (b"<strong>GAO-22-900379</strong>", b"<strong>GAO-22-900380</strong>", "topic anchor"),  # another number
        # The number cut short: ``-900379`` is six digits of the id, not Drupal's suffix of at most three.
        (b"<strong>GAO-22-900379</strong>", b"<strong>GAO-22</strong>", "topic anchor"),
        (b'id="block--post-title-info"', b'id="block--post-title"', "topic anchor"),  # no publication block
        (b"Nov 16, 2021", b"Nov 31, 2021", "no calendar day"),  # the form, but no such day
    ],
)
def test_a_page_with_neither_a_topic_nor_a_readable_date_is_still_refused(old, new, refusal):
    body = ANNUAL_PAGE.read_bytes()
    assert body.count(old) == 1
    with pytest.raises(GaoProductSourceError, match=refusal):
        qualified(body.replace(old, new))


#: Pages whose publication block states the number GAO's listing states, which is not the page id in capitals: cut
#: from the capture of every decision page (2026-10-03) and of the product pages (2026-10-04); README.
NAMED = Path(__file__).parent / "fixtures/gao_metadata/number-names-page"
CIO_SP4 = ",".join(f"b-419956.{n}" for n in (*range(184, 200), 201, 202, 203))
NAMED_PAGES = [
    ("b-330776-0.html", "b-330776-0", "B-330776", "2020-04-22", "b-330776-d21659.pdf"),
    ("2020-02-0.html", "2020-02-0", "2020-02", "2022-10-21", "820/817660.pdf"),
    ("gao-14-280r-0.html", "gao-14-280r-0", "GAO-14-280R", "2014-01-10", "670/660204.pdf"),
    (
        "b-401123-b-401123.2.html",
        "b-401123-b-401123.2",
        "B-401123; B-401123.2",
        "2009-06-01",
        "b-401123%3B%20b-401123.2.pdf",
    ),
    ("b-407114-b-407114.2.html", "b-407114,-b-407114.2", "B-407114, B-407114.2", "2012-11-09", "670/662143.pdf"),
    ("b-419956.184-et-al.html", CIO_SP4 + ",et-al", CIO_SP4.upper() + ",et al", "2023-06-29", "830/827398.pdf"),
]


@pytest.mark.parametrize(("fixture", "product", "number", "day", "pdf"), NAMED_PAGES)
def test_an_unlabeled_date_beside_the_number_that_names_the_page_is_read(fixture, product, number, day, pdf):
    """RED before policy 1.3 and rule /3: the release refused each page, since its block states the number as GAO's
    listing does -- without Drupal's ``-0``, with ``; `` or ``et al`` -- and not the page id in capitals."""
    assert PRODUCT_PAGE_METADATA_RULE == "gao-qualified-page-heading-publication-block/3"
    body = (NAMED / fixture).read_bytes()
    raw = qualified(body, product)
    assert parse_gao_product_page_response(raw)["results"][0]["publisherTopic"] is None
    metadata = product_page_metadata(raw, product)
    assert (metadata.published_date, metadata.pdf_url) == (day, "https://files.gao.gov/assets/" + pdf)
    heading = read_product_heading(body, product_id=product)
    assert (heading.product_number, heading.published_date) == (number, day)


@pytest.mark.parametrize(
    ("fixture", "product", "old", "new"),
    [
        ("b-330776-0.html", "b-330776-0", b">B-330776<", b">B-330777<"),  # another decision's number
        ("b-330776-0.html", "b-330776-0", b">B-330776<", b">B-3307760<"),  # its digits run together: another file
        ("b-330776-0.html", "b-330776-0", b">B-330776<", b">B-330776 (Updated)<"),  # text beside the number
        ("b-401123-b-401123.2.html", "b-401123-b-401123.2", b">B-401123; B-401123.2<", b">B-401123<"),  # half the list
        ("gao-14-280r-0.html", "gao-14-280r-0", b">GAO-14-280R<", b">GAO 14 280R<"),  # a report number is not respelled
        # The same tokens in a number longer than a page id can be (252 characters as GAO states it, 257 here).
        ("b-419956.184-et-al.html", CIO_SP4 + ",et-al", b",et al<", b",;;;;;et al<"),
    ],
)
def test_a_block_whose_number_does_not_name_the_page_is_still_refused(fixture, product, old, new):
    body = (NAMED / fixture).read_bytes()
    assert body.count(old) == 1
    with pytest.raises(GaoProductSourceError, match="topic anchor"):
        qualified(body.replace(old, new), product)


@pytest.mark.parametrize(("suffix", "admitted"), [("-0", True), ("-195", True), ("-1000", False), ("-0-0", False)])
def test_a_duplicate_path_suffix_is_one_to_three_digits(suffix, admitted):
    """Synthetic: the page ``b-330776<suffix>`` stating ``B-330776``. The page ids known on 2026-10-05 carry ``-0``
    to ``-195`` (``b-3368-195``); a longer run of digits is part of a number, never a suffix to drop."""
    product = "b-330776" + suffix
    body = (NAMED / "b-330776-0.html").read_bytes().replace(b"/products/b-330776-0", b"/products/" + product.encode())
    if admitted:
        assert product_page_metadata(qualified(body, product), product).published_date == "2020-04-22"
    else:
        with pytest.raises(GaoProductSourceError, match="topic anchor"):
            qualified(body, product)


def test_a_twin_page_is_never_taken_for_its_base_page():
    """``b-330776`` and ``b-330776-0`` are two pages stating one number; the canonical link, not the number, says
    which page the bytes are."""
    with pytest.raises(GaoProductSourceError, match="canonical URL differs"):
        qualified((NAMED / "b-330776-0.html").read_bytes(), "b-330776")


#: Two whole product pages as captured: a B-numbered major-rule report's and the first OGC-numbered one's.
B_PAGE = Path(__file__).parent / "fixtures/gao_major_rule_letters/b-338665-whole.html"
OGC_PAGE = Path(__file__).parent / "fixtures/listings/gao-major-rule-old-index/ogc-96-9.html"


def test_a_captured_page_states_its_own_number_heading_and_day():
    """The publication block's ``<strong>`` number, the one heading and the block's day, as GAO printed them."""
    assert read_product_heading(B_PAGE.read_bytes(), product_id="b-338665") == GaoProductHeading(
        "b-338665",
        "B-338665",
        "Department of Homeland Security: Mandatory Electronic Filing (e-Filing)",
        "2027-08-26",
    )
    heading = read_product_heading(OGC_PAGE.read_bytes(), product_id="ogc-96-9")
    assert (heading.product_number, heading.published_date) == ("OGC-96-9", "1996-04-26")


@pytest.mark.parametrize(
    ("product_id", "old", "new", "refusal"),
    [
        ("ogc-96-11", b"", b"", "canonical link is not https://www.gao.gov/products/ogc-96-11"),
        ("ogc-96-9", b"<strong>OGC-96-9</strong>", b"<strong>OGC-96-11</strong>", "as its number"),
        (
            "ogc-96-9",
            b"<strong>OGC-96-9</strong>",
            b"<strong>OGC-96-9</strong><strong>OGC-96-9</strong>",
            "as its number",
        ),
        ("ogc-96-9", b"<strong>OGC-96-9</strong>", b"OGC-96-9", "as its number"),
        ("ogc-96-9", b'<h1 class="split-headings">', b'<h2 class="split-headings">', "exactly one nonempty heading"),
        ("OGC-96-9", b"", b"", "bounded lowercase ASCII ids"),
    ],
)
def test_a_captured_page_that_is_not_the_products_own_refuses(product_id, old, new, refusal):
    body = OGC_PAGE.read_bytes()
    assert not old or body.count(old) == 1
    with pytest.raises(ValueError, match=refusal):
        read_product_heading(body.replace(old, new) if old else body, product_id=product_id)


def test_a_page_whose_block_states_no_day_has_none():
    body = OGC_PAGE.read_bytes().replace(b"Apr 26, 1996", b"April 1996")
    assert read_product_heading(body, product_id="ogc-96-9").published_date is None
