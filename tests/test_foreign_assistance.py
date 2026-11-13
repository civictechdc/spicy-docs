"""Retained native cells, full-release replay, and whole-input refusal controls."""

import csv
import hashlib
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher, SourceNativeReleaseReader
from spicy_docs.sources.foreign_assistance import (
    COLUMNS,
    DICTIONARY_URL,
    SUMMARY_URL,
    ForeignAssistanceError,
    summary_records,
)
from spicy_docs.sources.foreign_assistance_profile import FOREIGN_ASSISTANCE_PROFILE, iter_retained_pages
from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from tests.releases.fixtures import IMPLEMENTATION_ID, PRODUCER

FIXTURE = Path(__file__).parent / "fixtures/foreign_assistance/country-summary.csv"


def scope(body):
    return {
        "capture": {
            "request_url": SUMMARY_URL,
            "response_sha256": "sha256:" + hashlib.sha256(body).hexdigest(),
            "observed_at": "2026-11-13T11:37:29Z",
            "byte_size": len(body),
        },
        "dictionary_capture": {
            "request_url": DICTIONARY_URL,
            "response_sha256": "sha256:" + "d" * 64,
            "observed_at": "2026-11-13T11:37:30Z",
            "byte_size": 100,
        },
    }


def publish(tmp, body):
    selected = scope(body)
    blobs = LocalSourceNativeBlobStore(tmp / "blobs")
    blobs.put_blob(selected["capture"]["response_sha256"], len(body), (body,))
    published = SourceNativeReleasePublisher(
        FOREIGN_ASSISTANCE_PROFILE,
        blob_store=blobs,
        clock=lambda: datetime(2026, 11, 13, 12, tzinfo=UTC),
    ).publish(
        iter_retained_pages(selected, blob_source=blobs),
        destination=tmp / "release",
        build=SourceNativeReleaseBuild(query_scope=selected, producer=PRODUCER, started_at="2026-11-13T11:00:00Z"),
    )
    return SourceNativeReleaseReader(
        LocalMemberSource(published.root),
        profile=FOREIGN_ASSISTANCE_PROFILE,
        blob_source=blobs,
        expected_pin=published.artifact.pin,
        accepted_verifier_implementation_ids=frozenset({IMPLEMENTATION_ID}),
    )


def encode(rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerows(rows)
    return out.getvalue().encode()


def test_original_excerpt_replays_every_cell_and_coordinate(tmp_path, monkeypatch):
    from spicy_docs.sources import foreign_assistance_profile

    monkeypatch.setattr(foreign_assistance_profile, "MAX_PAGE_RECORDS", 2)
    body = FIXTURE.read_bytes()
    direct = list(summary_records(body, scope=scope(body)))
    reader = publish(tmp_path, body)
    actual = sorted((item["record"] for item in reader.iter_records()), key=lambda row: row["ordinal"])
    assert [{key: value for key, value in row.items() if key != "record_key"} for row in actual] == direct
    assert b"".join(reader.iter_evidence(scope(body)["capture"]["response_sha256"])) == body
    assert actual[0]["raw"]["Fiscal Year"] == "1976tq"
    assert any(row["raw"]["current_amount"] == "-1000" for row in actual)
    assert any(row["raw"]["Income Group Acronym"] == "NULL" for row in actual)
    assert reader.collection_outcome["publishedRecordCount"] == len(direct)


def test_header_only_is_observed_empty_and_two_captures_preserve_revisions(tmp_path):
    empty = publish(tmp_path / "empty", encode([COLUMNS]))
    assert list(empty.iter_records()) == []
    assert empty.collection_outcome["publishedRecordCount"] == 0
    body = FIXTURE.read_bytes()
    before = publish(tmp_path / "before", body)
    after = publish(tmp_path / "after", body.replace(b"24816840516", b"24816840517"))
    left = {x["sourceRecordId"]: x for x in before.iter_records()}
    right = {x["sourceRecordId"]: x for x in after.iter_records()}
    assert left.keys() == right.keys()
    changed = [key for key in left if left[key]["record"]["raw"] != right[key]["record"]["raw"]]
    assert len(changed) == 1
    assert before.pin != after.pin


@pytest.mark.parametrize(
    "defect", ["html", "encoding", "cut_row", "duplicate", "header", "measure", "period", "oversize"]
)
def test_source_risks_refuse_the_whole_input(tmp_path, defect):
    rows = list(csv.reader(io.StringIO(FIXTURE.read_text())))
    if defect == "html":
        body = b"<html>Request blocked</html>"
    elif defect == "encoding":
        body = FIXTURE.read_bytes() + b"\xff"
    else:
        if defect == "cut_row":
            rows[-1].pop()
        elif defect == "duplicate":
            rows.append(rows[1])
        elif defect == "header":
            rows[0][-1] = "future_measure"
        elif defect == "measure":
            rows[-1][7] = "Obligations"
        elif defect == "period":
            rows[-1][8] = "2024.0"
        elif defect == "oversize":
            rows[-1][1] = "x" * 9000
        body = encode(rows)
    with pytest.raises((ForeignAssistanceError, ValueError)):
        publish(tmp_path, body)
    assert not (tmp_path / "release/artifact.json").exists()


def test_native_non_iso_codes_quoted_multiline_and_blank_cells_survive():
    row = [
        "CS-KM",
        'Kosovo,\nquoted "name"',
        "2",
        "Europe and Eurasia",
        "NULL",
        "NULL",
        "2",
        "Obligations",
        "2024",
        "",
        "NULL",
    ]
    body = encode([COLUMNS, row])
    (actual,) = summary_records(body, scope=scope(body))
    assert list(actual["raw"].values()) == row
    assert actual["source_locator"]["line_start"] == 2
    assert actual["source_locator"]["line_end"] == 3
    bad = scope(body)
    bad["capture"]["response_sha256"] = "sha256:" + "f" * 64
    with pytest.raises(ForeignAssistanceError, match="digest"):
        list(summary_records(body, scope=bad))
