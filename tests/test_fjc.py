"""FJC exact-row replay, schema drift, repeated service and explicit transport refusal."""

import csv
import hashlib
import io
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.fjc import (
    EXPORT_URL,
    FjcError,
    acquire_snapshot,
    fjc_scope,
    snapshot_records,
    validate_download_url,
)
from spicy_docs.sources.fjc_profile import FJC_PROFILE, iter_retained_pages
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.download import BoundedAcquirer, HttpRefusal
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

RAW = (Path(__file__).parent / "fixtures/fjc/judges-excerpt.csv").read_bytes()


def scope(raw, observed="2026-11-13T11:37:19Z"):
    return fjc_scope(
        {
            "request_url": EXPORT_URL,
            "response_sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
            "byte_size": len(raw),
            "observed_at": observed,
        }
    )


def changed(raw=RAW, *, remove=None, extra=None, duplicate=False):
    rows = list(csv.reader(io.StringIO(raw.decode())))
    if remove:
        column = rows[0].index(remove)
        rows = [row[:column] + row[column + 1 :] for row in rows]
    if extra:
        rows = [rows[0] + [extra], *(row + [" literal unknown "] for row in rows[1:])]
    if duplicate:
        rows.append(rows[1])
    stream = io.StringIO(newline="")
    csv.writer(stream).writerows(rows)
    return stream.getvalue().encode()


def publish(tmp_path, raw=RAW):
    selected = scope(raw)
    blobs = LocalSourceNativeBlobStore(tmp_path / "blobs")
    blobs.put_blob(selected["capture"]["response_sha256"], len(raw), (raw,))
    published = SourceNativeReleasePublisher(
        FJC_PROFILE, blob_store=blobs, clock=lambda: datetime(2026, 11, 13, 12, tzinfo=UTC)
    ).publish(
        iter_retained_pages(selected, blob_source=blobs),
        destination=tmp_path / "release",
        build=SourceNativeReleaseBuild(query_scope=selected, producer=PRODUCER, started_at="2026-11-13T11:37:19Z"),
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(published.root),
        blob_source=blobs,
        profile=FJC_PROFILE,
        expected_pin=published.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


def test_retained_release_replays_literal_original_rows_and_native_coordinates(tmp_path, monkeypatch):
    from spicy_docs.sources import fjc_profile

    monkeypatch.setattr(fjc_profile, "MAX_PAGE_RECORDS", 1)
    reader = publish(tmp_path)
    rows = [item["record"] for item in reader.iter_records()]
    assert rows == list(snapshot_records(io.BytesIO(RAW), scope=scope(RAW)))
    assert [r["nid"] for r in rows] == ["1376996", "1390306", "1381271", "1386831"]
    assert rows[0]["fields"]["Appointing President (2)"] == "None (reassignment)"
    assert rows[0]["fields"]["Ayes/Nays (1)"] == "  "
    assert rows[1]["fields"]["Commission Date (1)"] == ""
    assert rows[1]["fields"]["Recess Appointment Date (1)"] == "1949-10-21"
    assert rows[2]["fields"]["Commission Date (2)"] == "1993-08-05"
    assert rows[2]["fields"]["Termination Date (1)"] == "1993-08-10"
    for row in rows:
        location = row["source_locator"]
        piece = RAW[location["byte_offset"] : location["byte_offset"] + location["byte_length"]]
        headers = next(csv.reader(io.StringIO(RAW.decode())))
        assert dict(zip(headers, next(csv.reader(io.StringIO(piece.decode()))), strict=True)) == row["fields"]
    assert b"".join(reader.iter_evidence(scope(RAW)["capture"]["response_sha256"])) == RAW
    assert reader.collection_outcome["publishedRecordCount"] == len(rows)


def test_added_columns_survive_and_header_only_is_explicit_empty(tmp_path):
    raw = changed(extra="Future native field")
    observations = list(snapshot_records(io.BytesIO(raw), scope=scope(raw)))
    assert observations[0]["fields"]["Future native field"] == " literal unknown "
    header = RAW[: RAW.index(b"\n") + 1]
    reader = publish(tmp_path, header)
    assert list(reader.iter_records()) == []
    assert reader.collection_outcome["publishedRecordCount"] == 0


@pytest.mark.parametrize(
    "raw",
    [
        changed(remove="Termination Date (1)"),
        changed(remove="jid"),
        changed(duplicate=True),
        RAW[:-20],
        b"<html>challenge</html>",
        changed(extra="Court Name (7)"),
    ],
)
def test_changed_missing_truncated_or_challenge_input_refuses_complete_release(tmp_path, raw):
    with pytest.raises((FjcError, ValueError)):
        publish(tmp_path, raw)
    assert not (tmp_path / "release" / "artifact.json").exists()


def test_duplicate_header_ragged_row_and_capture_size_refuse():
    for raw in (RAW.replace(b'"jid"', b'"nid"', 1), RAW.replace(b'"1376996",', b"", 1)):
        with pytest.raises(FjcError):
            list(snapshot_records(io.BytesIO(raw), scope=scope(raw)))
    with pytest.raises(FjcError, match="byte coverage"):
        list(snapshot_records(io.BytesIO(RAW), scope=scope(RAW + b" ")))


def test_credential_refusal_and_unexpected_redirect_do_not_become_empty(tmp_path):
    for status in (401, 403):
        with (
            BoundedAcquirer(
                validate_url=validate_download_url,
                transport=httpx.MockTransport(lambda request, status=status: httpx.Response(status)),
                max_requests=1,
            ) as client,
            pytest.raises(HttpRefusal),
        ):
            acquire_snapshot(client, store=tmp_path / str(status))
    with pytest.raises(FjcError):
        validate_download_url(EXPORT_URL + "?different=1")


def test_bounded_export_download_uses_official_url(tmp_path):
    with BoundedAcquirer(
        validate_url=validate_download_url,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=RAW)),
        max_requests=1,
    ) as client:
        result = acquire_snapshot(client, store=tmp_path)
    assert result["sha256"] == scope(RAW)["capture"]["response_sha256"]
