# FARA production bulk observations

`sources.fara` reads explicit native registration numbers from DOJ's production
registrant, foreign-principal and filing-document exports. `acquire_export`
delegates to `BoundedAcquirer`; the application retains responses through
`CaptureEvidence` and `CentralRawArchiveStore`. It selects the cohort and the
filing PDFs. No e-filing template, development endpoint or name search supplies
this dataset.

Use `fara_scope(capture, kind, registration_numbers)` to bind the exact request
URL, original SHA-256, byte size and capture timestamp. Then pass
`FARA_PROFILE` and `iter_retained_pages` from `sources.fara_profile` to the
ordinary source publisher. `verify_source_native_release` reconstructs the
same selected observations from the originals. A release covers one export;
separate export captures do not establish an atomic publisher release.

The reader visits the entire selected member and reports scanned, selected and
omitted observations. It retains repeated rows with different original ordinals.
An empty cohort result means observed-empty. A complete registrant/principal/
filing navigation requires all relevant export releases and an explicit account
of registrations without rows in each export.

Each observation carries canonical field labels in `fields`, original field
names in `native_fields`, and the original ZIP/member hashes and source
coordinates in `source_locator`. XML omissions stay absent in `native_fields`
and become null in the canonical field view; empty XML elements stay empty
strings. Unknown scalar XML fields survive. Duplicate fields, nested content,
changed roots, invalid identities, hash changes and malformed archives refuse.

The [publisher's production bulk page](https://efile.fara.gov/ords/fara/r/fara_ws/api/bulkdata)
offers Windows ANSI encoding. The retained production XML contains cp1252 bytes
but omits its encoding declaration. The adapter decodes that advertised encoding
before the shared XML scanner, records the choice, and retains the untouched
originals. Coordinates are original positional XPaths, never offsets into the
transformed parser input. A changed encoding declaration refuses. The CSV path
preserves literal cells and validates strict quoting; the November 13, 2026
production CSV exports contain malformed quoting and were refused. The XML
exports are the qualified input path.

Limits are explicit constants beside the reader: compressed original size,
expanded member size, member count, total row count and cohort size. Production
document URLs must identify the same native registration number. A link does
not establish downloaded bytes, a document's contents, or the identity of a
foreign principal. These exports supply no separate foreign-principal entity ID.
Observation IDs contain the export kind, original digest and ordinal; they are
not invented entity IDs. Historical filing metadata remains available regardless
of registration or principal termination dates. No financial/activity extraction,
OCR, current-activity finding or cross-source entity matching is performed.

The reuse review inspected
[`simonw/fara-datasette` at `0edfb0e`](https://github.com/simonw/fara-datasette/tree/0edfb0eb8164ee63906e662b2f169a29405d31d4)
and [`pipeworx-io/mcp-fara` at `80c972b`](https://github.com/pipeworx-io/mcp-fara/tree/80c972b273360db6b25b7108a2f8892ebd318e8c).
The former's importer assumes UTF-8, changes dates and ignores duplicate
registrants; its inspected tree declares no license. The latter is an MIT
licensed gateway wrapper and supplies no retained-original bulk parser. Neither
was copied or installed. This thin adapter reuses the maintained shared ZIP,
XML, acquisition and source-release code plus Python's standard library (PSF
license); no new parser dependency was introduced. The adapter revision is its
Git commit. Exact production excerpts and original pins are retained in
`tests/fixtures/fara/production-excerpts.json`.
