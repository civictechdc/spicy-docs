"""Discovery reports publisher facts and defects without promoting their scope."""

import json
from types import SimpleNamespace

import pytest

from spicy_docs.sources.source_catalog import parse_metadata, refresh_metadata


def monthly_capture(rows=(), **changes):
    from spicy_docs.reading.paged_json import encode_body
    from spicy_docs.sources.usaspending import MONTHLY_FILES_URL
    from spicy_docs.transport.captured import CapturedBodyResponse

    return CapturedBodyResponse(
        **(
            {
                "requested_url": MONTHLY_FILES_URL,
                "resolved_url": MONTHLY_FILES_URL,
                "status_code": 200,
                "content_type": "application/json",
                "observed_at": "2026-10-11T00:00:00Z",
                "method": "POST",
                "request_body": encode_body({"agency": "all", "fiscal_year": 2026, "type": "contracts"}),
                "body": json.dumps({"monthly_files": list(rows)}).encode(),
            }
            | changes
        )
    )


def monthly_replay(capture, **changes):
    return parse_metadata(
        **(
            {
                "payload": capture.body,
                "kind": "usaspending-monthly-files",
                "namespace": "usaspending:award-data-archive",
                "capture_url": capture.requested_url,
                "observed_at": capture.observed_at,
                "sha256": capture.sha256,
                "content_type": capture.content_type,
                "retained_capture": capture,
                "request_body": {"agency": "all", "fiscal_year": 2026, "type": "contracts"},
            }
            | changes
        )
    )


# Exact bounded official metadata retained by the selected one-shot POST.
MONTHLY_NULL_YEAR_RESPONSE = (
    b'{"monthly_files":[{"fiscal_year":2026,"agency_name":"All","agency_acronym":null,"type":"contracts",'
    b'"updated_date":"2026-09-06","file_name":"FY2026_All_Contracts_Full_20260906.zip",'
    b'"url":"https://files.usaspending.gov/award_data_archive/FY2026_All_Contracts_Full_20260906.zip"},'
    b'{"fiscal_year":null,"agency_name":"All","agency_acronym":null,"type":"contracts",'
    b'"updated_date":"2026-09-24","file_name":"FY(All)_All_Contracts_Delta_20260924.zip",'
    b'"url":"https://files.usaspending.gov/award_data_archive/FY(All)_All_Contracts_Delta_20260924.zip"}]}'
)


def test_monthly_retained_response_preserves_unspecified_publisher_period():
    import hashlib

    assert len(MONTHLY_NULL_YEAR_RESPONSE) == 541
    assert (
        hashlib.sha256(MONTHLY_NULL_YEAR_RESPONSE).hexdigest()
        == "0045144cd76ce308b2878e9ec74ccb1edbc93cd535678ab3418e3ff1b4611da2"
    )
    capture = monthly_capture(body=MONTHLY_NULL_YEAR_RESPONSE, observed_at="2026-10-11T15:15:33.292908Z")
    out = monthly_replay(capture)
    raw = json.loads(MONTHLY_NULL_YEAR_RESPONSE)
    assert out["observations"][0]["raw"] == raw
    assert [item["raw"] for item in out["items"]] == raw["monthly_files"]
    assert [item["requested_fiscal_year"] for item in out["items"]] == [2026, 2026]
    assert [item["publisher_fiscal_year"] for item in out["items"]] == [2026, None]
    assert [item["publisher_period_scope"] for item in out["items"]] == ["fiscal-year", "unspecified"]
    assert out["periods"] == [] and out["errors"] == []
    assert out["observations"][0]["scope"]["parser_version"] == 2
    assert out["observations"][0]["expected_count"] is None
    assert not any(
        out["observations"][0][key] for key in ("enumeration_complete", "inventory_stable", "removal_eligible")
    )


@pytest.mark.parametrize("change", [{"fiscal_year": 2025}, {"type": "assistance"}])
def test_monthly_nullable_year_does_not_relax_other_query_conflicts(change):
    rows = json.loads(MONTHLY_NULL_YEAR_RESPONSE)["monthly_files"]
    rows.append(rows[0] | change | {"file_name": "other.zip"})
    with pytest.raises(ValueError, match="year or type differs"):
        monthly_replay(monthly_capture(rows))


