"""Central original-byte retention, streamed capture, bounded verification, receipts and frozen-base replay."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from rulespec_artifacts import BlobIntegrityError, canonical_json_bytes

from spicy_docs.storage.blobs import SourceNativeBlobStore, iter_verified_blob
from spicy_docs.storage.publication import ImmutablePublicationError
from spicy_docs.storage.raw_archive import (
    CentralRawArchiveStore,
    default_raw_archive_root,
    iter_acquisition_receipts,
    iter_base_records,
    verify_archive,
)
from spicy_docs.transport.captured import CompletedCapture


def digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def put(store: CentralRawArchiveStore, body: bytes):
    return store.put_blob("sha256:" + digest(body), len(body), [body])


def commit(store: CentralRawArchiveStore, body: bytes, **metadata):
    return store.record_receipt(
        files=[{"sha256": digest(body), "bytes": len(body), **metadata}],
        receipt={"source_url": "https://publisher.example/source", "observed_at": None, "provisional": True},
    )


def write_index(root: Path, name: str, rows: list[dict]) -> str:
    payload = gzip.compress(b"".join(canonical_json_bytes(row) + b"\n" for row in rows), mtime=0)
    (root / name).write_bytes(payload)
    return digest(payload)


def replace_base_index(root: Path, name: str, rows: list[dict]) -> None:
    path = root / "snapshot.json"
    snapshot = json.loads(path.read_text())
    snapshot["indexes"][name] = write_index(root, name, rows)
    path.write_text(json.dumps(snapshot))


def base(root: Path, body: bytes) -> dict:
    store = CentralRawArchiveStore(root)
    put(store, body)
    descriptor = store.describe_blob(digest(body))
    rows_by_index = {
        "objects.jsonl.gz": [descriptor],
        "files.jsonl.gz": [{"sha256": digest(body), "bytes": len(body), "object": descriptor["object"]}],
        "receipts.jsonl.gz": [],
        "provisional-receipts.jsonl.gz": [],
    }
    indexes = {name: write_index(root, name, rows) for name, rows in rows_by_index.items()}
    (root / "snapshot.json").write_text(json.dumps({"objects": 1, "indexes": indexes}))
    return descriptor


def test_streaming_dedup_and_receipt_replay(tmp_path):
    store = CentralRawArchiveStore(tmp_path)
    assert isinstance(store, SourceNativeBlobStore)
    body = b"original publisher bytes\x00\xff"
    first = put(store, body)
    assert not first.reused and first.bytes_written == len(body)

    def forbidden():
        raise AssertionError("verified reuse should not consume another input stream")
        yield b""

    second = store.put_blob(first.blob_ref, len(body), forbidden())
    assert second.reused and second.bytes_written == 0
    receipt = commit(store, body, dataset_id="publisher/example", period="2025", period_basis="publisher-field")
    assert commit(store, body, dataset_id="publisher/example", period="2025", period_basis="publisher-field") == receipt
    [(path, document)] = list(iter_acquisition_receipts(tmp_path, verify_objects=True))
    assert path == tmp_path / receipt["object"]
    assert document["receipt"]["observed_at"] is None
    assert document["files"][0]["dataset_id"] == "publisher/example"
    assert document["files"][0]["period"] == "2025"
    assert b"".join(iter_verified_blob(store, first.blob_ref, len(body))) == body
    result = verify_archive(tmp_path, deep=True)
    assert result["objects"] == 1 and result["acquisition_receipts"] == 1
    assert not result["uncommitted_objects"] and not result["pending_files"]


def test_reuse_existing_gzip_wrapper_without_another_raw_copy(tmp_path):
    body = b"publisher XML " * 10000
    sha = digest(body)
    key = f"objects/sha256/{sha[:2]}/{sha}.gz"
    path = tmp_path / key
    path.parent.mkdir(parents=True)
    stored = gzip.compress(body, mtime=0)
    path.write_bytes(stored)
    store = CentralRawArchiveStore(tmp_path)
    result = put(store, body)
    assert result.reused and result.bytes_written == 0
    assert not path.with_suffix("").exists()
    descriptor = store.describe_blob(sha, len(body))
    assert descriptor["object"] == key and descriptor["stored_sha256"] == digest(stored)
    assert b"".join(iter_verified_blob(store, "sha256:" + sha, len(body))) == body
    commit(store, body)
    assert verify_archive(tmp_path, deep=True)["objects"] == 1
    with pytest.raises(BlobIntegrityError, match="exceeds"):
        store.describe_blob(sha, 2)


def test_publisher_gzip_is_not_implicitly_decoded(tmp_path):
    body = gzip.compress(b"publisher content", mtime=0)
    store = CentralRawArchiveStore(tmp_path)
    put(store, body)
    with store.open(digest(body)) as stream:
        assert stream.read() == body
    assert store.describe_blob(digest(body))["encoding"] == "raw"


def test_base_and_additions_verify_without_rewriting_base(tmp_path):
    old, new = b"old source", b"new source"
    base(tmp_path, old)
    before = {p.name: p.read_bytes() for p in tmp_path.glob("*.gz")}
    store = CentralRawArchiveStore(tmp_path)
    put(store, new)
    commit(store, new)
    rows = list(iter_base_records(tmp_path, "files.jsonl.gz"))
    assert rows[0]["sha256"] == digest(old)
    result = verify_archive(tmp_path, deep=True)
    assert result["objects"] == 2 and result["base_records"] == 1
    assert before == {p.name: p.read_bytes() for p in tmp_path.glob("*.gz")}
    with (tmp_path / "files.jsonl.gz").open("ab") as stream:
        stream.write(b"corrupt")
    with pytest.raises(BlobIntegrityError, match="snapshot"):
        list(iter_base_records(tmp_path, "files.jsonl.gz"))


def test_verify_derives_object_paths_from_digest_and_encoding(tmp_path):
    """Paths are not held: a wrapper beside a raw original is uncommitted, and a row naming it is unresolved."""
    body = b"raw original"
    descriptor = base(tmp_path, body)
    twin = tmp_path / (descriptor["object"] + ".gz")
    twin.write_bytes(gzip.compress(body, mtime=0))
    result = verify_archive(tmp_path)
    assert result["objects"] == 1 and result["base_records"] == 1
    assert result["uncommitted_objects"] == [descriptor["object"] + ".gz"]
    rows = [{"sha256": digest(body), "bytes": len(body), "object": descriptor["object"] + ".gz"}]
    replace_base_index(tmp_path, "files.jsonl.gz", rows)
    with pytest.raises(ValueError, match="unresolved original reference"):
        verify_archive(tmp_path)


def test_verify_rejects_conflicting_receipt_original_sizes(tmp_path):
    body = b"original in a gzip wrapper"
    sha = digest(body)
    wrapped = tmp_path / "objects" / "sha256" / sha[:2] / f"{sha}.gz"
    wrapped.parent.mkdir(parents=True)
    wrapped.write_bytes(gzip.compress(body, mtime=0))
    store = CentralRawArchiveStore(tmp_path)
    first = tmp_path / commit(store, body)["object"]

    # Keep the stored descriptor unchanged so shallow verification accepts each
    # receipt on its own. Only the claimed original length differs.
    document = json.loads(first.read_bytes())
    document["objects"][0]["bytes"] += 1
    document["files"][0]["bytes"] += 1
    payload = canonical_json_bytes(document)
    other_sha = digest(payload)
    second = first.parent.parent / other_sha[:2] / other_sha
    second.parent.mkdir(exist_ok=True)
    second.write_bytes(payload)

    assert {path for path, _ in iter_acquisition_receipts(tmp_path)} == {first, second}
    with pytest.raises(BlobIntegrityError, match="^conflicting retained original descriptions$"):
        verify_archive(tmp_path)


@pytest.mark.parametrize(
    ("index", "sha_field"),
    [
        ("files.jsonl.gz", "sha256"),
        ("receipts.jsonl.gz", "raw_sha256"),
        ("provisional-receipts.jsonl.gz", "raw_sha256"),
    ],
)
def test_verify_rejects_base_receipt_outside_verified_originals(tmp_path, index, sha_field):
    body, receipt = b"indexed original", b"unindexed receipt bytes"
    descriptor = base(tmp_path, body)
    store = CentralRawArchiveStore(tmp_path)
    put(store, receipt)
    row = {
        sha_field: digest(body),
        "bytes": len(body),
        "object": descriptor["object"],
        "receipt_object": store.describe_blob(digest(receipt))["object"],
    }
    replace_base_index(tmp_path, index, [row])

    with pytest.raises(ValueError, match=rf"^unresolved acquisition receipt in {re.escape(index)}$"):
        verify_archive(tmp_path)


def test_failed_or_interrupted_acquisitions_make_no_false_file_claim(tmp_path):
    store = CentralRawArchiveStore(tmp_path)

    def interrupted():
        yield b"some"
        raise OSError("interrupted transfer")

    with pytest.raises(OSError, match="interrupted"):
        store.put_blob("sha256:" + digest(b"some body"), 9, interrupted())
    assert not list(iter_acquisition_receipts(tmp_path))
    assert not list((tmp_path / ".pending").iterdir())
    body = b"fully written before receipt failure"
    put(store, body)
    with pytest.raises(FileNotFoundError):
        commit(store, b"not actually retained")
    result = verify_archive(tmp_path)
    assert result["objects"] == 0 and len(result["uncommitted_objects"]) == 1
    store.record_receipt(files=[], receipt={"event": "request-failed", "status_code": 502, "message": "redacted"})
    [(_path, receipt)] = list(iter_acquisition_receipts(tmp_path))
    assert receipt["objects"] == receipt["files"] == []
    assert receipt["receipt"]["status_code"] == 502


def test_concurrent_writers_share_bytes_and_receipt(tmp_path):
    body = b"a source file" * 10000

    def write(_):
        store = CentralRawArchiveStore(tmp_path)
        put(store, body)
        return commit(store, body)

    with ThreadPoolExecutor(max_workers=8) as pool:
        receipts = list(pool.map(write, range(16)))
    assert len({row["sha256"] for row in receipts}) == 1
    result = verify_archive(tmp_path, deep=True)
    assert result["objects"] == result["acquisition_receipts"] == 1
    assert result["pending_files"] == []


@pytest.mark.parametrize("component", ["objects", "shard", "file"])
def test_reject_symlinks_in_object_paths(tmp_path, component):
    root, external = tmp_path / "archive", tmp_path / "external"
    store = CentralRawArchiveStore(root)
    external.mkdir()
    body = b"source bytes"
    sha = digest(body)
    if component == "objects":
        (root / "objects").symlink_to(external, target_is_directory=True)
    else:
        (root / "objects/sha256").mkdir(parents=True)
        shard = root / "objects/sha256" / sha[:2]
        if component == "shard":
            shard.symlink_to(external, target_is_directory=True)
        else:
            shard.mkdir()
            (external / "original").write_bytes(body)
            (shard / sha).symlink_to(external / "original")
    with pytest.raises((ValueError, OSError)):
        put(store, body)
    assert not (external / sha[:2]).exists()


def test_reject_nonordinary_files_without_blocking_and_bad_identities(tmp_path):
    store = CentralRawArchiveStore(tmp_path)
    body = b"source"
    sha = digest(body)
    directory = tmp_path / "objects/sha256" / sha[:2]
    directory.mkdir(parents=True)
    os.mkfifo(directory / sha)
    with pytest.raises(BlobIntegrityError, match="ordinary"):
        put(store, body)
    for invalid in ("../escape", "sha256:" + "a" * 63, "A" * 64):
        with pytest.raises(ValueError, match="SHA-256"):
            store.put_blob(invalid, 0, [])


def test_changed_or_corrupt_object_cannot_be_committed(tmp_path):
    store = CentralRawArchiveStore(tmp_path)
    body = b"retained"
    put(store, body)
    path = tmp_path / store.describe_blob(digest(body))["object"]
    path.write_bytes(b"tampered")
    with pytest.raises(BlobIntegrityError, match="original identity"):
        commit(store, body)
    assert not list(iter_acquisition_receipts(tmp_path))


def test_reader_rejects_root_replacement(tmp_path):
    root = tmp_path / "archive"
    store = CentralRawArchiveStore(root)
    body = b"retained"
    put(store, body)
    root.rename(tmp_path / "old")
    root.mkdir()
    with pytest.raises(BlobIntegrityError, match="root changed"):
        store.describe_blob(digest(body))


def test_reader_rejects_shard_replacement_during_read(tmp_path):
    store = CentralRawArchiveStore(tmp_path)
    body = b"retained"
    put(store, body)
    path = tmp_path / store.describe_blob(digest(body))["object"]
    with pytest.raises(BlobIntegrityError, match="changed while"), store.open(digest(body)) as stream:
        assert stream.read() == body
        path.parent.rename(path.parent.with_name("replaced"))
        path.parent.mkdir()
        path.write_bytes(body)


def test_receipt_scan_refuses_symlink_ancestors(tmp_path):
    root, outside = tmp_path / "raw", tmp_path / "outside"
    CentralRawArchiveStore(root)
    (outside / "sha256").mkdir(parents=True)
    (root / "acquisitions").symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        list(iter_acquisition_receipts(root))


def test_read_only_open_and_environment_selection(tmp_path, monkeypatch):
    monkeypatch.setenv("SPICYGOV_RAW_ROOT", str(tmp_path))
    assert default_raw_archive_root() == tmp_path
    store = CentralRawArchiveStore(create=False)
    assert list(tmp_path.iterdir()) == []
    assert list(iter_acquisition_receipts(tmp_path)) == []
    with pytest.raises(ValueError, match="read-only"):
        put(store, b"x")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("setting", [None, ""])
def test_tests_cannot_fall_back_to_the_shared_archive(monkeypatch, setting):
    if setting is None:
        monkeypatch.delenv("SPICYGOV_RAW_ROOT", raising=False)
    else:
        monkeypatch.setenv("SPICYGOV_RAW_ROOT", setting)
    with pytest.raises(RuntimeError, match="SPICYGOV_RAW_ROOT"):
        default_raw_archive_root()
    with pytest.raises(RuntimeError, match="SPICYGOV_RAW_ROOT"):
        CentralRawArchiveStore(create=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    assert default_raw_archive_root() == Path.home() / "Work/corpora/spicyregs/raw"


def test_corrupt_receipt_is_refused(tmp_path):
    store = CentralRawArchiveStore(tmp_path)
    put(store, b"x")
    receipt = commit(store, b"x")
    path = tmp_path / receipt["object"]
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(BlobIntegrityError, match="receipt differs"):
        list(iter_acquisition_receipts(tmp_path))


@pytest.mark.parametrize("key", ["../outside", "acquisitions/sha256/aa/" + "b" * 64, "/absolute"])
def test_receipt_keys_selection_and_validation(tmp_path, monkeypatch, key):
    store = CentralRawArchiveStore(tmp_path)
    put(store, b"x")
    put(store, b"y")
    first = commit(store, b"x")
    second = commit(store, b"y")
    selected = list(iter_acquisition_receipts(tmp_path, receipt_keys=[second["object"]]))
    assert [doc["receipt_object"] for _path, doc in selected] == [second["object"]]
    assert list(iter_acquisition_receipts(tmp_path, receipt_keys=[])) == []
    with pytest.raises(ValueError, match="selected acquisition receipt keys"):
        list(iter_acquisition_receipts(tmp_path, receipt_keys=[first["object"], first["object"]]))
    monkeypatch.setattr(CentralRawArchiveStore, "open_member", lambda *a: pytest.fail("Opened unsafe key"))
    with pytest.raises(ValueError, match="selected acquisition receipt keys"):
        list(iter_acquisition_receipts(tmp_path, receipt_keys=[key]))


def stored_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()]


def test_streamed_capture_publishes_after_exhaustion_and_replays(tmp_path):
    store = CentralRawArchiveStore(tmp_path)
    body = b"exact raw capture"

    def interrupted():
        yield body[:4]
        raise ConnectionError("transfer interrupted")

    with pytest.raises(ConnectionError):
        store.put_stream(interrupted(), max_bytes=len(body))
    with pytest.raises(ImmutablePublicationError, match="bound"):
        store.put_stream([body[:4], body[4:]], max_bytes=4)
    assert stored_files(tmp_path) == []
    result = store.put_stream([body[:4], body[4:]], max_bytes=len(body))
    assert result.blob_ref == "sha256:" + digest(body) and not result.reused
    assert store.put_stream([body], max_bytes=len(body)).reused
    assert stored_files(tmp_path) == [tmp_path / "objects/sha256" / digest(body)[:2] / digest(body)]
    capture = CompletedCapture(
        source=store,
        sha256=result.blob_ref,
        byte_size=result.byte_size,
        capture_id="0" * 32,
        publisher_id="fixture",
        evidence_policy="full",
        parser_version="fixture",
        policy_decision_id="fixture",
        content_encoding="identity",
        _failure=RuntimeError,
    )
    assert b"".join(capture.iter_bytes()) == body
    # Streamed bytes stay unclaimed until the separate acquisition receipt.
    assert not list(iter_acquisition_receipts(tmp_path))


def test_streamed_capture_reuses_gzip_wrapper_without_another_raw_copy(tmp_path):
    body = b"publisher XML " * 10000
    sha = digest(body)
    path = tmp_path / "objects/sha256" / sha[:2] / (sha + ".gz")
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress(body, mtime=0))
    store = CentralRawArchiveStore(tmp_path)
    result = store.put_stream([body[:7], body[7:]], max_bytes=len(body))
    assert result.reused and result.blob_ref == "sha256:" + sha and result.byte_size == len(body)
    assert stored_files(tmp_path) == [path]
