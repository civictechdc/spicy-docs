"""Retained refusals keep response evidence safe and recoverable.

Request keys are credential-scrubbed before writing, empty bodies are still stored, and a response that was never
captured is distinct from one with unavailable bytes."""

import pytest
from rulespec_artifacts import BlobLimitError, LocalBlobSource

from spicy_docs.reading.refusals import RefusedResponse, attach_refused_response, retain_refused_response
from spicy_docs.storage.raw_archive import CentralRawArchiveStore


@pytest.mark.parametrize("body", [b"", b"<broken>"])
def test_retained_refusal_keeps_empty_bytes_and_safe_context(tmp_path, body):
    error = ValueError("invalid source")
    attach_refused_response(
        error, RefusedResponse("https://example.test?api_key=secret", "source-validation", body, "text/xml")
    )
    result = retain_refused_response(error, store=tmp_path, max_bytes=100)
    assert result["request_key"] == "https://example.test?api_key=<redacted>"
    assert result["media_type"] == "text/xml"
    with LocalBlobSource(tmp_path).open(result["sha256"]) as stream:
        assert stream.read() == body


def test_refusal_credential_echo_is_not_written(tmp_path):
    error = ValueError("invalid source")
    attach_refused_response(
        error, RefusedResponse("safe-request", "source-validation", b"echo supersecret", "text/plain")
    )
    result = retain_refused_response(error, store=tmp_path, max_bytes=100, credential="supersecret")
    assert "sha256" not in result
    assert "credential" in result["unavailable_reason"]
    assert list(tmp_path.iterdir()) == []


def test_no_attached_response_is_distinct_from_unavailable_bytes(tmp_path):
    error = ValueError("transport failed")
    assert retain_refused_response(error, store=tmp_path, max_bytes=100) is None
    attach_refused_response(
        error, RefusedResponse("safe-request", "transport", None, "application/octet-stream", "not captured")
    )
    result = retain_refused_response(error, store=tmp_path, max_bytes=100)
    assert result["unavailable_reason"] == "not captured" and "sha256" not in result


@pytest.mark.parametrize("body", [b"", b"<broken>"])
def test_injected_archive_keeps_same_refusal_facts(tmp_path, body):
    error = ValueError("invalid source")
    attach_refused_response(
        error, RefusedResponse("https://example.test?api_key=secret", "source-validation", body, "text/xml")
    )
    archive = CentralRawArchiveStore(tmp_path / "raw")
    actual = retain_refused_response(error, store=archive, max_bytes=100)
    expected = retain_refused_response(error, store=tmp_path / "legacy", max_bytes=100)
    assert actual == expected
    with archive.open(actual["sha256"]) as stream:
        assert stream.read() == body


def test_injected_archive_preserves_bound_and_credential_refusals(tmp_path):
    archive = CentralRawArchiveStore(tmp_path)
    error = ValueError("invalid source")
    attach_refused_response(error, RefusedResponse("safe-request", "source-validation", b"credential", "text/plain"))
    result = retain_refused_response(error, store=archive, max_bytes=100, credential="credential")
    assert "sha256" not in result and "credential" in result["unavailable_reason"]
    with pytest.raises(BlobLimitError):
        retain_refused_response(error, store=archive, max_bytes=1)
    assert list(tmp_path.iterdir()) == []


def test_str_directory_keeps_the_local_writer(tmp_path):
    error = ValueError("invalid source")
    attach_refused_response(error, RefusedResponse("safe-request", "source-validation", b"<broken>", "text/xml"))
    expected = retain_refused_response(error, store=tmp_path / "path", max_bytes=100)
    actual = retain_refused_response(error, store=str(tmp_path / "text"), max_bytes=100)
    assert actual == expected
    with LocalBlobSource(tmp_path / "text").open(actual["sha256"]) as stream:
        assert stream.read() == b"<broken>"