def test_monthly_empty_is_observed_zero_without_denominator_or_removals():
    out = monthly_replay(monthly_capture())
    obs = out["observations"][0]
    assert obs["status"] == "requested-empty" and obs["page_terminal"]
    assert not any(obs[key] for key in ("enumeration_complete", "inventory_stable", "removal_eligible"))
    assert obs["expected_count"] is None and not out["items"] and not out["periods"]
    assert obs["scope"] == {"query": {"agency": "all", "fiscal_year": 2026, "type": "contracts"}, "parser_version": 2}


@pytest.mark.parametrize(
    "changes",
    [
        {"method": "GET"},
        {"status_code": 403},
        {"content_encoding": "gzip"},
        {"request_body": b"{}"},
        {"resolved_url": "https://foreign.test/list"},
        {"content_type": "text/html"},
    ],
)
def test_monthly_replay_refuses_forged_capture(changes):
    with pytest.raises(ValueError):
        monthly_replay(monthly_capture(**changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"sha256": "sha256:" + "0" * 64},
        {"observed_at": "later"},
        {"retained_capture": None},
        {"payload": b"{}"},
        {"namespace": "test"},
        {"request_body": {"agency": 50, "fiscal_year": 2026, "type": "contracts"}},
        {"request_body": {"agency": "all", "fiscal_year": 2025, "type": "contracts"}},
        {"request_body": {"agency": "all", "fiscal_year": 2026, "type": "assistance"}},
    ],
)
def test_monthly_replay_cannot_rebind_query_or_response(changes):
    with pytest.raises(ValueError):
        monthly_replay(monthly_capture(), **changes)


def test_monthly_native_identity_stays_while_metadata_version_and_parser_scope_change(monkeypatch):
    from spicy_docs.sources import source_catalog

    row = {
        "agency_name": "All",
        "agency_acronym": None,
        "file_name": "native.zip",
        "fiscal_year": 2026,
        "type": "contracts",
        "updated_date": "opaque",
        "url": "https://files.usaspending.gov/a.zip",
    }
    first = monthly_replay(monthly_capture([row]))
    second = monthly_replay(monthly_capture([row | {"url": "https://files.usaspending.gov/b.zip"}]))
    assert first["items"][0]["id"] == second["items"][0]["id"]
    assert first["items"][0]["version_id"] != second["items"][0]["version_id"]
    assert first["observations"][0]["raw"]["monthly_files"][0] == row
    monkeypatch.setattr(source_catalog, "MONTHLY_FILES_PARSER_VERSION", 3)
    changed = monthly_replay(monthly_capture([row]))
    assert changed["observations"][0]["scope"] != first["observations"][0]["scope"]
    assert changed["observations"][0]["id"] != first["observations"][0]["id"]
    assert changed["routes"][0]["id"] == first["routes"][0]["id"]


def test_monthly_get_refresh_refuses_before_transport():
    def capture(*args, **kwargs):
        pytest.fail("POST inventory must not use GET refresh")

    with pytest.raises(ValueError, match="replay-only"):
        refresh_metadata(
            SimpleNamespace(capture=capture),
            "https://api.usaspending.gov/api/v2/bulk_download/list_monthly_files/",
            kind="usaspending-monthly-files",
            namespace="usaspending:award-data-archive",
        )


