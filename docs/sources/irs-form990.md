# IRS Form 990 filings

`spicy_docs.sources.irs_form990` validates official IRS TEOS download URLs,
reads annual filing-index CSVs, and streams original return XML members directly
from official bulk ZIP archives without extracting archives to disk or retaining
whole-document XML DOMs in memory. It uses the shared bounded downloader,
standard-library ZIP reader (with streaming PKZIP method-9 / Deflate64 decoding
via `inflate64` for TEOS bulk archives such as `2026_TEOS_XML_05A.zip` and
`2026_TEOS_XML_05B.zip` that ship Enhanced Deflate members), and Expat-backed
safe XML scanner (`scan_xml`).
Downstream financial and schedule interpretation remains in SpicyRegs.

## Supported official URLs and discovery

`validate_url(url)` accepts only HTTPS URLs under
`https://apps.irs.gov/pub/epostcard/990/xml/{YYYY}/` whose directory year matches
the filename year across all official IRS TEOS naming patterns:

- Annual filing index: `index_{YYYY}.csv` (bounded to `MAX_INDEX_BYTES = 512 MiB`,
  `MAX_INDEX_ROWS = 5_000_000`)
- Monthly/batch TEOS ZIP: `{YYYY}_TEOS_XML_\d{2}[A-Z]\.zip`
- Corrective TEOS ZIP: `{YYYY}_TEOS_XML_CT\d+\.zip`
- Historical TEOS ZIP: `download990xml_{YYYY}_\d+\.zip`

Bulk archives are bounded to `MAX_ARCHIVE_BYTES = 5 GiB` and
`MAX_ARCHIVE_MEMBERS = 1_000_000` entries; individual return XML members are
bounded to `MAX_RETURN_BYTES = 32 MiB` and nesting depth `64`.

`parse_downloads_page(html_bytes)` extracts deduplicated, validated
`IRS990DownloadLink(year, kind, url)` tuples (`kind` in `{"index", "archive"}`)
from a retained copy of the IRS Form 990 Series Downloads HTML page, refusing
empty or challenge responses that contain no recognized official links. Callers
should never guess archive filenames.

## Streaming index and archive APIs

- **Annual filing index:** Use `iter_index_rows(stream, submission_year=...)` to
  stream every row with 1-based data row numbers (excluding the header), or
  `load_index_map(stream, submission_year=...)` to build a compact
  `OBJECT_ID`-keyed `IRS990IndexMap` supporting constant-time `RETURN_TYPE`
  lookups without materializing full dictionaries for skipped filings. Both
  validate the required columns, 18-digit `OBJECT_ID`, 9-digit `EIN`, and
  6-digit `TAX_PERIOD`, while preserving unknown columns in `native_index`.
  Identical duplicate `OBJECT_ID` index rows are counted in
  `duplicate_identical_rows` by default (configurable via
  `allow_duplicate_identical=False`); conflicting duplicates always refuse.
- **Single-return streaming XML scan:** `scan_form990_return(body, filing=..., locator=...)`
  uses `spicy_docs.reading.xml.scan_xml()` to verify root namespace
  (`http://www.irs.gov/efile`), explicit `returnVersion`, `ReturnHeader`
  identity (`Filer/EIN`, `ReturnTypeCd`, calendar-valid `TaxPeriodEndDt` matching
  the index `TAX_PERIOD`), and single main-form uniqueness. It extracts only
  header identity fields, Form 990 Part I / VIII / IX / `AmendedReturnInd` scalar
  fields (refusing repeated singletons), and exact `_node`-shaped subtrees for
  `<Form990PartVIISectionAGrp>` (including `<BusinessName>` corporate trustees
  alongside `<PersonNm>`) and `<IRS990ScheduleI>/<RecipientTable>` with exact
  positional XPaths (`/*[1]/*[2]/*[1]/*[N]`).
- **Archive streaming:** `iter_archive_returns(zip_path_or_stream, index_by_oid=..., archive_sha256=..., return_types=("990",), on_anomaly="yield")`
  streams `ZipFile.infolist()` member-by-member, fast-skipping excluded TEOS
  return types without decompressing or parsing their XML, yielding
  `IRS990ParsedReturn` and `IRS990Anomaly` items, and recording complete
  100% entry accounting in `stream.disposition` (`ArchiveDisposition`).
