"""GAO product pages remain exact source evidence, not inferred topic tags.

Pins deterministic wrapping and replay, publisher-topic field scoping and
labels, ZIP metadata refusals, per-page scope checks, and the byte bounds.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

import spicy_docs.sources.gao.native as gao
from spicy_docs.sources.gao.native import (
    MAX_PAGE_BYTES,
    GaoProductSourceError,
    GaoProductWindow,
    gao_product_query_scope,
    gao_product_records_included,
    iter_gao_product_pages,
    parse_gao_product_page_response,
    validate_record_scope,
)
from spicy_docs.sources.zyte import ZyteHttpResponse

PRODUCT_ID = "gao-26-107693"
PRODUCT_URL = f"https://www.gao.gov/products/{PRODUCT_ID}"


def _html(
    *,
    canonical_url: str = PRODUCT_URL,
    topics: tuple[tuple[str, str], ...] = (("information-security", "Information Security"),),
) -> bytes:
    """Build one product page body with the given topic field."""
    anchors = "".join(f'<a href="/topics/{slug}" hreflang="en">{label}</a>' for slug, label in topics)
    return (
        "<!doctype html><html><head>"
        f'<link rel="canonical" href="{canonical_url}" />'
        "</head><body>"
        '<div class="views-field views-field-field-topic"><div class="field-content">'
        f"{anchors}</div></div>"
        "</body></html>"
    ).encode()


def _capture(body: bytes | None = None, *, resolved_url: str = PRODUCT_URL) -> ZyteHttpResponse:
    """Capture a product page response over the given body."""
    return ZyteHttpResponse(
        requested_url=PRODUCT_URL,
        resolved_url=resolved_url,
        status_code=200,
        content_type="text/html; charset=UTF-8",
        body=body if body is not None else _html(),
    )


def test_exact_html_is_wrapped_deterministically_and_replayed_as_one_source_record() -> None:
    """Exact HTML is wrapped deterministically and replayed as one source record."""
    body = _html()

    def fetch(_url):
        return _capture(body)

    scope = {"productIds": [PRODUCT_ID]}

    first = list(iter_gao_product_pages(fetch, query_scope=scope))
    second = list(iter_gao_product_pages(fetch, query_scope=scope))

    assert len(first) == 1
    assert first[0].response_bytes == second[0].response_bytes
    assert first[0].evidence_media_type == "application/zip"
    response = parse_gao_product_page_response(first[0].response_bytes)
    assert response["count"] == 1
    assert response["results"] == [
        {
            "canonicalUrl": PRODUCT_URL,
            "contentType": "text/html; charset=UTF-8",
            "htmlByteLength": len(body),
            "htmlSha256": "sha256:" + hashlib.sha256(body).hexdigest(),
            "productId": PRODUCT_ID,
            "publisherTopic": {
                "href": "/topics/information-security",
                "label": "Information Security",
                "slug": "information-security",
            },
            "requestedUrl": PRODUCT_URL,
            "resolvedUrl": PRODUCT_URL,
            "targetStatus": 200,
            "transport": "zyte-raw-http-v1",
        }
    ]


def test_unrelated_publisher_markup_drift_does_not_change_the_closed_source_rule() -> None:
    """Unrelated publisher markup drift does not change the closed source rule."""
    body = _html().replace(b"<body>", b'<body><div class="node" class="node"></div>')

    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(body),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )

    assert parse_gao_product_page_response(page.response_bytes)["results"][0]["publisherTopic"]["slug"] == (
        "information-security"
    )


def test_topic_links_outside_the_publisher_field_remain_evidence_without_becoming_topics() -> None:
    """Topic links outside the publisher field remain evidence without becoming topics."""
    body = (Path(__file__).parent / "fixtures" / "gao-product-page-navigation-topics.html").read_bytes()

    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(body),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )

    response = parse_gao_product_page_response(page.response_bytes)
    assert response["count"] == 1
    assert response["results"][0]["publisherTopic"] == {
        "href": "/topics/information-security",
        "label": "Information Security",
        "slug": "information-security",
    }
    with ZipFile(BytesIO(page.response_bytes)) as evidence:
        assert evidence.read("product.html") == body


def test_publisher_topic_is_preserved_without_refspec_membership_filtering() -> None:
    """The publisher topic is preserved without RefSpec membership filtering."""
    body = _html(topics=(("science-and-technology", "Science and Technology"),))

    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(body),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )

    assert parse_gao_product_page_response(page.response_bytes)["results"][0]["publisherTopic"] == {
        "href": "/topics/science-and-technology",
        "label": "Science and Technology",
        "slug": "science-and-technology",
    }


def test_publisher_topic_label_uses_visible_text_not_html_entity_spelling() -> None:
    """The publisher topic label uses visible text, not HTML entity spelling."""
    body = _html(topics=(("research-and-development", "Research &amp; Development"),))

    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(body),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )

    assert parse_gao_product_page_response(page.response_bytes)["results"][0]["publisherTopic"] == {
        "href": "/topics/research-and-development",
        "label": "Research & Development",
        "slug": "research-and-development",
    }


def test_publisher_topic_label_ignores_html_formatting_whitespace_at_its_edges() -> None:
    """The publisher topic label ignores HTML formatting whitespace at its edges."""
    body = _html(topics=(("information-security", "\n  Information Security\t"),))

    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(body),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )

    assert parse_gao_product_page_response(page.response_bytes)["results"][0]["publisherTopic"]["label"] == (
        "Information Security"
    )


def test_replay_refuses_html_that_differs_from_its_capture_digest() -> None:
    """Replay refuses HTML that differs from its capture digest."""
    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )
    with ZipFile(BytesIO(page.response_bytes)) as source:
        manifest = source.read("manifest.json")
        changed_html = source.read("product.html") + b" "
    changed = BytesIO()
    with ZipFile(changed, "w") as archive:
        archive.writestr("manifest.json", manifest)
        archive.writestr("product.html", changed_html)

    with pytest.raises(GaoProductSourceError, match="metadata differs"):
        parse_gao_product_page_response(changed.getvalue())


def test_replay_refuses_zip_metadata_that_differs_from_the_deterministic_shape() -> None:
    """Replay refuses ZIP metadata that differs from the deterministic shape."""
    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )
    with ZipFile(BytesIO(page.response_bytes)) as source:
        manifest = source.read("manifest.json")
        product = source.read("product.html")
    changed = BytesIO()
    with ZipFile(changed, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        changed_manifest = ZipInfo("manifest.json", date_time=(2026, 9, 1, 0, 0, 0))
        changed_manifest.compress_type = ZIP_DEFLATED
        changed_manifest.external_attr = 0o100644 << 16
        archive.writestr(changed_manifest, manifest)
        archive.writestr("product.html", product)

    with pytest.raises(GaoProductSourceError, match="ZIP member metadata"):
        parse_gao_product_page_response(changed.getvalue())


def test_replay_refuses_zip_version_metadata_that_differs_from_the_deterministic_shape() -> None:
    """Replay refuses ZIP version metadata that differs from the deterministic shape."""
    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )
    with ZipFile(BytesIO(page.response_bytes)) as source:
        manifest = source.read("manifest.json")
        product = source.read("product.html")
    changed = BytesIO()
    with ZipFile(changed, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        changed_manifest = ZipInfo("manifest.json", date_time=(1980, 1, 1, 0, 0, 0))
        changed_manifest.compress_type = ZIP_DEFLATED
        changed_manifest.external_attr = 0o100644 << 16
        changed_manifest.create_version = 63
        archive.writestr(changed_manifest, manifest)
        product_entry = ZipInfo("product.html", date_time=(1980, 1, 1, 0, 0, 0))
        product_entry.compress_type = ZIP_DEFLATED
        product_entry.external_attr = 0o100644 << 16
        archive.writestr(product_entry, product)

    with pytest.raises(GaoProductSourceError, match="ZIP member metadata"):
        parse_gao_product_page_response(changed.getvalue())


def test_per_page_scope_checks_do_not_rescan_the_complete_product_id_list() -> None:
    """Per-page scope checks do not rescan the complete product id list."""

    class _MembershipTrap(list[str]):
        def __contains__(self, value: object) -> bool:
            raise AssertionError(f"linear membership scan for {value!r}")

    page = next(
        iter_gao_product_pages(
            lambda _url: _capture(),
            query_scope={"productIds": [PRODUCT_ID]},
        )
    )
    response = parse_gao_product_page_response(page.response_bytes)
    window = GaoProductWindow(product_id=PRODUCT_ID)
    scope = {"productIds": _MembershipTrap([PRODUCT_ID])}

    assert gao_product_records_included(response, query_scope=scope, page_window=window)
    validate_record_scope(response["results"][0], query_scope=scope, page_window=window)


def test_gao_profile_imports_without_spicysearch_or_refspec() -> None:
    """The GAO profile imports without SpicySearch or RefSpec."""
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import spicy_docs.sources.gao.native; "
                "unexpected=[name for name in sys.modules if name.startswith(('spicysearch', 'refspec'))]; "
                "print(','.join(unexpected)); raise SystemExit(bool(unexpected))"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout


@pytest.mark.parametrize(
    "product_ids",
    [
        [],
        [PRODUCT_ID, PRODUCT_ID],
        ["../secret"],
        ["GAO-26-107693"],
        ["gao-26-107693?token=secret"],
    ],
)
def test_query_scope_refuses_missing_duplicate_or_unsafe_product_ids(product_ids: list[str]) -> None:
    """Query scope refuses missing, duplicate or unsafe product ids."""
    with pytest.raises(GaoProductSourceError):
        gao_product_query_scope({"productIds": product_ids})


@pytest.mark.parametrize(
    ("capture", "message"),
    [
        (_capture(resolved_url="https://www.gao.gov/products/other"), "resolved URL"),
        (
            ZyteHttpResponse(PRODUCT_URL, PRODUCT_URL, 403, "text/html", _html()),
            "target status",
        ),
        (
            ZyteHttpResponse(PRODUCT_URL, PRODUCT_URL, 200, "application/pdf", _html()),
            "Content-Type",
        ),
        (_capture(_html(canonical_url="https://www.gao.gov/products/other")), "canonical URL"),
        (_capture(_html(topics=())), "topic anchor"),
        (_capture(_html(topics=(("information-security", "x" * 513),))), "topic label"),
        (
            _capture(
                _html(
                    topics=(
                        ("information-security", "Information Security"),
                        ("health-care", "Health Care"),
                    )
                )
            ),
            "topic anchor",
        ),
    ],
)
def test_acquisition_fails_closed_on_transport_or_publisher_drift(
    capture: ZyteHttpResponse,
    message: str,
) -> None:
    """Acquisition fails closed on transport or publisher drift."""
    with pytest.raises(GaoProductSourceError, match=message):
        list(iter_gao_product_pages(lambda _url: capture, query_scope={"productIds": [PRODUCT_ID]}))


def test_acquisition_refuses_oversized_html_before_building_evidence() -> None:
    """Acquisition refuses oversized HTML before building evidence."""
    capture = _capture(b"x" * (MAX_PAGE_BYTES + 1))

    with pytest.raises(GaoProductSourceError, match="byte bound"):
        list(iter_gao_product_pages(lambda _url: capture, query_scope={"productIds": [PRODUCT_ID]}))


def test_acquisition_refuses_a_corpus_over_the_total_byte_bound(monkeypatch) -> None:
    """Acquisition refuses a corpus over the total byte bound."""
    product_ids = [PRODUCT_ID, "gao-26-107694"]
    bodies = {
        product_id: _html(canonical_url=f"https://www.gao.gov/products/{product_id}") for product_id in product_ids
    }
    monkeypatch.setattr(gao, "MAX_TOTAL_HTML_BYTES", sum(map(len, bodies.values())) - 1)

    def fetch(url: str) -> ZyteHttpResponse:
        body = bodies[url.rsplit("/", 1)[-1]]
        return ZyteHttpResponse(url, url, 200, "text/html", body)

    with pytest.raises(GaoProductSourceError, match="total HTML byte bound"):
        list(iter_gao_product_pages(fetch, query_scope={"productIds": product_ids}))


#: Two decision page ids as GAO's listing links them (retained walk of 2026-09-28), 252 characters each.
CIO_SP4 = (
    "b-419956.184,b-419956.185,b-419956.186,b-419956.187,b-419956.188,b-419956.189,b-419956.190,b-419956.191,"
    "b-419956.192,b-419956.193,b-419956.194,b-419956.195,b-419956.196,b-419956.197,b-419956.198,b-419956.199,"
    "b-419956.201,b-419956.202,b-419956.203,et-al"
)
B_412940 = "b-412940," + ",".join(f"b-412940.{n}" for n in (*range(2, 20), 23, 24, 25))


# Round 5 (DRY B3): the one product-id grammar, public, so a host validates through it instead of copying it.
def test_the_product_id_grammar_is_public_and_returns_the_id():
    from spicy_docs.sources.gao import native

    assert "gao_product_id" in native.__all__
    assert native.gao_product_id("gao-26-107693") == "gao-26-107693"


@pytest.mark.parametrize(
    "value", ["GAO-26-107693", "gao_26_107693", "-gao-26", ".gao", "a/b", "a b", "", "x" * 257, None]
)
def test_the_product_id_grammar_refuses_what_is_not_a_bounded_lowercase_id(value):
    from spicy_docs.sources.gao.native import GaoProductSourceError, gao_product_id

    with pytest.raises(GaoProductSourceError):
        gao_product_id(value)


@pytest.mark.parametrize(
    ("value", "url"),
    [
        # Ids GAO itself serves, which the hyphen-only slug grammar refused (round 5, orchestrator decision 5).
        ("aimd-10.1.22", "https://www.gao.gov/products/aimd-10.1.22"),
        ("89545-o.m.", "https://www.gao.gov/products/89545-o.m."),
        ("afmd-8.1.2-rev.", "https://www.gao.gov/products/afmd-8.1.2-rev."),
        # The comma is percent-encoded as GAO's own link spells it.
        ("14508,-14803", "https://www.gao.gov/products/14508%2C-14803"),
        ("gao-26-107693", "https://www.gao.gov/products/gao-26-107693"),
        # The longest page ids GAO's listing links, 252 characters: a CIO-SP4 decision (2023), which the 128-character
        # bound refused until round 6, and the 2016 decision whose listed number fills its field too.
        (CIO_SP4, "https://www.gao.gov/products/" + CIO_SP4.replace(",", "%2C")),
        (B_412940, "https://www.gao.gov/products/" + B_412940.replace(",", "%2C")),
    ],
)
def test_an_id_gao_serves_is_a_product_id_and_builds_gaos_own_url(value, url):
    from spicy_docs.sources.gao.native import (
        GAO_PRODUCT_PAGE_SCHEMA,
        PRODUCT_ID_PATTERN,
        gao_product_id,
        gao_product_url,
    )

    assert gao_product_id(value) == value
    assert gao_product_url(value) == url
    # The sealed raw-page schema states the same grammar, so an admitted id's record validates.
    assert GAO_PRODUCT_PAGE_SCHEMA["properties"]["productId"]["pattern"] == PRODUCT_ID_PATTERN
    assert GAO_PRODUCT_PAGE_SCHEMA["$id"].endswith(":1.3")


@pytest.mark.parametrize("product_id", ["14508,-14803", CIO_SP4, "aimd-10.1.22"])
def test_encoded_product_identity_survives_acquisition_and_profile_replay(product_id):
    from spicy_docs.sources.gao.profile import GAO_PRODUCT_PAGE_PROFILE

    url = gao.gao_product_url(product_id)
    body = _html(canonical_url=url)
    page = next(
        iter_gao_product_pages(
            lambda requested: ZyteHttpResponse(requested, requested, 200, "text/html", body),
            query_scope={"productIds": [product_id]},
        )
    )
    window = GAO_PRODUCT_PAGE_PROFILE.page_window(page.request_key)
    response = parse_gao_product_page_response(page.response_bytes)
    assert window.product_id == product_id
    assert response["results"][0]["productId"] == product_id
    assert gao_product_records_included(response, query_scope={"productIds": [product_id]}, page_window=window)


@pytest.mark.parametrize("segment", ["14508,-14803", "14508%2c-14803", "%31%34%35%30%38", "a%2Fb", "a%252Cb", "%FF"])
def test_noncanonical_encoded_product_requests_are_refused(segment):
    with pytest.raises(GaoProductSourceError):
        gao.parse_gao_product_request("https://www.gao.gov/products/" + segment)
