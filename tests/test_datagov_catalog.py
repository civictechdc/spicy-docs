"""Data.gov metadata keeps source identity and bounded, incomplete observations."""

import hashlib
import json
from datetime import UTC, datetime

import httpx
import pytest

from spicy_docs.cli.source_catalog import main
from spicy_docs.sources.source_catalog import DATAGOV_MAX_BYTES, parse_metadata, refresh_metadata
from spicy_docs.transport.capture import BoundedHttpCapture
from spicy_docs.transport.captured import CapturedBodyResponse
from spicy_docs.transport.credentials import CredentialRefusedError

URL = "https://api.gsa.gov/technology/datagov/v4/search?q=entities&org_type=Federal+Government&per_page=2"


def record(organization="gsa", identifier="72"):
    return {
        "organization": {"id": organization, "slug": organization, "organization_type": "Federal Government"},
        "identifier": identifier,
        "harvest_record_raw": "https://catalog.data.gov/harvest_record/abc/raw",
        "last_harvested_date": "2026-10-01",
        "dcat": {
            "identifier": identifier,
            "title": "Selected agency data",
            "publisher": {"name": organization},
            "modified": "2026-09-01",
            "extension": {"literal": [None, "unknown"]},
            "distribution": [{"identifier": "download", "downloadURL": "https://agency.test/data.csv"}],
        },
    }


def capture(value=None, **changes):
    value = {"results": [record()], "sort": "relevance", "after": "next-cursor"} if value is None else value
    return CapturedBodyResponse(
        **(
            {
                "requested_url": URL,
                "resolved_url": URL,
                "observed_at": "2026-10-13T01:33:49Z",
                "status_code": 200,
                "content_type": "application/json",
                "body": json.dumps(value).encode(),
            }
            | changes
        )
    )


def replay(captured=None, **changes):
    captured = captured or capture()
    return parse_metadata(
        **(
            {
                "payload": captured.body,
                "kind": "datagov-v4",
                "namespace": "datagov",
                "capture_url": captured.requested_url,
                "observed_at": captured.observed_at,
                "sha256": captured.sha256,
                "content_type": captured.content_type,
                "retained_capture": captured,
            }
            | changes
        )
    )


def test_native_fields_and_source_wrapper_share_the_actual_response_pin():
    source = capture()
    out = replay(source)
    assert out == replay(source)
    obs = out["observations"][0]
    assert obs["raw"] == json.loads(source.body)
    assert obs["sha256"] == "sha256:" + hashlib.sha256(source.body).hexdigest()
    assert obs["bytes"] == len(source.body)
    assert obs["scope"]["query"]["q"] == "entities"
    assert obs["continuation_token"] == "next-cursor" and not obs["page_terminal"]
    assert obs["status"] == "partial" and out["errors"] == []
    assert not any(obs[k] for k in ("enumeration_complete", "inventory_stable", "removal_eligible"))
    collection = out["collections"][0]
    assert collection["native_id"] == "72"
    assert collection["raw"] == record()["dcat"]
    assert collection["catalog_record"] == record()
    assert collection["source_path"] == "results[0].dcat"
    assert out["periods"][0]["kind"] == "unknown"
    assert out["items"][0]["status"] == "advertised"


def test_identity_is_organization_scoped_and_stable_across_pages_and_order():
    rows = [record("gsa"), record("fcc")]
    first = replay(capture({"results": rows, "sort": "relevance"}))
    second = replay(capture({"results": rows[::-1], "sort": "relevance"}))
    assert len({row["id"] for row in first["collections"]}) == 2
    for key in ("collections", "routes", "items"):
        assert [r["id"] for r in first[key]] == [r["id"] for r in second[key]][::-1]
    assert first["items"][0]["version_id"] != second["items"][1]["version_id"]
    repeated = replay(capture({"results": [rows[0], rows[0]], "sort": "relevance"}))
    assert len(repeated["collections"]) == 1 and repeated["errors"]


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"results": {}},
        {"results": [], "sort": "relevance", "after": "next"},
        {"results": [record()], "sort": "relevance", "after": False},
        {"results": [record()], "sort": "different"},
        {"results": [record()] * 3, "sort": "relevance"},
    ],
)
def test_bad_page_never_admits_inventory(value):
    out = replay(capture(value))
    assert out["errors"] and not out["collections"] and not out["items"]
    assert out["observations"][0]["status"] == "parse-error"


