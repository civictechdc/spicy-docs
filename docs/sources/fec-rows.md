# Publish rows from retained FEC originals

`FEC_POSITIONAL_ROWS_PROFILE` publishes the complete positional records of one
retained original or explicitly selected ZIP member. It uses the existing source
publisher, immutable format and verified blob store. Originals remain separate;
the release stores row metadata and source references.

This core-only interface makes no network requests. Use the existing acquisition
API and [bulk file inventories](fec-bulk.md) to retain originals and select a
member first. Releasing a selected member does not establish archive-wide row
coverage, a complete cycle or a complete financial population.

## Select the input syntax

```python
from spicy_docs.source_native import SourceNativeReleaseBuild, SourceNativeReleasePublisher
from spicy_docs.sources.fec.row_profile import (
    FEC_POSITIONAL_ROWS_PROFILE,
    iter_retained_positional_rows,
    positional_row_scope,
)

# capture is the retained original's acquisition description.
scope = positional_row_scope(
    capture,
    member={"ordinal": 0, "name": "ccl.txt"},
    format="delimited",
    encoding="utf-8",
    delimiter="|",
    quoting="literal",
    max_records_per_page=1000,
)
published = SourceNativeReleasePublisher(FEC_POSITIONAL_ROWS_PROFILE, blob_store=output_blobs).publish(
    iter_retained_positional_rows(scope, blob_source=originals),
    build=SourceNativeReleaseBuild(query_scope=scope, producer=producer, started_at=started_at),
    destination=destination,
)
```

The capture requires `requestUrl`, `observedAt`, `responseSha256`, `byteSize` and
`representation` (`zip` or `opaque`). Available acquisition headers and optional
`objectKey` stay in scope. URLs must be official and credential-free. Pins establish
retained-byte identity; caller metadata does not independently authenticate a
publisher or establish a complete response without a source witness.

Use `member=None` for an opaque original. ZIP selection requires both the exact
central-directory ordinal and full name, so repeated names remain distinguishable.
Directories cannot supply rows. Other members remain in the exact ZIP.

For CSV use `delimiter=","` and `quoting="csv"`. Literal mode preserves quote
characters and supports comma, pipe, tab or ASCII file separator. Encoding must be
explicitly `utf-8`, `latin-1` or `cp1252`; parsing never restarts with a guessed
encoding. Choose it with `filing_encoding` (strict UTF-8, then strict cp1252, else
refuse). A declaration that would read different text from that choice refuses
when the stream is exhausted, so no release completes; latin-1 agrees only as a
recorded override where cp1252 refuses, or where it reads identical text. A stream
ending inside a quoted record raises `TruncatedRecordError` with its byte range.
To parse a native `.fec` filing, select `format="fec"` and omit delimiter
and quoting. The existing filing parser reads syntax/version from its header.

## Preserve source meaning

The output includes headers, blank records, unknown filing types and repeated
contents. Values remain strings: leading zeros, decimal spellings, empty fields
and quoted multiline text survive. Delimited rows keep an ordered field array;
filings retain their existing positional field indexes. Header/dictionary mapping
is separate, through the [filing-field API](fec-filing-fields.md) or the retained
bulk companion. No financial column names or data types are guessed.

Each observation has an original digest, member selection and record ordinal.
Byte offsets and lengths refer to the **decoded selected stream**, with that
stream's digest and encoding. Two identical rows remain distinct observations.
These identities do not assert a transaction, committee or filing identity;
native identifiers remain literal source fields.

Filing narrative bodies remain byte/field references through the existing parser.
For a direct `.fec` original, the existing `filing_body` resolver can use those
references. For a ZIP member, open the identified original/member once, verify its
decoded digest and resolve ranges within that stream; its decoded digest does not
imply a separately stored blob. Keep the containing record's member reference
with each body pointer. Do not repeatedly reopen/hash a whole archive per body.

