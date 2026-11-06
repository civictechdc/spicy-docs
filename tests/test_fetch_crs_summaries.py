"""Fixture coverage for ``src/spicy_docs/sources/congress/crs_summaries.py``.

Each test pins one discipline the tool exists to carry, each coming from a
defect this project hit rather than a checklist. No network: every response is
served by an ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from spicy_docs.sources.congress.crs_summaries import CredentialRefusedError, run
from spicy_docs.transport.credentials import read_api_key


def _parquet(tmp_path: Path, ids: list[str]) -> Path:
    """Write a parquet fixture over the given report ids."""
    path = tmp_path / "crs_reports.parquet"
    pq.write_table(pa.table({"report_id": ids}), path)
    return path


def _report(report_id: str, summary: str = "A summary.") -> dict[str, Any]:
    """Build a report row over the given id and fields."""
    return {"CRSReport": {"id": report_id, "summary": summary, "title": "T", "formats": []}}


def _transport(handler) -> httpx.MockTransport:
    """A mock transport serving the given handler."""
    return httpx.MockTransport(handler)


def _rows(output: Path) -> list[dict[str, Any]]:
    """Every row of the output JSONL."""
    return [json.loads(line) for line in output.read_text().splitlines() if line.strip()]


def test_a_response_carrying_a_different_id_is_not_a_success(tmp_path: Path) -> None:
    """Success is asserted positively, so a well-formed wrong answer fails.

    The failure this guards is the family's sharpest: a 200 with a valid body
    that is not the document asked for. Checking status, or checking for a
    known error string, passes it.
    """
    parquet = _parquet(tmp_path, ["R1"])
    output = tmp_path / "out.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_report("SOMETHING-ELSE"))

    run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    row = _rows(output)[0]
    assert row["status"] == "failed"
    assert "carries id" in row["error"]


def test_a_non_json_200_is_not_a_success(tmp_path: Path) -> None:
    """A challenge page or an HTML error served with status 200."""
    parquet = _parquet(tmp_path, ["R1"])
    output = tmp_path / "out.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>Just a moment...</html>", headers={"content-type": "text/html"})

    run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    assert _rows(output)[0]["status"] == "failed"


def test_a_403_aborts_the_run_rather_than_being_recorded(tmp_path: Path) -> None:
    """A refused key ends the run; it is never recorded per row and passed over."""
    parquet = _parquet(tmp_path, ["R1", "R2", "R3"])
    output = tmp_path / "out.jsonl"
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(403, json={"error": "denied"})

    with pytest.raises(CredentialRefusedError, match="access was refused"):
        run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    assert len(seen) == 1


def test_id_only_input_retries_failures_and_cannot_reuse_unversioned_success(tmp_path: Path) -> None:
    """ "Asked and got nothing" must stay distinct from "never asked".

    An ID-only input cannot establish that a previous success still describes
    the selected native revision, so neither row is permanently skipped.
    """
    parquet = _parquet(tmp_path, ["R1", "R2"])
    output = tmp_path / "out.jsonl"
    output.write_text(
        json.dumps({"reportId": "R1", "status": "ok"})
        + "\n"
        + json.dumps({"reportId": "R2", "status": "failed"})
        + "\n"
    )
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        rid = request.url.path.rsplit("/", 1)[-1]
        asked.append(rid)
        payload = _report(rid)
        payload["CRSReport"]["version"] = 15
        return httpx.Response(200, json=payload)

    run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    assert asked == ["R1", "R2"]
    rows = _rows(output)
    assert rows[0] == {"reportId": "R1", "status": "ok"}
    assert rows[-1]["version"] == 15


@pytest.mark.parametrize("version", [15, "15", 0, None])
def test_a_new_capture_preserves_the_native_version(tmp_path: Path, version: Any) -> None:
    """A new capture preserves the native version's value and type."""
    parquet = _parquet(tmp_path, ["R1"])
    output = tmp_path / "out.jsonl"
    payload = _report("R1")
    payload["CRSReport"]["version"] = version

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    row = _rows(output)[0]
    assert row["status"] == "ok"
    assert row["version"] == version
    assert type(row["version"]) is type(version)


def test_a_missing_version_stays_absent(tmp_path: Path) -> None:
    """A missing version stays absent from the row."""
    parquet = _parquet(tmp_path, ["R1"])
    output = tmp_path / "out.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_report("R1"))

    run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    row = _rows(output)[0]
    assert row["status"] == "ok"
    assert "version" not in row