def test_monthly_cli_replay_binds_receipt_and_refuses_get_refresh(tmp_path):
    import hashlib

    from spicy_docs.cli.source_catalog import main

    capture = monthly_capture()
    response, request, receipt, output = [
        tmp_path / name for name in ("response.json", "request.json", "receipt.json", "output.json")
    ]
    response.write_bytes(capture.body)
    request.write_bytes(capture.request_body)
    metadata = {
        key: getattr(capture, key)
        for key in (
            "requested_url",
            "resolved_url",
            "status_code",
            "content_type",
            "observed_at",
            "method",
            "content_encoding",
        )
    }
    metadata.update(
        bytes=capture.byte_size,
        sha256=capture.sha256,
        request_body_sha256="sha256:" + hashlib.sha256(capture.request_body).hexdigest(),
    )
    receipt.write_text(json.dumps(metadata))
    args = [
        "--kind",
        "usaspending-monthly-files",
        "--namespace",
        "usaspending:award-data-archive",
        "--url",
        capture.requested_url,
        "--capture",
        str(response),
        "--output",
        str(output),
    ]
    with pytest.raises(SystemExit):
        main(["refresh", *args])
    replay = [
        "replay",
        *args,
        "--request-body",
        str(request),
        "--receipt",
        str(receipt),
        "--observed-at",
        capture.observed_at,
        "--sha256",
        capture.sha256,
        "--content-type",
        capture.content_type,
    ]
    assert main(replay) == 0
    assert json.loads(output.read_text())["observations"][0]["status"] == "requested-empty"
    output.unlink()
    metadata["request_body_sha256"] = "sha256:" + "0" * 64
    receipt.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match="pins"):
        main(replay)
    assert not output.exists()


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


def granule_page(value=None, *, body=None, **capture_changes):
    from spicy_docs.reading.json_input import load_bounded_json
    from spicy_docs.reading.paged_json import JsonPage
    from spicy_docs.transport.captured import CapturedBodyResponse

    url = "https://api.govinfo.gov/packages/CFR-2025-title1-vol1/granules?offsetMark=*&pageSize=1000"
    value = (
        value
        if value is not None
        else {
            "count": 2,
            "nextPage": None,
            "granules": [{"granuleId": "native", "title": "Title", "unknown": {"nested": [True, 5]}}],
        }
    )
    body = body if body is not None else json.dumps(value).encode()
    parsed = load_bounded_json(body, source="synthetic", error_type=ValueError, number_policy="decimal", max_bytes=8192)
    capture = CapturedBodyResponse(
        **{
            "requested_url": url,
            "resolved_url": url,
            "status_code": 200,
            "content_type": "application/json",
            "observed_at": "2026-10-10T22:00:00Z",
            "body": body,
            **capture_changes,
        }
    )
    return JsonPage(
        0, "granules", capture, tuple(parsed.get("granules", [])), parsed.get("count"), parsed.get("nextPage")
    )


def convert_granules(page, **options):
    from spicy_docs.sources.source_catalog import govinfo_granule_metadata

    return govinfo_granule_metadata(
        page, namespace="govinfo:package-granules:CFR-2025-title1-vol1", package_id="CFR-2025-title1-vol1", **options
    )


def test_granule_converter_preserves_native_fields_and_C_identity_recipe():
    from spicy_docs.sources.source_catalog import stable_id

    page = granule_page()
    out = convert_granules(page)
    namespace = "govinfo:package-granules:CFR-2025-title1-vol1"
    cid = stable_id(namespace, "collection", "CFR-2025-title1-vol1")
    rid = stable_id(namespace, "route", page.capture.requested_url)
    obs = out["observations"][0]
    assert out["collections"][0]["id"] == cid
    assert out["routes"][0]["id"] == rid
    assert out["items"][0]["id"] == stable_id(namespace, "item", rid + "\0native")
    assert out["items"][0]["version_id"] == stable_id(namespace, "item-version", "native\0" + page.sha256)
    assert obs["id"] == stable_id(
        namespace, "observation", page.capture.requested_url + "\0" + page.sha256 + "\0" + page.capture.observed_at
    )
    assert out["items"][0]["raw"] == page.records[0]
    assert obs["scope"]["page_size"] == 1000
    assert obs["scope"]["offset_mark"] == "*"
    assert obs["status"] == "observed-page"
    assert all(obs[name] is False for name in ["enumeration_complete", "inventory_stable", "removal_eligible"])
    assert out["periods"] == []
    json.dumps(out)  # Output is ordinary discovery JSON, without Decimal loss.


