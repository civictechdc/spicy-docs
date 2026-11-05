"""Per-record retained bodies: actual acquisition, offline replay, and explicit retry."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from spicy_docs.sources.federal_register.body_acquisition import FederalRegisterBodyAcquirer, FederalRegisterBodyBudget
from spicy_docs.sources.federal_register.body_captures import capture_body, load_body_capture
from spicy_docs.transport.credentials import CredentialRefusedError

RECORD = {"document_number": "2025-00001", "publication_date": "2025-01-03"}
PIN = {"logicalId": "urn:test:metadata", "artifactDigest": "sha256:" + "a" * 64}
XML = b"<PRESDOCU><P>Example energy order.</P><FRDOC>[FR Doc. 2025-00001 Filed 1-2-25; 8:45 am]</FRDOC></PRESDOCU>"
BUDGET = FederalRegisterBodyBudget(3, 4096, 4096, 1, 0)


def client(handler):
    return FederalRegisterBodyAcquirer(
        budget=BUDGET, transport=httpx.MockTransport(handler), clock=lambda: datetime(2026, 10, 20, tzinfo=UTC)
    )


def test_success_reuse_is_offline_and_exact(tmp_path):
    requests = []

    def answer(request):
        requests.append(str(request.url))
        return httpx.Response(200, headers={"Content-Type": "application/xml"}, stream=httpx.ByteStream(XML))

    path = tmp_path / "result.json"
    with client(answer) as acquirer:
        first = capture_body(path, record=RECORD, source_pin=PIN, acquirer=acquirer)
        second = capture_body(path, record=RECORD, source_pin=PIN, acquirer=acquirer)
    assert len(requests) == 1 and first.acquisition.body == second.acquisition.body
    assert second.acquisition.body.observed_at == "2026-10-20T00:00:00Z"
    assert second.acquisition.body.body == XML and second.manifest["source_pin"] == PIN
    assert second.manifest_bytes == path.read_bytes()


@pytest.mark.parametrize("defect", ["identity", "bytes", "request", "extra_capture"])
def test_selected_capture_change_refuses(tmp_path, defect):
    path = tmp_path / "result.json"
    with client(
        lambda request: httpx.Response(200, headers={"Content-Type": "application/xml"}, stream=httpx.ByteStream(XML))
    ) as acquirer:
        result = capture_body(path, record=RECORD, source_pin=PIN, acquirer=acquirer)
    selected = dict(RECORD)
    if defect == "identity":
        selected["document_number"] = "2025-00002"
    elif defect == "bytes":
        (tmp_path / "blobs" / "sha256" / result.captures[0].sha256[7:]).write_bytes(XML + b"!")
    else:
        manifest = json.loads(path.read_text())
        if defect == "request":
            manifest["captures"][0]["requested_url"] += "?changed=1"
        else:
            manifest["captures"].append(manifest["captures"][0])
        path.write_text(json.dumps(manifest))
    with pytest.raises((ValueError, RuntimeError)):
        load_body_capture(path, record=selected)


def test_malformed_manifest_shapes_refuse(tmp_path):
    path = tmp_path / "result.json"
    with client(
        lambda request: httpx.Response(200, headers={"Content-Type": "application/xml"}, stream=httpx.ByteStream(XML))
    ) as acquirer:
        capture_body(path, record=RECORD, source_pin=PIN, acquirer=acquirer)
    for defect in ("request", "budget", "root"):
        manifest = json.loads(path.read_text())
        if defect == "request":
            manifest["request"] = []
        elif defect == "budget":
            manifest["budget"] = "oversized"
        else:
            path.write_text(json.dumps(["not", "a", "dict"]))
            with pytest.raises(TypeError):
                load_body_capture(path, record=RECORD)
            continue
        path.write_text(json.dumps(manifest))
        with pytest.raises(ValueError):
            load_body_capture(path, record=RECORD)


def test_failed_validation_keeps_original_and_requires_explicit_retry(tmp_path):
    path = tmp_path / "result.json"
    bad = b"<html><body>challenge</body></html>"
    calls = []

    def answer(request):
        calls.append(str(request.url))
        return httpx.Response(
            200, headers={"Content-Type": "application/xml"}, stream=httpx.ByteStream(bad if len(calls) == 1 else XML)
        )

    with client(answer) as acquirer:
        failed = capture_body(path, record=RECORD, source_pin=PIN, acquirer=acquirer)
        assert failed.outcome == "source_failed" and failed.refused_response.response_bytes == bad
        assert capture_body(path, record=RECORD, source_pin=PIN, acquirer=acquirer).outcome == "source_failed"
        assert len(calls) == 1
        success = capture_body(path, record=RECORD, source_pin=PIN, acquirer=acquirer, retry_failed=True)
    assert success.outcome == "acquired" and len(calls) == 2
    (previous,) = tmp_path.glob("previous-*.json")
    assert load_body_capture(previous, record=RECORD).refused_response.response_bytes == bad


def test_xml_unavailable_html_fallback_replays_both_originals(tmp_path):
    html = b"<html><head><title>Example</title></head><body><pre>[Federal Register Volume 90, Number 1 (Friday, January 3, 2025)]\n[Presidential Documents]\n[FR Doc No: 2025-00001]\nExample energy order.\n[FR Doc. 2025-00001 Filed 1-2-25; 8:45 am]</pre></body></html>"

    def answer(request):
        return (
            httpx.Response(404, stream=httpx.ByteStream(b"missing"))
            if str(request.url).endswith(".xml")
            else httpx.Response(200, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(html))
        )

    with client(answer) as acquirer:
        result = capture_body(tmp_path / "result.json", record=RECORD, source_pin=PIN, acquirer=acquirer)
    assert result.outcome == "acquired" and result.acquisition.format == "html"
    assert [value.status_code for value in result.captures] == [404, 200]
    assert load_body_capture(tmp_path / "result.json", record=RECORD).acquisition.body.body == html
    with (
        client(lambda request: pytest.fail("changed selection must refuse")) as acquirer,
        pytest.raises(ValueError, match="selection changed"),
    ):
        capture_body(tmp_path / "result.json", record=RECORD, source_pin=PIN, acquirer=acquirer, format="xml")


def test_access_refusal_keeps_safe_diagnostic_and_aborts(tmp_path):
    with (
        client(lambda request: httpx.Response(403, stream=httpx.ByteStream(b"denied"))) as acquirer,
        pytest.raises(CredentialRefusedError),
    ):
        capture_body(tmp_path / "result.json", record=RECORD, source_pin=PIN, acquirer=acquirer)
    raw = (tmp_path / "result.json").read_bytes()
    loaded = load_body_capture(tmp_path / "result.json", record=RECORD)
    assert loaded.manifest_bytes == raw
    manifest = loaded.manifest
    assert manifest["failure"]["status_code"] == 403
    assert manifest["failure"]["credential_refused"] is True
    assert manifest["source_pin"] == PIN and manifest["captures"] == []
    assert not list((tmp_path / "blobs" / "sha256").glob("*"))
    with (
        client(lambda request: pytest.fail("implicit retry")) as acquirer,
        pytest.raises(CredentialRefusedError, match="explicit retry"),
    ):
        capture_body(tmp_path / "result.json", record=RECORD, source_pin=PIN, acquirer=acquirer)


def test_exhausted_http_failure_stays_explicit(tmp_path):
    with FederalRegisterBodyAcquirer(
        budget=FederalRegisterBodyBudget(1, 4096, 4096, 1, 0),
        transport=httpx.MockTransport(lambda request: httpx.Response(503, stream=httpx.ByteStream(b"busy"))),
    ) as acquirer:
        result = capture_body(tmp_path / "result.json", record=RECORD, source_pin=PIN, acquirer=acquirer)
    assert result.outcome == "source_failed" and result.manifest["request_count"] == 1
    assert result.refused_response.unavailable_reason == "response-unavailable"
    assert result.refused_response.response_bytes is None