def test_every_row_carries_the_source_it_was_drawn_from(tmp_path: Path) -> None:
    """A file whose rows came from two inputs cannot be reconciled afterwards."""
    parquet = _parquet(tmp_path, ["R1"])
    output = tmp_path / "out.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        rid = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=_report(rid))

    run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    assert _rows(output)[0]["sourceParquet"] == str(parquet)


def test_the_summary_is_recorded_with_its_length(tmp_path: Path) -> None:
    """The summary is recorded with its character length."""
    parquet = _parquet(tmp_path, ["R1"])
    output = tmp_path / "out.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_report("R1", summary="x" * 3500))

    run(parquet, output, api_key="k", delay_seconds=0.0, transport=_transport(handler))

    row = _rows(output)[0]
    assert row["status"] == "ok"
    assert row["summaryChars"] == 3500


def test_a_missing_key_name_refuses_rather_than_running_unauthenticated(tmp_path: Path) -> None:
    """A missing key name exits rather than running unauthenticated."""
    env = tmp_path / ".env"
    env.write_text("OTHER=1\n")

    with pytest.raises(SystemExit, match="API_GOV not found"):
        read_api_key(env, "API_GOV")


def test_a_recorded_error_does_not_carry_the_credential(tmp_path: Path) -> None:
    """The credential never reaches the data file, and so never a receipt.

    Not a hand-built string: this drives the real 404 path so the error text
    is whatever ``httpx.HTTPStatusError`` actually renders, which is the
    shape that leaked. congress.gov takes its key as a query *parameter*, and
    that exception renders the full request URL, so the unmodified message
    carries the key into the row -- as it did for ``R43434`` on 2026-09-07,
    and from there into a receipt that printed 120 characters of it.
    """
    secret = "DEADBEEF" * 5  # 40 chars, the length congress.gov issues
    parquet = _parquet(tmp_path, ["R43434"])
    output = tmp_path / "out.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        assert secret in str(request.url), "the key must really be on the wire"
        return httpx.Response(404, json={"error": "not found"})

    run(parquet, output, api_key=secret, delay_seconds=0.0, transport=_transport(handler))

    row = _rows(output)[0]
    assert row["status"] == "failed"
    assert secret not in row["error"]
    assert secret not in output.read_text()
    # Redacted, not merely truncated away: the error stays useful, and the
    # marker survives the 120-character window a receipt prints.
    assert "api_key=<redacted>" in row["error"]
    assert "404" in row["error"]
    assert "api_key=<redacted>" in row["error"][:120]


@pytest.mark.parametrize("credential_form", ["exact-key", "request-url", "nested-query"])
def test_retry_log_scrubs_credentials_even_when_the_next_attempt_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    credential_form: str,
) -> None:
    """The retry log scrubs credentials even when the next attempt succeeds, including the nested URL form."""
    from spicy_docs.transport import retry

    # Cross the diagnostic bound so truncating before scrubbing also fails.
    secret = "SYNTHETIC-CRS-" + "x" * 400
    other_secret = "SYNTHETIC-REDIRECT-" + "y" * 400
    parquet = _parquet(tmp_path, ["R1"])
    output = tmp_path / "out.jsonl"
    seen: list[httpx.Request] = []
    monkeypatch.setattr(retry.time, "sleep", lambda _: None)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.params["api_key"] == secret
        if len(seen) == 1:
            detail = {
                "exact-key": f"X-Api-Key: {secret}; endpoint=crsreport",
                "request-url": str(request.url),
                "nested-query": f"https://other.example.test/?api_key={other_secret}&format=json",
            }[credential_form]
            raise httpx.ConnectError(f"connection reset: {detail}", request=request)
        return httpx.Response(200, json=_report("R1"))

    assert run(parquet, output, api_key=secret, delay_seconds=0.0, transport=_transport(handler)) == 0
    assert len(seen) == 2
    (row,) = _rows(output)
    assert row["status"] == "ok" and row["reportId"] == "R1"
    assert "error" not in row  # No outer error-row scrub runs on this path.
    log = capsys.readouterr().err
    assert "SYNTHETIC-" not in log + output.read_text()
    assert f"retry 1/{retry.MAX_HTTP_ATTEMPTS - 1}" in log
    assert "ConnectError: connection reset:" in log
    if credential_form == "exact-key":
        assert "X-Api-Key: <redacted>; endpoint=crsreport" in log
    else:
        assert "api_key=<redacted>&format=json" in log


