# Read retained hospital cost reports

`spicy_docs.sources.hospital_cost_reports.open_hospital_archive` reads one
checksum-pinned official HCRIS ZIP for `CMS-2552-10`, fiscal-year-start 2010.
The caller supplies the retained path, exact SHA-256 and byte size. Acquisition
uses the ordinary bounded transport and the application's `CaptureEvidence`;
this reader never downloads data or chooses a source cohort.

The supported original contains the native `HOSP10_2010_rpt.csv`,
`HOSP10_2010_nmrc.csv` and `HOSP10_2010_alpha.csv` members. The reader uses the
maintained bounded ZIP verifier and delimited-row reader. Every member receives
complete CRC/SHA-256 validation before rows are trusted. It checks the original
hash before and after use, rejects unexpected members and changed field counts,
and streams CP1252 CSV with a bounded record size. No expanded CSV is written.

`rows("rpt")`, `rows("nmrc")` and `rows("alphnmrc")` preserve literal native
fields. Each observation carries the original and decoded-member hashes, member
name, one-based record number, and exact byte offset/length. Report rows retain
status, transmittal, provider number, dates and every other RPT column. Worksheet
observations retain all coordinates and text, including duplicate occurrences,
zeroes, empty strings, quoted commas and unknown worksheet codes. There is no
inferred numeric unit or missing-value reason at this source boundary.

Exhaust every iterator. A partial consumer read does not establish complete table
coverage. The ZIP inventory proves bytes, not provider or worksheet meaning.
Unsupported form/year, checksum mismatch and changed row/coordinate layouts
raise `HospitalCostReportError` or the shared ZIP verifier's `ValueError`.

CMS distributes the highest available report status for a facility/period.
Alternate filings present in the extract survive, but earlier filings CMS omits
cannot be reconstructed. Repeated captures have separate original hashes; do
not replace an earlier retained original with a later release of the same URL.
See the [official form page](https://www.cms.gov/data-research/statistics-trends-and-reports/cost-reports/hospital-2552-2010-form)
and its `HOSPITAL2010-DOCUMENTATION` ZIP for the native layouts and limits.

The maintained reuse comparison inspected HealthParse's MIT parser at
`7f280856c1a6200c25a473bd7e561db50aa12fbd`. Its report reader requires headers,
its numeric parser uses JavaScript `Number`, and its worksheet mode filters a
selected worksheet list. These behaviors do not retain this task's native
headerless, exact-value and all-cell population. The adapter therefore reuses
Python CSV and the existing project readers instead of importing that pipeline.
The official flattened Hospital Provider Cost Report supplies selected measures,
but cannot replace the native numeric/alphanumeric tables or restore omitted
filings. Interpretation and additional form/year qualification remain downstream.
