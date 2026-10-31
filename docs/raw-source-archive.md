# Retain original source bytes in one archive

Use `spicy_docs.storage.raw_archive.CentralRawArchiveStore` wherever an
acquisition needs the `SourceNativeBlobStore` interface. Select the root
explicitly or set `SPICYGOV_RAW_ROOT`; the default is
`~/Work/corpora/spicyregs/raw`. Under pytest the default is refused: a test
must pass a root or set `SPICYGOV_RAW_ROOT`, so no test writes synthetic
receipts into the shared archive.

The archive contains original bytes and acquisition receipts. Keep parsed
tables, run artifacts, indexes and application catalogs in their own output
directories. An acquisition receipt records what was requested or imported,
what was retained and what remains unknown. It does not establish publisher-wide
completeness.

```python
from pathlib import Path
from spicy_docs.storage.raw_archive import CentralRawArchiveStore

archive = CentralRawArchiveStore(Path("/data/spicygov/raw"))
# The acquisition already determined the expected original SHA-256 and length.
archive.put_blob(original_sha256, original_size, original_chunks)
archive.record_receipt(
    files=[
        {
            "sha256": original_sha256,
            "bytes": original_size,
            "source_url": source_url,
            "dataset_id": dataset_id,
            "period": None,  # A download date alone does not prove source coverage.
        }
    ],
    receipt=original_acquisition_receipt,
)
```

For a local import without an original receipt, provide a provisional receipt
that cites the source location and explicitly leaves unknown acquisition facts
unknown. Preserve dataset and period evidence when available; the store does
not infer them from a file name or timestamp. The caller must apply the existing
credential scrubber before recording request metadata. Failed or non-retaining
requests can use `files=[]` while keeping their acquisition receipt.

Original bytes use `objects/sha256/<first-two-digits>/<original-sha256>`.
Existing `.gz` objects are storage wrappers: `open()` returns the original bytes
and `describe_blob()` checks both stored and decoded identities. A gzip file
published by the source is an original file itself and is stored without this
extra suffix. `put_blob()` with an expected identity verifies and reuses either
existing representation without reading its input. For an identity learned
during capture, use `put_stream(chunks, max_bytes=...)`; it stages the bounded
stream and publishes only after the stream finishes. When the finished identity
already exists in either representation, the staged copy is discarded and the
existing object is reused, so a legacy `.gz` wrapper never gains a raw twin.
Both write methods return `SourceNativeBlobWrite`. A later receipt records the
source claim.

`describe_blob(digest, expected_size)` verification is bounded by the
expected size; `put_blob()`, `put_stream()` and receipts verify that way. A
`CompletedCapture` can open the archive directly and renew integrity during its
own bounded replay without a preliminary whole-file scan.

The original `snapshot.json` and gzip indexes remain a frozen base. New writes
publish canonical JSON under
`acquisitions/sha256/<first-two-digits>/<receipt-sha256>`. Each document has
`format: "spicygov-acquisition-1"`, original-object descriptors in `objects`,
source associations in `files`, and caller acquisition facts in `receipt`.
`files` carries `sha256`, `bytes` and the contained object path, with any native
dataset, version, period and provenance metadata supplied by the caller.

Objects become durable before their receipt is published. Conditional writes
and checksums prevent concurrent captures from replacing originals or creating
another copy of matching bytes. If a process stops before publishing its
receipt, the unclaimed object remains recoverable but establishes no acquired
coverage. Interrupted staging files remain under `.pending/`; verification
reports them without deleting them or attributing them to a dataset.

`retain_refused_response(error, store=archive, ...)` in
`spicy_docs.reading.refusals` accepts the archive, or any other
`SourceNativeBlobStore`, in place of a local blob directory. The retained facts
are the same; a response above `max_bytes` is refused with `BlobLimitError`
before anything is written.

A catalog can be rebuilt by replaying `iter_base_records(root, index_name)`
and `iter_acquisition_receipts(root)`. The latter yields `(receipt_path,
document)`, verifies the receipt's hash and checks its contained references.
An archive containing only new acquisitions does not need a base snapshot.

Run the metadata and reference check through the module CLI:

```sh
uv run --frozen python -m spicy_docs.storage.raw_archive verify --root /data/spicygov/raw
```

Add `--deep` to verify every original and stored checksum. The result names the
verification performed and reports uncommitted objects and pending files. These
commands read the archive without changing it. The archive root also keeps a
snapshot-pinned `verify.py` whose `verify` replays the acquisition receipts as
well as the base, checks every hash unless `--metadata-only`, and whose
`restore` copies one original out; the module command is the maintained
equivalent from this package.

`verify.py` stays the frozen reference: it is pinned with the snapshot and is
not edited, so it keeps holding one descriptor dict per original (about 1.08 KB
a row, about 3.8 GiB projected for the 2026-10 snapshot, ss-zznj). The module
command holds one packed entry per original instead and derives each object
path from its digest and encoding. The two differ on purpose for an object
file no receipt or base row declares: `verify.py` fails, the module command
reports it under `uncommitted_objects` and passes, because an original written
before its receipt is recoverable, not corrupt.

For a mirror, copy committed objects before acquisition receipts, then copy the
frozen base indexes and snapshot after their objects. Exclude `.pending/` and
generated catalogs. Retrying a copy is safe because content-addressed names
are immutable. Mirror the original relative paths so all receipt references
remain contained.