def test_the_scrub_removes_a_key_it_was_not_handed(tmp_path: Path) -> None:
    """The pattern half, which the literal half cannot cover.

    A redirect to another keyed host, or a nested URL quoted inside a
    message, carries a credential this function was never told about.
    """
    from spicy_docs.transport.credentials import scrub_credential

    text = "GET https://other.example/v3/x?api_key=SOME-OTHER-SECRET&format=json failed"
    assert "SOME-OTHER-SECRET" not in scrub_credential(text, "the-configured-key")
    assert "api_key=<redacted>" in scrub_credential(text, "the-configured-key")
    # And a short or empty configured key must not scrub unrelated text away.
    assert scrub_credential("no credential here", "") == "no credential here"


def test_the_scrub_removes_the_configured_key_in_a_form_the_pattern_misses() -> None:
    """The literal half, which the pattern half cannot cover.

    Written because mutation said it was needed: deleting the literal pass
    left every other test in this file green, so the docstring's claim that
    both passes earn their place was unbacked. A credential does not only
    appear as ``api_key=<value>``. An upstream error body that echoes the key
    back, a header rendered into a message, or a redirect that moves it into
    the path all present it bare, and the query-parameter pattern matches
    none of those.
    """
    from spicy_docs.transport.credentials import scrub_credential

    secret = "DEADBEEF" * 5
    for carrier in (
        f"invalid credential: {secret}",
        f"X-Api-Key: {secret}",
        f"https://api.congress.gov/v3/{secret}/crsreport",
    ):
        assert secret not in scrub_credential(carrier, secret), carrier
        assert "<redacted>" in scrub_credential(carrier, secret), carrier


def test_every_key_is_scrubbed_through_a_nested_record_and_before_a_reason_is_cut() -> None:
    """A route holding a target token and a proxy credential scrubs both, in every string and key."""
    from spicy_docs.transport.credentials import REASON_CHARACTERS, failure_reason, scrub_record

    target, proxy = "target-token-value", "proxy-token-value"
    record = {"message": f"{target} then {proxy}", target: [(proxy, 7)], "url": "https://x.test/?api_key=abc"}
    assert scrub_record(record, target, proxy) == {
        "message": "<redacted> then <redacted>",
        "<redacted>": [["<redacted>", 7]],
        "url": "https://x.test/?api_key=<redacted>",
    }
    # The key straddles the cut: truncating first would leave its prefix standing.
    straddling = ValueError("x" * (REASON_CHARACTERS - len("ValueError: ") - 8) + target)
    reason = failure_reason(straddling, target)
    assert len(reason) == REASON_CHARACTERS and target[:8] not in reason


def test_revision_completion_reuses_unchanged_and_fetches_later_revision(tmp_path):
    path, output = tmp_path / "selected.parquet", tmp_path / "out.jsonl"
    asked, captures = [], []
    current = {
        "id": "R1",
        "updateDate": "2026-10-01T00:00:00Z",
        "currentVersion": 2,
        "summary": None,
        "authors": [],
        "relatedMaterials": [{"URL": "u"}],
        "unfamiliar": {"x": 1},
    }

    def handler(request):
        asked.append(request)
        return httpx.Response(200, json={"CRSReport": current})

    def selected():
        pq.write_table(
            pa.Table.from_pylist(
                [{"report_id": "R1", "update_date": current["updateDate"], "version": str(current["currentVersion"])}]
            ),
            path,
        )

    selected()
    for _ in range(2):
        run(path, output, api_key="secret", delay_seconds=0, transport=_transport(handler), capture=captures.append)
    assert len(asked) == 1
    assert "report" not in _rows(output)[0]  # Exact originals live in the supplied capture owner.
    assert _rows(output)[0]["summary"] is None and _rows(output)[0]["authors"] == []
    assert _rows(output)[0]["fieldStates"]["topics"] == "missing"
    assert json.loads(captures[0].body)["CRSReport"] == current
    assert "secret" not in captures[0].requested_url
    current = {**current, "updateDate": "2026-10-02T00:00:00Z", "currentVersion": 3}
    selected()
    run(path, output, api_key="secret", delay_seconds=0, transport=_transport(handler))
    assert len(asked) == 2


