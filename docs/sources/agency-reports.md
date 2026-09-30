# Read retained agency reports

SpicyDocs provides offline readers for agency-report inputs. Prefer native
FOIA XML. Use Oversight.gov HTML for the report fields and recommendations present
in retained pages. Historical inspector-general report metadata from the community
archive has its own reader; see
[Inspector General archives](inspectors-general-archive.md). Keep each original
beside the returned source digest; parse results do not contain the original
bytes or establish current collection coverage.

```python
from pathlib import Path
from spicy_docs.sources.agency_reports.foia import parse_foia_annual_report
from spicy_docs.sources.agency_reports.oversight import parse_oversight_report

annual = parse_foia_annual_report(Path("fec-2025.xml").read_bytes())
report = parse_oversight_report(
    Path("report.html").read_bytes(),
    url="https://www.oversight.gov/reports/evaluation-fecs-data-act-compliance",
)
```

FOIA parsing uses the core package's bounded XML scanner. Oversight parsing needs
the `html` extra (`spicy-docs[html]`), which supplies BeautifulSoup. Importing either
module needs neither HTTP support nor HTML dependencies. Both functions accept
bytes and return JSON-compatible dictionaries; neither makes network requests.

## FOIA annual XML

`parse_foia_annual_report(body, *, max_bytes=4*1024**2, max_elements=100_000)`
supports native NIEM FOIA exchange versions `1.02` and `1.03`. Version `1.02`
names its year `DocumentFiscalYear`; `1.03` uses `DocumentFiscalYearDate`.
The reader requires one nonblank scalar fiscal year and a native organization.
The fiscal year remains literal text, including source whitespace.

| Output | Meaning |
| --- | --- |
| `source` | SHA-256 prefixed with `sha256:` and input byte count. |
| `metadata` | Schema version, fiscal year, organizations and creation dates, with indices into `elements`. |
| `elements` | Every element in source order: expanded tag and attribute names, declarations of namespace prefixes, direct text, tail text, parent index and child-index path. |

Paths count element children from zero; the root path is `[]`. Namespace
declarations belong to their declaring element and can be inherited along the
parent chain. Repeated associations, unknown elements, empty fields, nil attributes
and numeric spellings survive. The reader does not coerce amounts, resolve
associations, deduplicate entries or validate an XSD. Comments, processing
instructions and lexical XML spelling remain in the original bytes.

The scanner rejects malformed XML, DTDs/entities, excessive bytes/elements and
nesting beyond 64 elements. `FoiaReportError` also distinguishes unsupported roots,
including Word Flat OPC packages published with an `.xml` extension. Retain those
packages for separate document processing; they are not native FOIA statistics.

## Oversight report HTML

`parse_oversight_report(body, *, url, max_bytes=8*1024**2, max_fields=1000,
max_depth=128)` reads one retained UTF-8 report page. Supply its explicit HTTPS
`www.oversight.gov/reports/…` URL without query parameters or fragments. This URL
provides provenance and relative-link resolution; it does not authenticate the
bytes. A report needs one `main`, one report article, one page title and native
field containers. The title can appear in the page header, outside `main`.

| Output | Meaning |
| --- | --- |
| `source` | Supplied URL, input SHA-256 and byte count. |
| `metadata.fields` | Ordered native field names, labels, values/items, dates, numeric attributes, links and source positions. Unknown and repeated fields remain visible. |
| `bodies` | Report descriptions and recommendation sections. Metadata references their indices; description text/items live here. |
| `bodies[].tables` | Recommendation rows/cells in source order, including headers, attributes, spans, blank cells, literal amounts and narrative rows. |
| `assets` | Declared report links and document candidates from fields, with field associations and original/resolved URLs. Repeated links remain separate occurrences. |

All links under `main` also remain in `metadata.links`. A decoded Outlook Safe
Links target is an observation, not approval to fetch it. Linked originals are
acquired separately through the existing bounded downloader. Collection selection,
allowlisted source hosts and retry policy stay with the caller.

Text uses BeautifulSoup's whitespace-normalized display extraction. Locations are
one-based lines and zero-based character columns in decoded HTML, not byte offsets.
Outermost field items preserve repeated agencies without treating nested file-media
wrappers as additional values. Recommendation sections outside the report article
are included. The reader preserves numbered rows and following narrative rows as
printed; it does not infer joins, totals or current recommendation status.