@pytest.mark.parametrize(
    "changes",
    [
        {"status_code": 403},
        {"status_code": 502},
        {"method": "POST", "request_body": b"{}"},
        {"resolved_url": "https://elsewhere.test/search"},
        {"content_type": "text/html"},
        {"content_encoding": "gzip"},
        {"body": b'{"results":['},
        {"body": b" " * (DATAGOV_MAX_BYTES + 1)},
    ],
)
def test_refused_incomplete_and_misidentified_captures_are_errors(changes):
    out = replay(capture(**changes))
    assert out["errors"] and not out["items"] and not out["collections"]


@pytest.mark.parametrize(
    "query",
    [
        "q=x&org_type=Federal+Government",
        "q=x&org_type=Federal+Government&per_page=101",
        "q=x&org_type=Federal+Government&per_page=1&per_page=2",
        "q=x&org_type=State+Government&per_page=1",
        "org_type=Federal+Government&per_page=1",
        "q=x&org_type=Federal+Government&per_page=1&api_key=secret",
    ],
)
def test_unbounded_or_different_request_scope_refuses(query):
    url = URL.split("?")[0] + "?" + query
    assert replay(capture(requested_url=url, resolved_url=url))["errors"]


def test_pin_capture_binding_and_cursor_loop_refuse():
    assert replay(sha256="0" * 64)["errors"]
    assert replay(retained_capture=None)["errors"]
    assert replay(observed_at="2020-01-01")["errors"]
    url = URL + "&after=next-cursor"
    assert replay(capture(requested_url=url, resolved_url=url))["errors"]


@pytest.mark.parametrize("pin", [None, "", "sha256:", "bad-pin", "g" * 64, 0])
def test_datagov_requires_a_nonempty_well_formed_external_pin(pin):
    out = replay(sha256=pin)
    assert out["errors"] and not out["collections"] and not out["items"]


def test_bad_record_keeps_valid_neighbors_and_literal_error_position():
    out = replay(capture({"results": [record(), {"dcat": {"identifier": "broken"}}], "sort": "relevance"}))
    assert len(out["collections"]) == 1
    assert out["errors"][0]["path"] == "results[1]"
    assert out["observations"][0]["raw"]["results"][1] == out["errors"][0]["raw"]
    selected = URL + "&org_slug=fcc"
    assert replay(capture(requested_url=selected, resolved_url=selected))["errors"]


def test_empty_terminal_page_is_only_requested_empty():
    out = replay(capture({"results": [], "sort": "relevance"}))
    obs = out["observations"][0]
    assert obs["status"] == "requested-empty" and obs["page_terminal"]
    assert not obs["enumeration_complete"] and out["errors"] == []


def client(handler):
    return BoundedHttpCapture(
        max_requests=3,
        timeout_seconds=1,
        min_request_interval_seconds=0,
        user_agent="offline-test",
        error_type=ValueError,
        transport=httpx.MockTransport(handler),
        clock=lambda: datetime(2026, 10, 13, tzinfo=UTC),
        retain_refusal_bodies=False,
    )


def test_refresh_is_one_header_authenticated_request_and_can_replay_offline():
    calls = []

    def handler(request):
        calls.append(request)
        assert request.headers["x-api-key"] == "TestCredential123"
        assert request.headers["accept"] == "application/json"
        return httpx.Response(
            200, stream=httpx.ByteStream(capture().body), headers={"content-type": "application/json"}
        )

    http = client(handler)
    try:
        source, out = refresh_metadata(http, URL, kind="datagov-v4", namespace="datagov", api_key="TestCredential123")
        assert len(calls) == http.request_count == 1
        assert out == replay(source)
        assert "TestCredential123" not in json.dumps(out)
    finally:
        http.close()


@pytest.mark.parametrize("status", [401, 403, 429, 500, 404])
def test_keyed_refusal_stops_without_retry_or_credential_evidence(status):
    http = client(lambda _: httpx.Response(status, stream=httpx.ByteStream(b"TestCredential123")))
    try:
        with pytest.raises((ValueError, CredentialRefusedError)) as caught:
            refresh_metadata(http, URL, kind="datagov-v4", namespace="datagov", api_key="TestCredential123")
        assert http.request_count == 1
        assert "TestCredential123" not in str(caught.value)
        assert not caught.value.__dict__.get("capture")
        assert not caught.value.__dict__.get("refused_response")
    finally:
        http.close()


def test_key_echo_in_success_is_not_returned_for_retention():
    http = client(lambda _: httpx.Response(200, stream=httpx.ByteStream(b'{"secret":"TestCredential123"}')))
    try:
        with pytest.raises(CredentialRefusedError, match="echoed"):
            refresh_metadata(http, URL, kind="datagov-v4", namespace="datagov", api_key="TestCredential123")
    finally:
        http.close()