@pytest.mark.parametrize(
    "value",
    [
        {"count": True, "granules": []},
        {"count": -1, "granules": []},
        {"granules": []},
        {"count": 0, "granules": {}},
        {"count": 1, "granules": [{"granuleId": " padded"}]},
        {"count": 1, "granules": [{}]},
        {"count": 2, "granules": [{"granuleId": "same"}, {"granuleId": "same"}]},
        {"count": 0, "granules": [], "nextPage": False},
        {
            "count": 0,
            "granules": [],
            "nextPage": "https://api.govinfo.gov/packages/OTHER/granules?offsetMark=x&pageSize=1000",
        },
    ],
)
def test_granule_converter_refuses_native_defects(value):
    with pytest.raises(ValueError):
        convert_granules(granule_page(value))


@pytest.mark.parametrize(
    "changes",
    [
        {"status_code": 502},
        {"content_type": "text/html"},
        {"method": "POST"},
        {"request_body": b"{}"},
        {"content_encoding": "gzip"},
        {"observed_at": ""},
        {"resolved_url": "https://api.govinfo.gov/packages/OTHER/granules?offsetMark=*&pageSize=1000"},
        {"requested_url": "https://api.govinfo.gov/packages/CFR-2025-title1-vol1/granules?api_key=secret"},
        {"requested_url": "https://user:pass@api.govinfo.gov/packages/CFR-2025-title1-vol1/granules"},
    ],
)
def test_granule_converter_refuses_capture_defects(changes):
    with pytest.raises(ValueError):
        convert_granules(granule_page(**changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"records_key": "packages"},
        {"records": ()},
        {"declared_count": 3},
        {"declared_count": 2.0},
        {"next_url": "https://api.govinfo.gov/packages/CFR-2025-title1-vol1/granules?offsetMark=x&pageSize=1000"},
        {"request_body": {}},
        {"next_body": {}},
    ],
)
def test_granule_converter_refuses_forged_page(changes):
    from dataclasses import replace

    with pytest.raises(ValueError):
        convert_granules(replace(granule_page(), **changes))


def test_granule_converter_refuses_digest_mismatch():
    page = granule_page()
    object.__setattr__(page.capture, "_digest", "sha256:" + "0" * 64)
    with pytest.raises(ValueError, match="digest"):
        convert_granules(page)


def test_granule_converter_keeps_continuation_separate_from_population():
    next_url = "https://api.govinfo.gov/packages/CFR-2025-title1-vol1/granules?offsetMark=next&pageSize=1000"
    out = convert_granules(granule_page({"count": 10, "granules": [], "nextPage": next_url}))
    assert out["items"] == [] and out["observations"][0]["status"] == "observed-page"
    assert out["observations"][0]["enumeration_complete"] is False
    page = granule_page(requested_url=next_url, resolved_url=next_url)
    assert convert_granules(page)["observations"][0]["scope"]["offset_mark"] == "next"
    with pytest.raises(ValueError, match="repeats"):
        convert_granules(
            granule_page(
                {"count": 0, "granules": [], "nextPage": page.capture.requested_url},
                requested_url=next_url,
                resolved_url=next_url,
            )
        )


def test_granule_converter_refuses_fractional_unknown_fields_and_preserves_integral_numbers():
    fractional = granule_page(body=b'{"count":1,"granules":[{"granuleId":"x","unknown":0.1234567890123456789}]}')
    with pytest.raises(ValueError, match="fractional"):
        convert_granules(fractional)
    integral = granule_page(body=b'{"count":1,"granules":[{"granuleId":"x","unknown":12345678901234567890.0}]}')
    out = convert_granules(integral)
    assert json.loads(json.dumps(out))["items"][0]["raw"]["unknown"] == 12345678901234567890


def test_granule_converter_refuses_compact_unbounded_integer_expansion():
    page = granule_page(body=b'{"count":1,"granules":[{"granuleId":"x","unknown":1e1000000000}]}')
    with pytest.raises(ValueError, match="expansion"):
        convert_granules(page)


def test_granule_converter_scrubs_normalized_strings_without_changing_capture_pin():
    page = granule_page({"count": 1, "granules": [{"granuleId": "x", "unknown": "secret-value"}]})
    out = convert_granules(page, secrets=("secret-value",))
    assert "secret-value" not in json.dumps(out)
    assert out["observations"][0]["sha256"] == page.sha256