`OversightReportError` reports unsupported shapes, duplicate attributes, nested
fields/recommendation sections/tables/rows, unclosed report containers and exceeded
bounds. These checks recognize the supported page shape; they are not a general
HTML validator. Unmapped markup remains available in retained originals. Byte and
depth bounds limit parsing; disjoint source blocks prevent repeated extraction of
nested records.

## Evidence and remaining work

Pinned fixtures cover complete native FOIA XML and an Oversight page with report
metadata, a linked PDF and recommendation tables. The
[qualification record](</Users/mikewolfd/Work/corpora/supply-2026-09-02/receipts/fec-agency-interfaces-2026-09-14/README.md>)
records retained-source replay, known-answer tests, deliberate failure checks and
package validation. The initial replay exposed the older fiscal-year name above;
that input now remains a regression fixture.

These readers promote source parsing from research into the provider API.
Historical research scripts remain dated evidence. Receiving applications still
need to adopt the package; dataset backfills, Word extraction, recurring refresh,
SpicyRegs rollups have separate completion criteria.

## Seal one retained FEC report

`sources.fec.agency_profile` provides `FEC_AGENCY_REPORT_PROFILE` for the existing
source-native publisher. Build its scope with `agency_report_scope(capture,
format="foia-xml")` or `format="oversight-html"`, then pass
`iter_retained_agency_originals(scope, blob_source=...)` to the publisher. The
capture pins a complete opaque original by URL, SHA-256, size and observation
time; the blob source verifies its bytes. No acquisition happens here.

Each release starts with a report record. FOIA element records retain their
source order; Oversight field, body and asset records retain separate ordinals
within each list. Their contents are the native readers' complete observations,
including repeated document candidates. The records' outer ordinal identifies
their order across the selected report. Linked originals remain unfetched.

The shared release stream uses `application/octet-stream` for the opaque bytes;
the scope retains the selected format and any captured media type. Scope and
record/page bounds refuse oversized input. Malformed XML/HTML, Word Flat OPC,
changed bytes and incomplete replay refuse publication. This profile qualifies
one explicitly selected original; it does not establish an agency-wide inventory.

## Retained FOIA.gov archives and Word packages

`sources.fec.agency_document_profile` provides the separate
`FEC_AGENCY_DOCUMENT_PROFILE`. Existing native-report releases keep their original
schema and pins. Use `agency_document_scope(capture, format="foia-zip-member",
member={"ordinal": ..., "name": ...})` for one explicitly selected FEC report in
a retained `www.foia.gov` ZIP. The existing ZIP reader verifies every member's
bytes within the declared decoding bound before parsing the exact selected
member with `parse_foia_annual_report`. The report retains the original archive
hash, selected member ordinal/name and decoded report hash; record IDs include
the member ordinal. Other agencies' members remain inventory observations.

Use `format="word-flat-opc"` for a distinct FEC Word XML package. The native FOIA
reader continues to refuse it. `sources.agency_reports.flat_opc.parse_word_flat_opc`
uses the existing bounded XML scanner, preserving every element, attribute,
namespace declaration, direct text, tail and package part. Its `bodies` are
literal Word text/control tokens with their part, element and child-index path.
Deleted text, field instructions and control tags stay distinguishable. These
observations establish neither a rendered document nor accepted revisions,
statistical equivalence, inferred table cells or visual fidelity. No package
relationships, embedded resources or linked originals are followed.

Pass `iter_retained_agency_documents(scope, blob_source=...)` to the same
source-native publisher. Complete byte verification, record/page bounds and
replay remain shared with the existing agency release path. The receiver can
inspect package elements separately from native FOIA statistics. Neither reader
acquires source bytes or performs OCR.

## Retained PDF and API body observations

`fec.document_profile.FEC_DOCUMENT_PROFILE` exposes one retained PDF or API
response through the existing source release lifecycle. `document_scope` pins
original bytes, an optional ZIP member, and the explicit format. PDF scope also
pins the installed `pypdf` version. Each page retains the reader's literal text,
page number and backend identity. Empty text and page decoding refusal have
distinct statuses; neither establishes visual or OCR completeness. An unreadable
or truncated original refuses the selection. An outdated PDF linearization
length alone does not prove truncation after an incremental update.

API JSON scope selects the existing response mode and retains every top-level
field, native row, embedded text and asset pointer. These are captured response
observations: `query_completeness` stays `not-asserted`, including when the response
points to additional pages. An unsupported response shape keeps its literal
fields and a shape refusal. The complete legal/filing/audit query profiles remain
the owners of traversal coverage claims.
