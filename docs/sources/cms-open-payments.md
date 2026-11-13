# Read Open Payments summaries

`spicy_docs.sources.cms_open_payments` reads the official Open Payments DKAN
API. It uses the maintained bounded HTTP client and strict JSON decoder. It is
separate from the data.cms.gov drug-spending reader.

Select a program year and aggregation level with `select_summary` from an exact
`data.json` capture. Keep that catalog and each page through the host's
`CaptureEvidence`. `page_url` supplies the year condition, native datastore
record ordering and supported page bound. Exhaust `iter_summary` to prove that
observed pages match the publisher's count and schema. `SummaryWalk` supports
the same checks during capture/resume without a second page decode.

Reporting entities, practitioner recipients, teaching hospitals, state totals
and national controls are separate source populations. Literal fields,
including unknown columns, empty strings, nulls, native recipient IDs, NPIs,
multiple-ID flags, associated research payments and original values survive.
No NPI join, identity consolidation, amount correction or financial addition
happens here. A datastore `record_number` identifies an occurrence in this
publication, not a longitudinal payment. A locator binds the release, dataset,
original SHA-256, JSON pointer and native occurrence.

A completed walk is an observed cohort. The API does not establish a frozen
snapshot. A refresh retains a fresh candidate and rechecks the catalog release;
partial results cannot establish deletions. The SpicyRegs Open Payments pipeline
owns typed measures, comparison rules and ordinary generation publication.

The qualified delivery selects Program Year 2024 and release
`P06302026_06032026`. State data includes foreign/country rows with blank state
codes. National controls cover the recipient populations actually supplied;
absence of a national teaching-hospital control is not zero.

## Reuse decision

Use Python's maintained standard JSON facilities through SpicyDocs' strict
reader and the existing transport. The researched
`ian-nason/openpayments-database` revision
`65f56ef6f57cbbcf8e2804dcdf5296de929a8249` informs the later detailed-record
boundary only. No code or crosswalk is copied: its README names MIT but the
inspected tree has no standalone license, so copying needs a clarified grant.
The official catalog labels these publisher data government works.

Detailed expansion needs `Record_ID` together with release and payment
category, explicit removed/deleted records, and repeated product and principal
investigator associations. Associated research payments can appear against
multiple investigators; they are not additional payments received. Summary
rows do not supply a payment-level drill-down or deletion history.

For large cohorts, `csv_url` and `iter_csv_summary` read the documented DKAN
filtered CSV export for only the missing suffix after retained JSON pages.
The maintained positional CSV reader supplies bounded fields and exact byte
ranges. The suffix must match its JSON schema/resource/count, program year and
native ordering, including the last retained JSON occurrence. The caller verifies
original bytes before parsing and rechecks the final count/schema and catalog.
CSV empty cells stay literal empty strings; their representation cannot establish
a distinction between a publisher database null and an empty string. No such
distinction is inferred. JSON nulls in retained pages remain nulls.

`iter_csv_summary` also accepts an explicit bounded range count within the
publisher's complete cohort count. Consecutive ranges must retain exact offsets
and increasing native occurrence numbers; the consumer checks whole-cohort
completion separately.
