"""GAO has a real source-native operator path with no sibling imports.

Pins CLI publication and independent verification of product pages, and refusal
of duplicate product ids before any fetch.
"""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

from rulespec_artifacts import ArtifactPin, LocalMemberSource

from examples.offline_release import FIXED_NOW, IMPLEMENTATION_ID, PRODUCT_ID, capture, run_example
from spicy_docs.cli.source_native import main
from spicy_docs.source_native import SourceNativeReleaseReader
from spicy_docs.source_native.profiles import GAO_PRODUCT_PAGE_PROFILE
from spicy_docs.sources.zyte import ZyteHttpResponse
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore

#: GAO's FY2021 Bid Protest Annual Report page as Zyte returned it, which states no topic field (2026-10-03).
ANNUAL = "gao-22-900379"
ANNUAL_PAGE = Path(__file__).parent / "fixtures/gao_metadata/annual-report-gao-22-900379.html"


def _publish_args(destination: Path, *product_ids: str) -> list[str]:
    """The CLI arguments publishing the fixture product page."""
    args = ["publish", "--source", "gao-product-pages"]
    for product_id in product_ids:
        args.extend(["--product-id", product_id])
    return [
        *args,
        "--destination",
        str(destination),
        "--blob-store",
        str(destination.parent / "blobs"),
        "--implementation-id",
        IMPLEMENTATION_ID,
    ]


def test_cli_publishes_and_independently_verifies_gao_product_pages(tmp_path: Path) -> None:
    """The CLI publishes and independently verifies GAO product pages, with matching state digests."""
    result = run_example(tmp_path)
    published = result["publication"]
    verified = result["verification"]
    assert published["source"] == "gao-product-pages"
    assert published["sourceStateScope"] == "complete-snapshot"
    assert verified["sourceStateDigest"] == published["sourceStateDigest"]
    (row,) = result["records"]
    assert row["sourceRecordId"] == PRODUCT_ID
    assert row["record"]["publisherTopic"] == {
        "href": "/topics/information-security",
        "label": "Information Security",
        "slug": "information-security",
    }


def test_cli_refuses_duplicate_product_ids_before_fetching(tmp_path: Path) -> None:
    """The CLI refuses duplicate product ids before fetching, as a release-invalid failure."""
    calls: list[str] = []
    errors = StringIO()

    assert (
        main(
            _publish_args(tmp_path / "gao", PRODUCT_ID, PRODUCT_ID),
            fetch_gao=lambda url: calls.append(url) or capture(url),
            clock=lambda: FIXED_NOW,
            stdout=StringIO(),
            stderr=errors,
        )
        == 1
    )
    assert calls == []
    failure = json.loads(errors.getvalue())
    assert failure["error"]["code"] == "release-invalid"
    assert "distinct" in failure["error"]["message"]


def test_a_page_that_states_no_topic_publishes_and_verifies_with_a_null_topic(tmp_path: Path) -> None:
    """The release schema (1.1 on, 1.2 now) admits the explicit null, and independent verification replays it."""
    page = ANNUAL_PAGE.read_bytes()
    published, errors = StringIO(), StringIO()
    status = main(
        _publish_args(tmp_path / "gao", ANNUAL),
        fetch_gao=lambda url: ZyteHttpResponse(url, url, 200, "text/html; charset=UTF-8", page),
        clock=lambda: FIXED_NOW,
        stdout=published,
        stderr=errors,
    )
    assert status == 0, errors.getvalue()
    pin = json.loads(published.getvalue())
    verified = StringIO()
    args = ["verify", "--source", "gao-product-pages", "--release", str(tmp_path / "gao")]
    args += ["--blob-store", str(tmp_path / "blobs"), "--logical-id", pin["logicalId"]]
    args += ["--artifact-digest", pin["artifactDigest"], "--accepted-verifier-implementation-id", IMPLEMENTATION_ID]
    assert main(args, stdout=verified, stderr=errors) == 0, errors.getvalue()
    reader = SourceNativeReleaseReader(
        LocalMemberSource(tmp_path / "gao"),
        blob_source=LocalSourceNativeBlobStore(tmp_path / "blobs", create=False),
        profile=GAO_PRODUCT_PAGE_PROFILE,
        expected_pin=ArtifactPin(pin["logicalId"], pin["artifactDigest"]),
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )
    (row,) = reader.iter_records()
    assert row["sourceRecordId"] == ANNUAL and row["record"]["publisherTopic"] is None
    assert row["schemaVersion"] == "1.2"