def test_cli_replays_exact_receipt_and_rejects_partial_receipt(tmp_path, monkeypatch):
    source = capture()
    body = tmp_path / "body.json"
    receipt_path = tmp_path / "receipt.json"
    output = tmp_path / "discovery.json"
    body.write_bytes(source.body)
    receipt = {
        "url": source.requested_url,
        "resolved_url": source.resolved_url,
        "observed_at": source.observed_at,
        "sha256": source.sha256,
        "bytes": source.byte_size,
        "content_type": source.content_type,
        "method": "GET",
        "content_encoding": "identity",
        "status_code": 200,
        "complete": True,
    }
    receipt_path.write_text(json.dumps(receipt))
    monkeypatch.setattr("spicy_docs.cli.source_catalog.refresh_metadata", lambda *a, **k: pytest.fail("network"))
    args = [
        "replay",
        "--kind",
        "datagov-v4",
        "--namespace",
        "datagov",
        "--url",
        URL,
        "--capture",
        str(body),
        "--receipt",
        str(receipt_path),
        "--output",
        str(output),
        "--sha256",
        source.sha256,
        "--observed-at",
        source.observed_at,
        "--content-type",
        source.content_type,
    ]
    assert main(args) == 0
    assert json.loads(output.read_text()) == replay(source)
    receipt["complete"] = False
    receipt_path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="incomplete"):
        main(args)


def test_scrubbing_does_not_rehash_source_bytes():
    source = capture(body=capture().body.replace(b"unknown", b"TestCredential123"))
    out = replay(source, secrets=("TestCredential123",))
    assert "TestCredential123" not in json.dumps(out)
    assert out["observations"][0]["sha256"] == source.sha256


def test_cli_keyed_refresh_receipt_can_replay_without_transport(tmp_path, monkeypatch):
    http = client(
        lambda _: httpx.Response(
            200,
            stream=httpx.ByteStream(capture().body),
            headers={"content-type": "application/json"},
        )
    )

    def factory(**options):
        assert options["max_requests"] == 1 and not options["retain_refusal_bodies"]
        return http

    monkeypatch.setattr("spicy_docs.transport.capture.BoundedHttpCapture", factory)
    key = tmp_path / "private.env"
    key.write_text("DATA_GOV_API_KEY=TestCredential123\n")
    body, output = tmp_path / "body.json", tmp_path / "discovery.json"
    common = [
        "--kind",
        "datagov-v4",
        "--namespace",
        "datagov",
        "--url",
        URL,
        "--capture",
        str(body),
        "--output",
        str(output),
    ]
    assert main(["refresh", *common, "--api-key-file", str(key)]) == 0
    receipt_path = body.with_suffix(".json.json")
    receipt = json.loads(receipt_path.read_text())
    assert receipt["complete"] is True and receipt["method"] == "GET"
    assert receipt["resolved_url"] == URL and receipt["status_code"] == 200
    assert receipt["sha256"] == "sha256:" + hashlib.sha256(body.read_bytes()).hexdigest()
    first = output.read_bytes()
    monkeypatch.setattr("spicy_docs.cli.source_catalog.refresh_metadata", lambda *a, **k: pytest.fail("network"))
    assert (
        main(
            [
                "replay",
                *common,
                "--receipt",
                str(receipt_path),
                "--sha256",
                receipt["sha256"],
                "--observed-at",
                receipt["observed_at"],
                "--content-type",
                receipt["content_type"],
            ]
        )
        == 0
    )
    assert output.read_bytes() == first
    assert all("TestCredential123" not in path.read_text() for path in (body, output, receipt_path))


def test_cli_keyed_refusal_retains_reason_without_body_or_key(tmp_path, monkeypatch):
    http = client(lambda _: httpx.Response(403, stream=httpx.ByteStream(b"TestCredential123")))
    monkeypatch.setattr("spicy_docs.transport.capture.BoundedHttpCapture", lambda **_: http)
    key = tmp_path / "private.env"
    key.write_text("DATA_GOV_API_KEY=TestCredential123\n")
    body, output = tmp_path / "body.json", tmp_path / "failure.json"
    assert (
        main(
            [
                "refresh",
                "--kind",
                "datagov-v4",
                "--namespace",
                "datagov",
                "--url",
                URL,
                "--capture",
                str(body),
                "--output",
                str(output),
                "--api-key-file",
                str(key),
            ]
        )
        == 1
    )
    result = json.loads(output.read_text())
    assert result["status"] == "acquisition-failed" and "403" in result["message"]
    assert "TestCredential123" not in output.read_text()
    assert not body.exists() and not body.with_suffix(".json.json").exists()
    assert http.request_count == 1