- **Selected-slice compatibility:** `read_index(...)`, `parse_return(...)`, and
  `read_selected_returns(...)` remain available for bounded caller-selected
  replays that require full `native_xml` trees.

## Form types, `documentCnt`, and boundaries

`FORM_NODES` recognizes all four TEOS XML main return forms:

- `990` (`<IRS990>`)
- `990EZ` (`<IRS990EZ>`)
- `990PF` (`<IRS990PF>`)
- `990T` (`<IRS990T>`)

The 2019 and 2020 submission indexes use legacy codes that differ from the XML
in `download990xml_2019_1.zip`, `download990xml_2020_1.zip`, and
`2020_TEOS_XML_CT1.zip`. For those submission years, `canonical_index_return_type()`
maps `990O` to `990`, `990EO` to `990EZ`, and `990PR` to `990PF`. Both XML readers
check the header and main form against the mapped type. Archive selection and
`excluded_by_return_type` use the mapped type, so the default Form 990 stream
skips `990EO` and `990PR` without opening their XML members. `IRS990IndexMap.return_type()`
and `native_index["RETURN_TYPE"]` preserve the literal index code.

Unrecognized return types in an index or archive are never silently skipped;
they are emitted as `unknown_return_type` anomalies (or refused under
`on_anomaly="raise"`). Form 990-N (e-Postcard, distributed as a separate non-XML
bulk file) and IRS Section 527 political filings (Forms 8871/8872, handled as a
separate dataset) remain outside this source.

In `scan_form990_return()`, `ReturnData/@documentCnt` is reported explicitly via
`document_cnt_status`:

- `"matched"` when observed child documents equal declared `documentCnt`
- `"redacted_fewer"` when observed child documents are fewer than declared
  `documentCnt` (observed on real IRS public releases where IRS redacted an
  attachment such as Schedule B without decrementing `documentCnt`)
- `"absent"` when `documentCnt` is omitted

Malformed non-digit `documentCnt` values and cases where observed children
exceed declared `documentCnt` always refuse.

## Failure semantics and evidence

Archive-level corruption (bad ZIP container, truncated member decompression,
member count above `MAX_ARCHIVE_MEMBERS`, or archive size above
`MAX_ARCHIVE_BYTES`) always raises `IRS990Error`. Per-member issues (unsafe traversal/absolute member paths, non-public
filenames, unindexed or duplicate `OBJECT_ID`s within one archive, encrypted or
oversized XML, forbidden entities/DOCTYPEs, identity mismatches, invalid dates,
or repeated singleton fields) emit `IRS990Anomaly` under `on_anomaly="yield"` or
raise `IRS990Error` under `on_anomaly="raise"`. Missing fields remain absent;
this reader never invents zeros or collapses amended filings. Acquisition aborts
on credential/access refusal through the shared bounded downloader.

The bounded fixture under `tests/fixtures/irs_form990/` is the exact official
Ruth Asawa Fund XML member from `2023_TEOS_XML_01A.zip`, with source/member
hashes and its original index row (`TaxYr=2021`, period ending `2022-09-30`,
appearing in the `2023` submission index). Original XML visual reviews qualify
supported schema cohorts before downstream interpretation.

Maintained reuse research inspected IRSx at MIT revision
`79ba39b5339a2bb6285ddf4fd21e3f731388c884` and Giving Tuesday's parser at MIT
revision `592f0e3497e7d880fceb574b33ddd2d8f4c58b16`. Neither supplied the required
bounded original-byte/positional evidence path; no code was copied and no new
parser dependency was added.

Official inputs and field definitions:

- [Form 990 series downloads](https://www.irs.gov/charities-non-profits/form-990-series-downloads)
- [2021 Form 990](https://www.irs.gov/pub/irs-prior/f990--2021.pdf)
- [2021 Schedule I](https://www.irs.gov/pub/irs-prior/f990si--2021.pdf)
