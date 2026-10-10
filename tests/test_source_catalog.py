"""Discovery reports publisher facts and defects without promoting their scope."""

import json
from types import SimpleNamespace

import pytest

from spicy_docs.sources.source_catalog import parse_metadata, refresh_metadata


def read(value, kind="dcat", **options):
    body = value if isinstance(value, bytes) else json.dumps(value).encode()
    return parse_metadata(
        body,
        kind=kind,
        namespace="test",
        capture_url="https://publisher.test/catalog",
        observed_at="2026-10-09T23:00:00Z",
        **options,
    )


@pytest.mark.parametrize("schema", ["https://project-open-data.cio.gov/v1.1/schema", {"title": "DCAT-US 3.0"}, None])
def test_variants_preserve_unknown_fields_and_independent_routes(schema):
    value = {
        "conformsTo": schema,
        "dataset": [
            {
                "identifier": "native",
                "title": "Dataset",
                "extension": [1, 2],
                "landingPage": {"accessURL": "https://publisher.test"},
                "distribution": [
                    {"accessURL": "https://publisher.test/api", "format": "API"},
                    {"downloadURL": "https://publisher.test/bulk", "format": "zip"},
                ],
            }
        ],
    }
    out = read(value)
    assert not out["errors"]
    assert out["observations"][0]["raw"] == value
    assert out["collections"][0]["raw"]["extension"] == [1, 2]
    assert len(out["routes"]) == 2
    assert [r["delivery_method"] for r in out["routes"]] == ["api", "unknown"]
    assert all(r["lifecycle"] == "unknown" for r in out["routes"])
    assert out["periods"][0]["kind"] == "unknown"


def test_invalid_entries_are_evidenced_not_silently_omitted():
    out = read({"dataset": [None, {"title": "No ID"}, {"identifier": "ok", "distribution": [12]}]})
    assert len(out["errors"]) == 3
    assert out["errors"][1]["raw"] == {"title": "No ID"}
    assert out["observations"][0]["status"] == "partial"


@pytest.mark.parametrize("body", [b'{"dataset":', b'{"dataset": [], "dataset": []}', b"{}"])
def test_malformed_or_missing_catalog_is_error(body):
    out = read(body)
    assert out["errors"]
    assert out["observations"][0]["status"] == "parse-error"


def test_media_mismatch_and_digest_mismatch_are_not_empty_success():
    assert read({"dataset": []}, content_type="text/html")["errors"]
    assert read({"dataset": []}, sha256="0" * 64)["errors"]
    assert read({"dataset": []})["observations"][0]["status"] == "requested-empty"


def test_secret_scrubbing_does_not_change_input_pin():
    value = {
        "dataset": [
            {
                "identifier": "x",
                "extension": "abcdefghijk",
                "distribution": [{"accessURL": "https://publisher.test/?api_key=unknownsecret"}],
            }
        ]
    }
    out = read(value, secrets=("abcdefghijk",))
    text = json.dumps(out)
    assert "abcdefghijk" not in text and "unknownsecret" not in text
    assert out["observations"][0]["sha256"].startswith("sha256:")


