"""The two owner APIs behind retained captures: unknown-identity streaming and renewed-integrity replay."""

import hashlib
from contextlib import contextmanager

import pytest
from rulespec_artifacts import LocalMemberSource

from spicy_docs.storage.blobs import LocalSourceNativeBlobStore
from spicy_docs.transport.captured import CompletedCapture

BODY = b"retained raw response bytes"
DIGEST = "sha256:" + hashlib.sha256(BODY).hexdigest()


class PinnedBlobs:
    """Open pinned files without a preliminary whole-file scan, counting the bytes a replay reads."""

    def __init__(self, store):
        self.store, self.members, self.bytes_read = store, LocalMemberSource(store.root), 0

    @property
    def path(self):
        return self.store.root / "sha256" / DIGEST.removeprefix("sha256:")

    @contextmanager
    def open(self, blob_ref):
        with self.members.open("sha256/" + blob_ref.removeprefix("sha256:")) as stream:
            yield self.Counted(stream, self)

    class Counted:
        def __init__(self, stream, owner):
            self.stream, self.owner = stream, owner

        def read(self, size):
            chunk = self.stream.read(size)
            self.owner.bytes_read += len(chunk)
            return chunk


def test_put_stream_publishes_only_a_complete_stream(tmp_path):
    store = LocalSourceNativeBlobStore(tmp_path / "blobs")

    def interrupted():
        yield BODY[:5]
        raise ConnectionError("stream broke")

    with pytest.raises(ConnectionError, match="stream broke"):
        store.put_stream(interrupted(), max_bytes=len(BODY))
    assert not list((store.root / "sha256").glob("*"))
    assert not list((store.root / ".pending").iterdir())

    first = store.put_stream(iter([BODY[:5], BODY[5:]]), max_bytes=len(BODY))
    assert (first.blob_ref, first.byte_size, first.reused) == (DIGEST, len(BODY), False)
    assert store.put_stream(iter([BODY]), max_bytes=len(BODY)).reused is True


@pytest.mark.parametrize("replaced", [b"X" * len(BODY), BODY + b"x" * 1_000_000], ids=["same-size", "grown"])
def test_completed_capture_replays_exact_bytes_and_renews_integrity(tmp_path, replaced):
    store = LocalSourceNativeBlobStore(tmp_path / "blobs")
    store.put_stream(iter([BODY]), max_bytes=len(BODY))
    blobs = PinnedBlobs(store)
    capture = CompletedCapture(
        source=blobs,
        sha256=DIGEST,
        byte_size=len(BODY),
        capture_id="0" * 32,
        publisher_id=None,
        evidence_policy="full",
        parser_version="test",
        policy_decision_id="test",
        content_encoding="identity",
        _failure=lambda message: RuntimeError(message),
    )
    assert b"".join(capture.iter_bytes()) == BODY
    assert blobs.bytes_read == len(BODY)

    blobs.bytes_read = 0
    blobs.path.chmod(0o600)
    blobs.path.write_bytes(replaced)
    with pytest.raises(RuntimeError, match="integrity"):
        b"".join(capture.iter_bytes())
    # Size and SHA-256 are checked by this bounded replay itself, never after reading a grown file whole.
    assert blobs.bytes_read <= len(BODY) + 1
