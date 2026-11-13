# USAspending current monthly archive inventory

`monthly_files_request` selects one agency database ID (or `all`), positive
integer fiscal year, and explicit `contracts` or `assistance` award type.
`UsaspendingMonthlyFilesReader.monthly_files` sends one bounded POST to
`https://api.usaspending.gov/api/v2/bulk_download/list_monthly_files/` through
the maintained `SourceAcquirer`. It returns the exact admitted capture and
never follows offered archive URLs. The reader requires a budget of one
request, at most 256 KiB response bytes and at most 30 seconds. Acquisition
requires explicit caller authority; documentation is not production access
qualification.

The [publisher API description](https://github.com/fedspendingtransparency/usaspending-api/blob/master/usaspending_api/api_contracts/contracts/v2/bulk_download/list_monthly_files.md)
describes current archive-file versions for one fiscal year and agency. It
states a `monthly_files` array and no pagination, declared total or historical
version guarantee. Agency database IDs differ from Treasury agency codes.

```python
from spicy_docs.reading.paged_json import PagedJsonBudget
from spicy_docs.sources.usaspending import UsaspendingMonthlyFilesReader, monthly_files_request

url, body = monthly_files_request(agency="all", fiscal_year=2026, type="contracts")
with UsaspendingMonthlyFilesReader(budget=PagedJsonBudget(1, 256 * 1024, 30, 0)) as reader:
    capture = reader.monthly_files(body)  # Explicit metadata POST, no archive fetch.
```

Before replay, retain `capture.body`, exact canonical `capture.request_body`
and a receipt with `requested_url`, `resolved_url`, `status_code`,
`content_type`, `observed_at`, `method`, `content_encoding`, `bytes`, `sha256`
and `request_body_sha256`. Both SHA-256 values use the `sha256:` prefix.
`bytes` and `sha256` identify response bytes; `request_body_sha256` identifies
request bytes. Preserve acquisition refusals through the maintained refusal
adapter. A transport failure has no inventory meaning. Never substitute a
caller-supplied query for captured request evidence.

```sh
uv run --frozen python -m spicy_docs.cli.source_catalog replay \
  --kind usaspending-monthly-files --namespace usaspending:award-data-archive \
  --url https://api.usaspending.gov/api/v2/bulk_download/list_monthly_files/ \
  --capture response.json --request-body request.json --receipt receipt.json \
  --sha256 sha256:RETAINED_RESPONSE_DIGEST --observed-at RETAINED_CAPTURE_TIME \
  --content-type application/json --output discovery.json
```

Replay validates exact method, endpoint, request bytes, request hash, response
pin, response length, time, status, media and identity encoding. Detached JSON
does not admit inventory records. The catalog's `refresh` remains a GET
operation and refuses this kind before transport.

Admission is atomic. Duplicate JSON keys or filenames, malformed rows,
conflicting fiscal year/type, undocumented pagination, fractional numbers,
credential-bearing offered URLs and mismatched capture evidence refuse the
whole page. Unknown integer fields retain exact precision; fractional unknown
fields refuse until a lossless output policy exists. Exact captured bytes stay
with the caller. Invalid replay writes no new discovery output.

A publisher `fiscal_year: null` remains literal null in the original and mapped
metadata. It states no file period: `publisher_period_scope` is `unspecified`,
even when the selected request is FY2026. This does not assert all-year coverage
or assign the offered file to FY2026. Missing year fields, non-null years that
differ from the requested year, and wrong award types still refuse the page.
Parser version 2 separates this nullable-year admission from the earlier policy.

An item is an advertised native filename within the selected query. The item
ID remains stable when its offered URL or metadata changes. Observation and
version IDs include the method, endpoint, query, parser version, response
digest and capture time. Refresh scope includes query and parser version;
different scopes cannot establish comparable inventory changes.

The list ends one query observation: `page_terminal=true`, while
`enumeration_complete`, `inventory_stable` and `removal_eligible` remain false.
An empty array means zero files observed for that query/time. Expected count
is unknown. Missing filenames remain not-seen, and URL/date changes do not
prove changed archive bytes. Preserve requested and publisher fiscal years,
filename and `updated_date`; do not infer months, full/delta behavior or
calendar coverage from spelling. No period coverage is emitted.

This route counts advertised archive filenames only. It does not establish
acquired, processed or published coverage, historical inventory completeness,
award counts or equivalence with the existing recipient dimension and broker
submission archives. Offline controls live in `test_source_catalog.py` and
`test_sam_and_usaspending.py`; runtime access needs separate qualification.

## Read a retained transaction archive

`spicy_docs.sources.usaspending_awards.read_transaction_archive` reads every
CSV member of one explicitly pinned original ZIP. It returns ordered native
headers, literal cells, archive/member hashes, data-record numbers and physical
line spans. It uses the shared bounded ZIP reader, including whole-archive CRC
checks. Default limits are 8 MiB compressed, 32 MiB total decoded CSV, 32 members
and 50,000 data records; a limit violation refuses the complete archive.

The reader classifies transaction headers for an explicit `assistance` or
`contracts` family. Award summaries, funding rows and subawards are separate
grains and are not accepted as transactions. Blank CSV cells remain empty
strings, unknown columns survive with drift metadata, and missing required
identity/date/obligation fields refuse. Header-only CSV is observed-empty;
missing, corrupt and refused input are different outcomes. No member is trusted
before the ZIP's whole CRC check finishes.

`usaspending_transaction_headers.json` adopts the literal header lists from
`query_paths["transaction_search"]` in the publisher's
[historical mappings at 0a6d86a1](https://github.com/fedspendingtransparency/usaspending-api/blob/0a6d86a1e7e4105f349ec5db193ed4c7fca00466/usaspending_api/download/v2/download_column_historical_lookups.py),
under [CC0-1.0](https://github.com/fedspendingtransparency/usaspending-api/blob/0a6d86a1e7e4105f349ec5db193ed4c7fca00466/LICENSE).
The asset records the exact revision and source digest. Its source mapping tests
validate column/grain mappings but require Django; this integration reuses the
mapping facts and tests literal admission independently, without that runtime.
The live Denali header matched this adopted assistance mapping exactly.

The archive reader does not claim agency/year completeness, choose full versus
delta versions, interpret money, select transaction revisions, or publish a
SpicyDocs release. SpicyRegs owns those interpretations and the ordinary
immutable-generation path in its `pipelines.usaspending_awards` module. The
first qualified local population is the complete selected Denali Commission
FY2025 assistance full archive, without a geographic filter; its actual native
records are project grants. The retained inventory, archive, raw visual review,
source aggregate reconciliation and consumer evidence are linked from the
coordinator's `ss-9vhw` handoff. No public availability follows from this local
qualification.
