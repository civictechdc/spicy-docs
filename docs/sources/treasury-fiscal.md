# Treasury Fiscal Data

`sources.treasury_fiscal.FiscalDataReader` acquires an explicit date from
Debt to the Penny or Monthly Treasury Statement (MTS) Table 1 or 2. It uses the
existing bounded JSON transport and numbered-page traversal. No API credential
was required for the qualified October 2026 requests; that observation does not
establish future availability.

```python
from spicy_docs.reading.paged_json import PagedJsonBudget
from spicy_docs.sources.treasury_fiscal import FiscalDataReader, FiscalDataSelection

selection = FiscalDataSelection("mts_table_1", "2026-09-30", page_size=50)
with FiscalDataReader(budget=PagedJsonBudget(4, 2 * 1024 * 1024, 30, 1)) as reader:
    captures = [page.capture for page in reader.read(selection, max_pages=4)]
```

The selected date is an exact `record_date` filter. There is no implicit
latest-date query or historical backfill. A successful zero-row response is
requested-empty, never proof of source absence. Refused or incomplete walks
remain failures. Fiscal Data's continuation fragments may replace only the
page number while retaining page size, fields, filter and sort.

For offline publication, use
`sources.treasury_fiscal_profile.TREASURY_FISCAL_PROFILE`,
`fiscal_scope(selection, captures)` and
`iter_retained_pages(scope, blob_source=...)` with
`SourceNativeReleasePublisher`. Put each exact capture into the existing blob
store using its SHA-256 and size. The publisher and reader admit and replay the
original JSON directly; no repackaging format or second acquisition route is
needed. Each release covers one endpoint/date selection, under scope
`treasury-fiscal-data-v1`. The ordinary `SourceNativeReleaseReader` checks the
artifact pin and verifier identity before exposing records.

Every record has `dataset`, `selection`, `raw`, `field_metadata` and
`source_locator`. The locator contains `request_url`, `response_sha256`,
`observed_at`, `byte_size` and a `/data/<index>` JSON pointer. The raw row retains
literal strings, JSON nulls, unknown fields and native hierarchy. Metadata
retains the publisher's labels, data types and formats. Source IDs combine
dataset/date and, for MTS, its classification ID. Different source releases
remain separate observations; this profile does not choose a latest revision.

Interpretation remains downstream:

- Debt is a stock balance; receipts/outlays/deficit are period flows.
- An MTS `record_date` identifies the report issue, including its earlier fiscal
  year rows. A Table 1 economic fiscal year comes from its explicit parent.
- Header, monthly and Year-to-Date rows are distinct. Sequence codes such as
  `1.10` remain strings.
- Literal `"null"` is not zero. Table 1 and Table 2 deficit signs differ.
- The September 2026 report confirms actual amounts in dollars but Table 2
  budget-estimate API values in millions. Some forecast zero cells correspond
  to printed no-transaction markers. Do not infer one unit from `CURRENCY`,
  convert forecasts blindly or invent a separate gross series from field names.

The bounded pilot preserves the October 16, 2026 debt observation and complete
Tables 1/2 for the September 2026 final report. Its monthly and FYTD actuals
reconcile to the [published report, page 5](https://fiscaldata.treasury.gov/static-data/published-reports/mts/MonthlyTreasuryStatement_202609.pdf).
That page also states an August outlay revision. The original PDF is a separate
qualification control; an application must bind it explicitly if it uses those
interpretation facts. These source results do not establish a published domain
table, application deployment, a full historical series or the remaining MTS
tables.

The endpoint mapping and methodology were checked against
[`fedspendingtransparency/fiscal-data` at the pinned revision](https://github.com/fedspendingtransparency/fiscal-data/tree/43be46fa6479de64f8a1a577cd761679a2f5cf7e).
Its MIT notice is retained in `sources/treasury_fiscal.LICENSE`. This adapter
does not import the publisher's website runtime or add a dependency. Repeated
transport, budget, count and publication policy remain with their maintained
owners.