`reader.iter_records()` streams admitted metadata. `reader.iter_evidence(ref)`
streams the exact original and verifies it on exhaustion. The shared lifecycle
keeps the original open while producing/replaying bounded pages, checks declared
page order and terminal state, and refuses omitted or extra pages. One original
is one evidence blob even when it yields many acquisition pages. Failed parsing
produces no partial successful release.

## Resource and qualification limits

Pages contain at most 1,000 records and 1 MiB of serialized response data. The
caller may lower the record count. Each parsed input record is bounded at 128 KiB;
bracketed filing bodies retain the existing line-bounded reference behavior.
Originals, ZIP inventories, member counts and decoded bytes use the existing
[bulk inspection ceilings](fec-bulk.md#bounds-and-refusal-behavior). These limits
are controls, not demonstrated production capacity.

Publication and replay each keep one original open across all its pages. The
existing disk index sorts observations in O(R log R) work for R rows. ZIP integrity
inspection decodes every member, then parsing reads the selected member again.
Nonseekable ZIP providers spool once to disk. Separate releases for many members
repeat archive verification; efficient multi-member batch publication remains open.
Storage and admission also perform their own integrity reads.

[Qualification evidence](</Users/mikewolfd/Work/corpora/supply-2026-09-02/receipts/fec-row-release-2026-09-15/README.md>)
covers retained delimited data and raw filing records, known-answer controls,
stream lifetime, independent replay and an installed core-only wheel. Field-name
mapping, financial interpretation, database restoration, amendment selection,
downstream adoption and population backfills retain their separate status.

## The committee master

`spicy_docs.sources.fec.committee_master` reads the bulk committee master directly,
without a release: one `cm<yy>.zip` per two-year cycle from 1980, each holding only
`cm.txt`, pipe-delimited with no header and literal quotes. `committee_master_url(cycle)`
names each file. `iter_committee_master_rows` opens the retained ZIP and
`cm_header_file.csv` by digest through a verifying blob source, holds each to its
stated size, and refuses a header other than the 15 fields it maps. It yields each
row keyed by those fields, with the member's sha256 and the row's byte coordinates,
and refuses a capture of another cycle, a ZIP with any other member, an empty member,
a row of another width, and text that is not UTF-8 or literal pipe-delimited. The
`fec_committee_history` contract projects those rows, one per committee per cycle; a
blank field becomes NULL and a blank `CMTE_ID` refuses.

The rules rest on the 24 files of 1980-2026 fetched on 2026-09-27, pinned by digest
in [the measurement receipt](</Users/mikewolfd/Work/corpora/fork-execution-2026-09-21/committee-master-measure-2026-09-27/measure.json>):
every row has 15 fields, the highest byte is 0x7C, and the longest row is 408 bytes.
Quotes are data, so CSV quoting would change rows (a cm84 name is quoted whole). The
reader decodes UTF-8, as the retained `cm24` scope does, so a byte that is not UTF-8
refuses instead of changing characters.

The ZIP selection and the row split live once in `spicy_docs.sources.fec.delimited`,
shared with the positional row profile.

## Reuse complete archive verification within one local build

Wrap a group of retained row reads in
`spicy_docs.sources.fec.delimited.verified_archive_session()` when several
collections select members of the same large archive. The first inspection
checks every member's CRC and digest. The session retains only bounded inventory
metadata, and hashes each opened original before and after parsing before reusing
that metadata. Paths and claimed digests do not grant trust. Changed bytes,
member identities or stricter expansion bounds still refuse. Outside this
context, each read performs the original complete archive inspection.

The main individual-contribution member and its date-partitioned members remain
separate physical observations. A source-row overlap receipt can establish equal
multiplicity; it does not turn their combined count into a financial total or
apply the retained insertion/deletion files. Keep ambiguous source dictionaries
as explicit refusals and preserve every positional field, including trailing
empty fields. PostgreSQL archives use the separate
[retained PostgreSQL reader](fec-postgres.md).