def test_govinfo_refresh_sends_required_accept():
    calls = []

    def capture(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(
            body=b'{"files": []}',
            requested_url=url,
            observed_at="2026-10-09T00:00:00Z",
            sha256=None,
            content_type="application/json",
        )

    _, out = refresh_metadata(
        SimpleNamespace(capture=capture),
        "https://www.govinfo.gov/bulkdata/json/FR",
        kind="govinfo-bulk",
        namespace="govinfo",
    )
    assert calls[0][1]["request_headers"] == {"Accept": "application/json"}
    assert out["routes"][0]["required_accept"] == "application/json"
    assert not out["observations"][0]["enumeration_complete"]


def test_ecfr_currency_dates_are_not_covered_periods():
    out = read({"titles": [{"number": 1, "name": "General", "up_to_date_as_of": "2026-10-09"}]}, "ecfr-titles")
    assert out["items"][0]["raw"]["up_to_date_as_of"] == "2026-10-09"
    assert out["periods"][0]["kind"] == "unknown"


def test_sitemap_keeps_extensions_without_inferring_year_coverage():
    out = read(
        b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap>'
        b"<loc>https://www.govinfo.gov/FR_2001.xml</loc><lastmod>2026-10-09</lastmod><extra>x</extra>"
        b"</sitemap></sitemapindex>",
        "sitemap",
    )
    assert "extra" in out["items"][0]["raw"]["xml"]
    assert out["periods"][0]["kind"] == "unknown"


def test_truncated_courtlistener_uses_shared_reader_and_snapshot_date():
    out = read(
        b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        b"<Name>com-courtlistener-storage</Name><Prefix>bulk-data/</Prefix><IsTruncated>true</IsTruncated>"
        b"<NextContinuationToken>next</NextContinuationToken><Contents><Key>bulk-data/opinions-2022-01-01.csv</Key>"
        b"<Size>10</Size><ETag>validator</ETag><LastModified>2026-10-09T00:00:00Z</LastModified>"
        b"</Contents></ListBucketResult>",
        "courtlistener",
    )
    assert out["observations"][0]["status"] == "partial"
    assert out["observations"][0]["continuation_token"] == "next"
    assert out["items"][0]["snapshot_date"] == "2022-01-01"
    assert out["items"][0]["raw"]["etag"] == "validator"
    assert out["periods"][0]["kind"] == "unknown"


def test_route_ids_survive_reordering_and_metadata_versions_remain_distinct():
    distributions = [{"accessURL": "https://publisher.test/a"}, {"accessURL": "https://publisher.test/b"}]
    first = read({"dataset": [{"identifier": "x", "distribution": distributions}]})
    second = read({"dataset": [{"identifier": "x", "distribution": list(reversed(distributions))}]})
    assert {r["id"] for r in first["routes"]} == {r["id"] for r in second["routes"]}
    assert {i["id"] for i in first["items"]} == {i["id"] for i in second["items"]}
    assert {i["version_id"] for i in first["items"]}.isdisjoint({i["version_id"] for i in second["items"]})
    assert first["observations"][0]["collection_ids"] == [first["collections"][0]["id"]]


def test_series_and_service_relationships_are_normalized():
    out = read(
        {
            "datasetSeries": [{"identifier": "s", "@type": "dcat:DatasetSeries", "seriesMember": ["x"]}],
            "service": [
                {
                    "identifier": "api",
                    "@type": "dcat:DataService",
                    "servesDataset": ["x"],
                    "endpointURL": "https://publisher.test/api",
                }
            ],
        }
    )
    assert not out["errors"]
    assert out["collections"][0]["native_type"] == "dcat:DatasetSeries"
    assert out["collections"][0]["relationships"] == [{"relation": "seriesMember", "raw": ["x"]}]
    assert out["routes"][0]["delivery_method"] == "api"


def test_shared_landing_page_does_not_conflate_distributions():
    a = {"accessURL": "https://publisher.test", "downloadURL": "https://publisher.test/a.zip"}
    b = {"accessURL": "https://publisher.test", "downloadURL": "https://publisher.test/b.zip"}
    out = read({"dataset": [{"identifier": "x", "distribution": [a, b, a]}]})
    assert not out["errors"]
    assert len(out["routes"]) == 4
    assert len({r["distribution_id"] for r in out["routes"]}) == 2
    assert out["routes"][0]["distribution_positions"] == [0, 2]


def test_refresh_failure_retains_receipt_and_refused_bytes(tmp_path, monkeypatch):
    from spicy_docs.cli.source_catalog import main
    from spicy_docs.reading.refusals import RefusedResponse, attach_refused_response

    def fail(*args, **kwargs):
        error = ValueError("publisher refused")
        attach_refused_response(error, RefusedResponse("https://publisher.test", "transport", b"failed", "text/html"))
        raise error

    monkeypatch.setattr("spicy_docs.cli.source_catalog.refresh_metadata", fail)
    output = tmp_path / "output.json"
    assert (
        main(
            [
                "refresh",
                "--kind",
                "dcat",
                "--namespace",
                "x",
                "--url",
                "https://publisher.test",
                "--capture",
                str(tmp_path / "capture"),
                "--output",
                str(output),
            ]
        )
        == 1
    )
    receipt = json.loads(output.read_text())
    assert receipt["status"] == "acquisition-failed"
    assert receipt["refusal"]["bytes"] == len(b"failed")
    assert not (tmp_path / "capture").exists()