def test_revision_race_keeps_exact_answer_and_retries(tmp_path):
    from spicy_docs.sources.congress.crs_summaries import CrsRevisionMismatchError, fetch_one

    captures = []
    body = b'{"CRSReport":{"id":"R1","updateDate":"2026-10-02T00:00:00Z","currentVersion":3}}'
    with (
        httpx.Client(
            transport=_transport(
                lambda r: httpx.Response(200, content=body, headers={"content-type": "application/json"})
            )
        ) as client,
        pytest.raises(CrsRevisionMismatchError),
    ):
        fetch_one(client, "R1", "secret", update_date="2026-10-01T00:00:00Z", version=2, capture=captures.append)
    assert captures[0].body == body


@pytest.mark.parametrize("echo", [False, True])
def test_cli_retains_exact_original_and_refuses_credential_echo_before_storage(tmp_path, monkeypatch, echo):
    from spicy_docs.sources.congress import crs_summaries as module
    from spicy_docs.transport.captured import CapturedBodyResponse

    secret = "secret-main-key"
    env = tmp_path / ".env"
    env.write_text(f"API_GOV={secret}\n")
    body = b'{  "CRSReport" : {"id":"R1", "unfamiliar":true} }\n'
    if echo:
        body = body.replace(b"true", json.dumps(secret).encode())
    raw = tmp_path / "raw"

    def fake_run(*args, **kwargs):
        kwargs["capture"](
            CapturedBodyResponse(
                requested_url="https://api.congress.gov/v3/crsreport/R1?format=json",
                resolved_url="https://api.congress.gov/v3/crsreport/R1?format=json",
                status_code=200,
                content_type="application/json",
                observed_at="2026-11-06T00:00:00Z",
                body=body,
            )
        )
        return 0

    monkeypatch.setattr(module, "run", fake_run)
    args = [
        "--report-parquet",
        str(tmp_path / "input.parquet"),
        "--output",
        str(tmp_path / "out.jsonl"),
        "--env-file",
        str(env),
        "--raw-root",
        str(raw),
    ]
    if echo:
        with pytest.raises(CredentialRefusedError, match="credential-bearing"):
            module.main(args)
        assert not list(raw.rglob("*"))
    else:
        assert module.main(args) == 0
        import hashlib

        digest = hashlib.sha256(body).hexdigest()
        assert (raw / "objects/sha256" / digest[:2] / digest).read_bytes() == body


def test_streamed_detail_stops_at_byte_bound_before_parsing_or_claiming_complete_capture(monkeypatch):
    from spicy_docs.sources.congress import crs_summaries as module

    monkeypatch.setattr(module, "MAX_DETAIL_BYTES", 8)
    chunks_read = []

    class Stream(httpx.SyncByteStream):
        def __iter__(self):
            for chunk in (b"12345", b"67890", b"not read"):
                chunks_read.append(chunk)
                yield chunk

    captures = []
    with (
        httpx.Client(
            transport=_transport(
                lambda r: httpx.Response(200, stream=Stream(), headers={"content-type": "application/json"})
            )
        ) as client,
        pytest.raises(ValueError, match="byte bound"),
    ):
        module.fetch_one(client, "R1", "secret", capture=captures.append)
    assert chunks_read == [b"12345", b"67890"] and captures == []


def test_capture_failure_stops_before_recording_success_or_asking_another_report(tmp_path):
    from spicy_docs.sources.congress.crs_summaries import CrsCaptureError

    parquet = _parquet(tmp_path, ["R1", "R2"])
    output = tmp_path / "out.jsonl"
    asked = []

    def handler(request):
        asked.append(request)
        return httpx.Response(200, json=_report("R1"))

    def failed_retention(response):
        raise OSError("Raw archive unavailable")

    with pytest.raises(CrsCaptureError, match="Cannot retain CRS detail original"):
        run(parquet, output, api_key="secret", delay_seconds=0, transport=_transport(handler), capture=failed_retention)
    assert len(asked) == 1 and _rows(output) == []


@pytest.mark.parametrize(
    "version, fields", [(None, {}), (None, {"currentVersion": None}), ("", {"currentVersion": ""})]
)
def test_unknown_versions_cannot_establish_matching_revision(version, fields):
    from spicy_docs.sources.congress.crs_summaries import CrsRevisionMismatchError, match_revision

    report = {"id": "R1", "updateDate": "2026-10-01T00:00:00Z", **fields}
    with pytest.raises(CrsRevisionMismatchError, match="stated publication version"):
        match_revision(report, report["updateDate"], version)
