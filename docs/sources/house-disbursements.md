# Discover House disbursement reports and normalize their CSVs

Discover the House's published PDF, detail and summary CSV links, then capture one
selected file, apply evidence-qualified corrections, and normalize its fields.
Original bytes, headers, row order, repeated records, and file/row references
remain available. The package does not calculate spending totals or resolve
offices to members.

The [current House page](https://www.house.gov/the-house-explained/open-government/statement-of-disbursements)
and [archive](https://www.house.gov/the-house-explained/open-government/statement-of-disbursements/archive)
are the source of file URLs and reporting-period labels. Filenames are not
constructed from a quarter. Discovery fetches the selected HTML page only;
Report and CSV files are separate, explicit acquisitions.

## Discover and select a file

Install the `acquisition` extra for live HTTP. Offline parsing needs only the
base package. From this checkout, run Python examples with `uv run --frozen`.

```python
from spicy_docs.sources.house_disbursements_index import HouseDisbursementsIndexAcquirer

with HouseDisbursementsIndexAcquirer() as client:
    listing, index_capture = client.acquire_index(selection="current")

for link in listing.links:
    print(link.kind, link.report_context, link.url)

# Select the detail link from this current-page observation.
selected = next(link for link in listing.links if link.kind == "detail")
```

Use `selection="archive"` to discover historical links. Keep the literal
reporting-period and revision text with the chosen URL. Organization labels,
fiscal/legislative years, transaction dates and service dates inside a CSV do
not establish the quarter represented by its listing.

`listing.links` keeps the CSV interface; `listing.reports` exposes the actual
PDF links, including archive entries that offer no CSV. The current page's
full report and individual parts remain separate observations. Each link has
its literal label, original `href`, resolved URL, group and link number, byte
coordinates, and source path. Repeated URLs remain observations with
`duplicate_of`; a filename never determines whether a PDF is a full report.

Both collections expose ISO `period_start` and `period_end` read from the
complete report context. `period_issues` flags missing dates, invalid calendar
dates and intervals that are not calendar quarters. It does not repair them.
For example, the retained 2023 Q2 listing omits the end day and the 2013 Q4
listing says December 30. The complete 2020 Q1 group supplies the final year
digit outside its PDF anchor, so its typed end date is still unambiguous.
Use separate retained report evidence to reconcile an incomplete listing;
preserve the listing's original values and issue alongside that decision.

The House and [Senate index reader](senate-disbursements.md) share the bounded
HTML event/tree adapter and date reader. Each source owns only its page
identity, group layout and official link rules.
Use the shared [report PDF adapter](senate-disbursements.md#capture-reports) to
capture an exact selected PDF separately from CSV normalization. Its public
URL validator also supports checking a retained original before reuse.

## Capture and replay

```python
from pathlib import Path
from itertools import islice
from spicy_docs.sources.house_disbursements import (
    HouseDisbursementsAcquirer,
    HouseDisbursementsBudget,
    parse_house_disbursements_csv,
)

with HouseDisbursementsAcquirer(budget=HouseDisbursementsBudget()) as client:
    result, capture = client.acquire_csv(selected.url, kind=selected.kind)

# The caller owns durable original-byte storage and acquisition receipts.
# Keep both captures and their URL, observation time, status and SHA-256.
Path("house-sod.csv").write_bytes(capture.body)
assert result.source_sha256 == capture.sha256

replayed = parse_house_disbursements_csv(
    Path("house-sod.csv").read_bytes(), kind=selected.kind, encoding=result.encoding
)
assert replayed == result
for record in islice(result.iter_records(), 3):
    print(record["record_number"], record["values"])
```

`kind` is explicitly `detail` or `summary`. The default encoding is
`utf-8-sig`, which accepts UTF-8 with or without a byte-order mark. Use
`encoding="cp1252"` for a reviewed Windows-1252 original, including the retained
2016 Q1 and 2019 Q1 detail CSVs. Decoding is strict; it never replaces characters or silently
falls back to a different encoding.

The budget bounds response bytes, rows, request attempts and request timing.
HTTP errors, access refusals, a changed final URL, non-CSV content, unsupported
headers, malformed or wrong-width records, and exceeded bounds return no parsed
file. Refusals carry the shared transport's available capture and request context.
An empty or header-only file refuses; it does not establish zero spending.

## Write clean CSV data

```python
import json
from spicy_docs.sources.house_disbursements_normalize import write_normalized_house_disbursements

# Supply the reporting year/quarter stated by the selected listing.
with (
    Path("house-sod-normalized.csv").open("w", encoding="utf-8", newline="") as output,
    Path("house-sod-audit.jsonl").open("w", encoding="utf-8") as audit,
):
    receipt = write_normalized_house_disbursements(
        result,
        output,
        audit=audit,
        report_year=2026,
        report_quarter=2,
        two_digit_year_century=2000,
    )
Path("house-sod-normalization.json").write_text(json.dumps(receipt, indent=2) + "\n")
```

The normalized CSV uses snake-case field names, trims outer whitespace, maps
blank cells to null (empty CSV fields), writes exact two-place decimal amounts,
and converts dates to ISO `YYYY-MM-DD`. Identifiers remain strings, including
leading zeros and alphanumeric vendor IDs. Old detail layouts receive nulls
for absent newer fields, which the receipt lists separately. Detail and summary
rows keep their separate amount measures and explicit row kinds.

Date normalization uses the caller's declared century for two-digit years,
never a runtime pivot. Malformed dates and unsupported amount syntax produce
null normalized values with issues retaining the input. Dates after a report
period, transaction dates outside it, reversed service intervals, and service
spans over 1,830 days are flagged. These checks locate review candidates;
crossing a reporting boundary or a long contract term does not itself prove an error.

Each output row keeps its original hash and record/line coordinates. The
receipt pins the normalization version, decoding and century policy, counts
field changes, and records corrections. The audit JSONL retains issue and
correction rows with values, reasons and evidence. Routine formatting changes
can be reconstructed from the original and named rule; the iterator API
`normalize_house_disbursements` also exposes each field change individually.

## Understand the source rows

- `header` retains the publisher's trailing spaces. `columns` lists named
  fields without trailing ASCII spaces. Uncorrected data cells remain exact strings,
  including empty strings, whitespace-only blanks, signs and date spellings.
  The reviewed 2019 files pad amounts too; that padding remains in the values.
- Both original and identifier layouts can add an unnamed trailing column. Raw `rows[].cells` and
  each record's `unnamed_fields` retain it. This layout is accepted only while
  the unnamed cells are exactly empty; a populated cell refuses because the
  named columns may have shifted. A qualified correction can restore a known
  damaged record before this validation.
- Detail layouts are recognized from their columns. The original layout omits
  identifiers supplied by the expanded layout. The currently served 2022 Q4
  original already has those expanded fields, so a year-based rule is unsafe.
- Detail `SORT SEQUENCE` distinguishes `DETAIL`, `SUBTOTAL`, and
  `GRAND TOTAL FOR ORGANIZATION`. Keep these distinctions: summing every row
  would count totals again. An organization can recur across separate blocks;
  its label alone does not identify one total.
- Summary `YTD AMOUNT` and `QTD AMOUNT` remain separate source fields. Summary
  rows also contain totals. The paired CSVs do not necessarily contain the same
  organization populations, and quarter 1 does not imply equal YTD and QTD.
- Vendor IDs may be alphanumeric. Amounts stay decimal strings, with negative
  and zero values intact. Dates are not converted using a two-digit-year pivot.
- `source_sha256` and `record_number` locate each observation in one exact file.
  Record 1 is the header. `line_start` and `line_end` are inclusive physical
  line coordinates, so quoted multiline fields remain traceable. Identical rows
  remain distinct observations.

## Correct known source errors

Corrections require the complete reviewed CSV hash and size, original record
hash, and byte/record positions. They change an in-memory copy; acquisition
bytes stay original. `source_sha256` and `parsed_sha256` identify the two
versions. `repairs` records the rule, original and corrected record, and
supporting evidence; corrected rows also retain `original_cells`.
The source-owned [correction declarations](../../src/spicy_docs/sources/house_disbursements_corrections.json)
ship with the package and use one shared repair implementation.

Evidence includes independently reviewed transaction patterns as well as PDFs.
An error repeated in both formats can still be corrected when a matching
charge/reversal/replacement sequence, recurring invoice sequence, balanced
transfer batch, or related trip expenses establishes the intended value.
Pattern receipts name each supporting CSV URL and hash, record number and row
hash, classify the evidence, and explain the correction. Supporting records can
come from adjacent quarters. These rules retain
every charge and reversal; they do not merge or cancel transactions.
The complete CSV inventory review also checks whole voucher batches and adjacent
monthly periods. For example, correctly dated July entries on postal voucher
`1593201` identify the intended year for its malformed July endpoints; the same
voucher's May and June entries remain unchanged. Approved advance subscription
renewals keep their original service dates and descriptive future-service flags,
while their resolved uncertainty notes are retired. Proration alone does not
establish a missing date when several intervals fit the payment.
Review can also use the arithmetic of linked payroll and maintenance charges,
historical invoices, and documented office succession or issuer relationships.
Receipts retain supporting document references and the reviewer's qualitative
confidence. The normalized output preserves each original amount.
The CSV's `correction_confidence` column describes applied corrections.
Unresolved invoice matches and conditional payroll periods remain proposals in
the audit, with the original normalized values and an explicit review issue. Aggregate-period corrections
that depend on allocation corrections require those allocations to be repaired
first; an incomplete rule set refuses instead of producing inconsistent dates.

The official 2021 Q1 PDF, physical page 2450 / printed page 2442, confirms that
CSV record 92784 has one payee cell, `CITI PCARD-CNDTL CR;UDEMY ONLINE COU`.
The CSV uses an unquoted comma at that boundary. Quoting the complete CSV
vendor field preserves its comma and restores the dates, `TRAINING`, and
`-195.99`; the original CSV document ID remains unchanged. The same reviewed
serialization defect occurs in other quarters and in both detail layouts.
Each correction requires its own complete input pin and matching PDF evidence.
The official 2026
Q2 PDF, physical pages 1399 and 3294, supports correcting two service dates
from year `0026` to `2026`. Exact PDF URLs, hashes and page coordinates accompany
these corrections.

Encoding repair preserves the CSV's characters. For example, the retained
2018 Q1 source names `BOOKENDS CAFÉ`, while its PDF omits the accent; the CSV
value survives. The 2020 Q1 source's single-byte inverted question marks also
survive explicit CP1252 decoding. PDF typography does not silently replace CSV
text.

For example, the Bishop mileage adjustment's end date says `16-Apr-16` in
both formats. Its matching opposite-sign record has the same office, vendor,
transaction date, description, amount magnitude and service start, with an
end date of `16-Apr-26`. The surrounding adjustment sequence also uses April
2026. The reviewed correction uses that pattern to restore `2026-04-16`.

Later reports can resolve an earlier conflict. Plaskett's January 2021
maintenance charge ends in December 2020, but a later maintenance credit has
the opposite amount, matching office, account, category and service start,
and a January 31, 2021 end. Independent review supports that end-date
correction. The receipt identifies the inferred charge/credit relationship
and the absence of a shared invoice reference.

Similar-looking errors in excerpts or changed files do not inherit a qualified
correction. Unknown shifted rows still refuse, and unresolved date patterns
remain visible in the normalized output and audit.

## Read historical native PDFs

The typeset historical ledger has a separate page reader. Select an original
and its evidenced report period; the default visits every physical page.

```python
from datetime import date
from spicy_docs.reading.house_disbursements_pdf import iter_house_disbursements_pages

for page in iter_house_disbursements_pages(
    original_pdf_bytes,
    report_period_start=date(2015, 10, 1),
    report_period_end=date(2015, 12, 31),
):
    print(page["source_page"], page["status"], page["records"])
```

The printed column labels locate dates, vouchers, payees, descriptions and the
separate year-to-date/quarterly amounts. Account headings retain their group,
organization, fiscal/legislative-year label, program and cost category. A
headerless continuation can inherit columns and context only across consecutive
physical and printed pages with the same geometry. An excerpt needs its exact
original-page map; gaps stop inheritance.

`row_kind` separates `transaction`, `summary`, `subtotal` and
`organization_total`. Only transaction rows populate `amount`; `ytd_amount`
and `qtd_amount` retain the printed money-column roles. Payroll can have a
blank posted date and voucher, and transfer rows can have a blank payee.
Repeated rows stay separate. Printed `DO` payees resolve only with a preceding
explicit payee witness, retained in `normalizations`; the literal field stays
in `raw_fields`. Unwitnessed ditto values remain unresolved.

Dot leaders are formatting, and a leading printed en dash/minus denotes a
negative amount. The reader preserves literal fields and word coordinates
beside those normalizations. Two-digit service years use the caller's explicit
century policy, defaulting to 2000, and posted month/day values use the report
year. Invalid, reversed and out-of-period values remain visible for review.

The native reader also applies independently reviewed date corrections from
`reading/house_disbursements_pdf_corrections.json`. A rule names the complete
original's digest and size, physical and printed page, exact literal row,
line and account context. Printed cancellation/replacement pairs provide
corroborating evidence. The shared House/Senate applicator changes only the
approved normalized endpoints and retains the raw dates, both signed entries,
source witnesses and review pins in `repairs`. A future service date remains
flagged even when another error in that interval is repaired.

Scanned pages remain `image_content_pending`, even if they contain many
embedded OCR words. Historical scans can have nearly complete-looking OCR
text while missing currency. Their recovery requires separately retained and
qualified image readings. Page visitation is distinct from complete financial
normalization; source-bound date corrections qualified for CSVs do not
automatically apply to an independently extracted PDF row.

## Report financial statements

`spicy_docs.reading.house_financial_summaries.iter_house_summary_pages` reads
the native statement of accountability, appropriation summaries, and general
fund receipts and gifts. Supply the evidenced report interval and any selected
original pages. Each monetary component retains its printed role, label,
column and word positions. An unlabeled subtotal keeps a null source label.

Appropriation columns follow the printed header. Historical reports use
different arrangements for available funds, transfers, appropriations and
opening or closing balances; the reader keeps those distinctions. Funding
years, spans and no-year labels stay separate from appropriation names.
Wrapped names join only until the printed colon or funding/amount row;
their original lines and word positions stay in `title_origin`. Wording
differences between report years remain separate source facts.
Blank numeric cells remain null and printed zeros remain exact decimals.

The [reviewed summary corrections](../../src/spicy_docs/reading/house_financial_summaries_corrections.json)
change only an approved normalized cell in the complete original whose hash,
size, page, row context and native word match the declaration. The printed
amount stays in `raw_fields`; `repairs` retains the cross-quarter evidence,
independent approval, confidence and limits. An inferred relationship between
funding years remains source-specific. Complete appropriation rows that still
disagree with their printed balance equation carry
`printed_appropriation_balance_mismatch`; the reader does not force a balance
or fill a blank. Transfer signs follow the table's own column arrangement.

A headerless continuation requires consecutive physical and Roman printed
pages, matching page geometry and a continuing financial-table layout.
An isolated continuation remains unresolved. Original words and unassigned
monetary positions stay available even when no supported summary is found.
The [bounded fixtures](../../tests/fixtures/house_financial_summaries/) identify
the original pages and independent source expectations.

## Mailing and communication summaries

`spicy_docs.reading.house_mailing_summaries.iter_house_mailing_summary_pages`
reads the native appendix tables from retained PDFs. It accepts selected pages
and an original-page map using the same convention as the ledger reader.
Mailings, communications and combined tables retain their printed reporting
interval and amendment label. A legislative-year interval ending January 2
stays intact, even when it differs from the ledger's calendar quarter.

Distribution totals are integer quantities. Average distribution and average
cost are per household address, with up to four decimal places; total cost
has up to two. Older tables omit trailing zeros and can print a thousands
separator in an average. The reader pads shorter values without rounding,
keeps every literal cell, and distinguishes a printed zero from a blank.
An unsupported numeric form remains an explicit issue beside the raw value.

The retained table observations provide cell geometry, source text and row
positions. Unknown tables remain available for further interpretation;
`no_recognized_mailing_summary` does not establish an empty financial page.
Recognized header-only tables use `recognized_empty_mailing_summary` and retain
their printed period, amendment label and table context in `empty_tables`.
Bounded original-page fixtures and independent expectations live in
[`tests/fixtures/house_mailing_summaries`](../../tests/fixtures/house_mailing_summaries/).

## Annual allowance tables

`spicy_docs.reading.house_allowance_summaries.iter_house_allowance_summary_pages`
reads native Members' Representational Allowance tables through the same
maintained extraction API and shared numeric helpers. Each source row keeps its
name, state and district literals, exact allowance amount and measured table
position. Caucuses and vacant-district labels remain rows; the reader does not
require a personal name or a two-letter postal code.

Include the formula introduction and contiguous table pages to retain the
section's amendment evidence and the header of a continuation. A gap clears
inherited context and leaves an explicit issue. The annual `allowance_year`,
printed title year, printed column year, containing report quarter and any
explicit amendment interval remain separate. Equal amounts in current and
amended sections remain distinct source occurrences.

The [reviewed year correction](../../src/spicy_docs/reading/house_allowance_summaries_corrections.json)
applies only to its complete original, physical table range and exact observed
title/header witness. It preserves the stale printed header and retains
cross-quarter evidence and independent approval in `repairs`. It does not
rewrite a separate funding-year reference in the formula text.

In this annual-table profile, formula-only pages retain their full native text
with `allowance_formula_unparsed`.
When a page also prints an annual table, the reader keeps its rows and marks the
formula text above it as unnormalized. Wrapped legislative-year headings and
same-page amended tables retain their original heading witnesses.

A physically merged amount cell can cover separate named rows. The reader
keeps that detector cell intact and uses distinct native amount-line positions
within the aligned identity rows. `cell_origins` references the retained native
observations; no dividing border is invented. Ambiguous associations refuse.
Bounded native observations and source expectations live in
[`tests/fixtures/house_appendix_summaries`](../../tests/fixtures/house_appendix_summaries/).

## Allowance formula facts

`spicy_docs.reading.house_allowance_formulas.iter_house_allowance_formula_pages`
reads selected formula introductions through the same native extraction and
summary helpers. It emits explicit numeric parameters, mileage bounds and rates,
adjustments, source relationships and references to external inputs. Each row
keeps its exact native text fragments and displayed block positions. Numeric
fields carry their own unit and decimal scale; an unstated bound is absent,
not a printed zero or blank annual amount.

The reader preserves formula target years, funding or component basis years,
adjustment basis years, and amended section periods separately. A formula page
without a printed target year keeps that field null with an issue. Selecting its
adjacent annual-table page can supply a separately retained heading witness when
the formula's dated adjustment agrees with that title year. The output records
that contextual basis, original page and native block; a gap leaves the year null.
Mixed pages leave annual member rows to the annual-table profile.

The [reviewed formula declarations](../../src/spicy_docs/reading/house_allowance_formulas_corrections.json)
bind corrections to a complete original's hash and size, physical page, full
formula text and exact native span. They retain the printed mail-operation and
component-year literals beside the normalized field and independent evidence.
The historical mail correction follows the product wording in the retained
2012 U.S. Code §59e(e)(2)(A), supported by other report quarters. Other printed
sums and the older terminal mileage rate remain unchanged. Exact reviewed older
rate occurrences retain an explicit unresolved disposition: available evidence
does not determine whether the later rate difference reflects a policy change or
an earlier source error.

These are formula observations, not replacement annual allowance calculations.
District distances, address counts, rental rates and other external inputs
remain explicitly unsupplied. The newer travel expression adds dollar terms
and days without stating every monetary conversion; it stays non-executable.
The literal order of mileage adjustments and approximate percentage bases also
remain visible. `validate_formula_page` checks source-fragment membership,
numeric witnesses, units and reviewed correction audits for downstream hosts.
Bounded native observations and independently authored expectations live in
[`tests/fixtures/house_allowance_formulas`](../../tests/fixtures/house_allowance_formulas/).

## Evidence and scope

Bounded exact-byte excerpts and original URL/hash/record coordinates live in
[`tests/fixtures/house_disbursements`](../../tests/fixtures/house_disbursements/).
The offline tests cover supported layouts, literal values, repeated records,
encoding, quoted CSV, source failures, qualified repairs, normalization and
resource bounds. `approved-corrections.json` retains the independent PDF
review's expected values and source pins. `pattern-corrections.json` retains
the independently reviewed transaction-pattern corrections and supporting raw
records. Listing fixtures
retain the original HTML and provenance separately.

The retained archive lists CSVs back to 2016 Q1; earlier entries offer PDFs.
The independent raw review sampled detail/summary pairs from the 114th through
119th Congresses: 2016 Q1, 2017 Q1, 2019 Q1, 2021 Q1, 2023 Q1 and 2026 Q2,
plus 2022 Q4 for the identifier-layout transition. This samples each Congress,
not every quarter. The initial raw review identified the 2021 alignment defect;
the subsequent PDF review substantiated its correction.
The pattern review checks matching corrections and recurring bills even where
PDF and CSV agree on an erroneous value. Its supported corrections feed the
normalized output; unresolved alternatives remain explicit issues.
Follow-up review uses adjacent-quarter CSVs and historical PDFs to trace
partial credits, office succession, payroll and maintenance periods. It keeps
inferred invoice identity separate from an exact voucher match. Source-qualified
review notes also flag conflicts that generic date-range checks cannot detect.
Supporting-quarter review checks complete voucher groups and monthly benefit
cohorts. A subset match requires a unique amount reconciliation within the
identified voucher and separate evidence for how refunds summarize service dates.
Additional historical CSVs used as witnesses do not extend the selected export
or establish that those quarters received a complete anomaly review.
External review checks later adjustments, historical invoices, publisher
revisions and public supporting documents. Future subscription terms can
reflect advance purchases; a recurring pattern across vendors supports that
possibility without proving an individual invoice's exact term. Such findings
remain review notes, with the original dates and the evidence still needed.
These APIs provide CSV normalization, native PDF ledger readings and link
discovery. Image qualification, scheduled crawling, whole-history completeness,
release publication and application tables remain separate stages. A
well-formed file can still have been cut between complete
records; syntax checks alone cannot prove that a whole quarter was downloaded.
