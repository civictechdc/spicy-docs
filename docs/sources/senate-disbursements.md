# Read Senate disbursement reports

The [Secretary of the Senate's index](https://www.senate.gov/legislative/common/generic/report_secsen.htm)
advertises semiannual expenditure reports as GovInfo full-report and part PDF
links. The reader retains every actual anchor, its literal date heading and
the package identity stated by the heading's GovInfo link. It does not
construct URLs, download reports or prove that the index covers every period.

## Read or acquire one index

```python
from pathlib import Path
from spicy_docs.sources.senate_disbursements_index import (
    SenateDisbursementsIndexAcquirer,
    parse_senate_disbursements_index,
)

index = parse_senate_disbursements_index(Path("senate-index.html").read_bytes())
for link in index.links:
    print(link.period_start, link.period_end, link.kind, link.part_number, link.url)

with SenateDisbursementsIndexAcquirer() as client:
    acquisition = client.acquire_index()

assert acquisition.index.source_sha256 == acquisition.capture.sha256
```

The `acquisition` extra supplies live HTTP. The caller retains the exact index
bytes, observation time and acquisition receipt and separately selects report
originals. `SenateDisbursementsIndexBudget` bounds bytes, attempts and timing.
Access refusal, unavailable source, malformed success and transport failure
remain distinct outcomes; none establishes an empty report collection.

Set `recover_walls=True` explicitly to use the maintained keyless public-site
recovery ladder. Its proxy requests share the direct client's attempt and
timing budgets. `transport` and `provider_request_id` identify a recovered
capture. Configure credentials through the existing acquisition environment;
do not put them in URLs, manifests or error records. Live access is variable:
offline fixture replay qualifies parser behavior, not route reliability.

## Capture reports

The shared House/Senate PDF adapter takes an exact selected file URL:

```python
from spicy_docs.sources.disbursements_reports import (
    DisbursementsReportAcquirer,
    parse_disbursements_report,
)

selected = index.links[0]
with DisbursementsReportAcquirer() as client:
    facts, report_capture = client.acquire_report(selected.url)

assert facts.source_sha256 == report_capture.sha256
replayed = parse_disbursements_report(report_capture.body, url=selected.url)
assert replayed == facts
```

The adapter reuses `SourceAcquirer` and the shared PDF byte validators. It
checks the exact final URL, media type, PDF header, EOF marker, terminal
cross-reference and any linearization length. A source file may retain an
earlier linearization length after an appended revision, as specified in
[ISO 32000-1, G.7](https://developer.adobe.com/document-services/docs/assets/35e4369068f86065372c18787171a17e/PDF_ISO_32000-1.pdf).
Observed House originals use this layout; the adapter requires an EOF at the
old length and a final cross-reference in the appended bytes. It retains both
lengths without rewriting the PDF. These checks establish bounded structural
evidence, not signature validity or complete transaction coverage.

`DisbursementsReportBudget` bounds each file and request sequence. Full/part
roles stay in the caller's selection and remain separate even when their body
hashes match. `disbursements_report_locator` is the same public URL validator
used by the index readers and can validate retained-file reuse before network
work. It accepts official House and GovInfo document files and selected
Internet Archive download URLs for historical government-original scans.
Library URLs do not establish a chamber. The direct client refuses redirects;
reuse a retained historical capture with its original redirect evidence.
The caller owns the central raw archive, source receipts and resume state.

For a historical library scan recovered through an authorized ordinary browser
download, the same locator accepts
`https://books.google.com/books/download/<filename>.pdf?id=<book-id>&output=pdf`.
The book ID must contain exactly twelve ASCII letters, digits, underscores or
hyphens. Only `id` and `output=pdf` are allowed; credentials, signed query
parameters, fragments and redirect hosts are refused. The exact input URL is
preserved, and its book ID does not establish a report period, chamber or part.
Retain the observed cover/title evidence and browser acquisition receipt with
the original. A Google metadata publication year can differ from the year
printed in the report.

This locator admission does not automate the browser or change transport
limits. The direct client still refuses redirects and access challenges.
An already downloaded original can use the caller's existing pinned local-file
retention path, including files larger than the direct fetch budget. Keep its
actual acquisition method and unknown HTTP fields; do not invent an HTTP
capture or treat PDF byte checks as complete interior-page qualification.

## Preserve source facts

Every link retains its `href`, resolved `url`, `label`, `report_label`, complete
`report_context`, `report_url`, `listing_text`, `package_id`, group/link number,
source path and original-byte coordinates. `kind` and `part_number` come from
the anchor label. Keep a full report even when its URL or bytes also appear
under a part label; `duplicate_of` marks repeated URLs without dropping them.
Byte-level duplicates can be established only after acquiring originals.

ISO `period_start` and `period_end` read the literal full dates. The common
[House/Senate period reader](../../src/spicy_docs/sources/disbursements_index.py)
flags invalid or incomplete dates and checks the Senate's April–September and
October–March boundaries. `period_issues` preserves an unresolved statement
instead of assigning a reporting period from the package ID or filename.

The retained publisher HTML has malformed footer markup outside its report
body. The shared HTML reader therefore scopes this source to the explicit
`title`, `h1` and `full_story` elements, requires strict grouping inside each,
and keeps full-input byte offsets. `source_path` starts at those selected
elements. Every PDF in the story must belong to a date heading's following
file group; unknown labels, mismatched packages and ungrouped PDFs refuse the
whole page.

Exact input and provenance live in
[`tests/fixtures/senate_disbursements_index`](../../tests/fixtures/senate_disbursements_index/).
The fixture was retained from a successful browser network response, not a
rendered document. Replay tests compare every PDF anchor against an independent
raw scan and plant missing parts, package conflicts and malformed dates.
The existing [GovInfo title selector](../../src/spicy_docs/sources/govinfo/senate_expenditure_reports.py)
remains the source-owned classifier for reports discovered through GovInfo's
CDOC listing. Neither discovery route proves downloaded PDF completeness or
extracts transaction rows.

## Read complete native ledgers

The page reader accepts a retained complete PDF and visits every physical page
by default. It reads the printed ledger columns, including payroll with blank
voucher/date cells, signed payments, priced continuations and wrapped notes.

```python
from spicy_docs.reading.senate_disbursements import iter_senate_disbursements_pages

for page in iter_senate_disbursements_pages(report_capture.body):
    print(page["source_page"], page["status"], page["records"])
```

Each page retains native words and their original/displayed coordinates, the
literal page text, recognized columns, office/account context and every money
row. `row_kind` keeps transactions, payroll, subtotals and unassigned amounts
separate. Decimal strings retain cents and signs; invalid dates remain null
with their original fields and issues. No transaction is deduplicated.

Continuation context requires consecutive physical and printed pages. A new
office heading resets it. Priced continuations retain their originating
voucher, while subtotal rows inherit no voucher or payee. An excerpt must
provide its complete original-page map to retain physical locators; a gap
stops inheritance. Header reconstruction can remove exactly overprinted PDF
glyphs for recognition; it never rewrites the retained transaction words.

The source-qualified date declarations in
[`senate_disbursements_corrections.json`](../../src/spicy_docs/reading/senate_disbursements_corrections.json)
name the complete original digest, size, physical/printed page, literal fields,
independent evidence and changed value. A matching digest with a different row
refuses the repair. Excerpt hashes do not qualify a complete-original repair.

The separate
[`senate_disbursements_context_corrections.json`](../../src/spicy_docs/reading/senate_disbursements_context_corrections.json)
records reviewed account headings visible only in page images. Each continuation
page must match its complete original, printed page, native text, row count and
boundary rows. `context_basis="reviewed_image_section"` and `context_origin`
retain the image and independent review; the native-word index list stays empty.
These declarations change only the named page contexts. They do not read the
image's ledger, seed a transaction group or extend context beyond the reviewed
section. The source image and original native fields remain retained.

`ledger_read` describes the recognized ledger on that page. Appropriation
summaries, narrative pages, unassigned lines and image content retain explicit
pending outcomes; visiting the whole PDF does not establish that every table
or image has been normalized. Full reports and parts must be selected and
compared before reading: their overlapping pages can repeat real transactions.
The caller retains the page stream and its implementation/input pins. The
reader performs no acquisition or publication.

## Read financial summary grids

Already retained Gemini structured observations can be interpreted offline with
`read_senate_summary_observation(result_bytes, image, qualification=...)` from
`reading.senate_disbursement_summaries`. This path requires an exact
`source-qualified-structured-summary/1` declaration binding the complete original,
physical page, retained result/image bytes, independent review evidence and
reviewed row/amount/blank counts. Recognition validity and source qualification
remain separate: `extraction.gemini.read_structured_response` shares the live
completion/schema checks but establishes no source accuracy by itself.

The adapter reads observed account headings and literal funding labels in table
order. It preserves compact year strings, negative amounts, repeated occurrences
and `""` blank cells; `null` means unreadable and refuses normalization. Table,
row and column ordinals identify model-observed positions. Cell boxes and native
words remain absent. `validate_senate_structured_summary` rechecks the exact
row/cell associations before downstream conversion. See the retained fixtures in
`tests/fixtures/senate_structured_summaries` for the independently reviewed scope.

Same-page observed fields supply account titles whether they occur in a separate
heading, a combined title/funding row, or explicit row context. A misplaced
leading-zero account identifier requires its own unambiguous title context;
the original cells and the placement explanation remain retained. Missing or
unbound funding-adjustment group labels refuse normalization.

An `accepted_with_reviewed_corrections` declaration is distinct from an
`accepted_observation`. It supplies exact, independently reviewed field edits
bound to the original, physical page, result and image hashes. Only source text
and group association may be corrected here; monetary edits refuse. The adapter
retains the untouched `structured_observation`, a separate
`normalized_observation`, and the complete `observation_corrections` audit.
Manual corrections do not count as successful model recognition.

The shared SpicyRegs financial-summary profile accepts a selected
`structured_observations` list with `page`, `result`, `image`, `qualification`
and optional `evidence` file pins. These pins enter resume identity and typed
evidence retention. Typed conversion reconstructs the complete page from the
retained response and approved corrections, including its metadata and absent
geometry. Native pages keep the existing reader; this path does not
request another model call, re-render unchanged images, or qualify omitted pages.

Office summaries captured through the OpenAI harness use the same retained
capture replay as House ledgers, then
`reading.senate_office_observations.read_senate_office_observation`. A separate
`reviewed-senate-office-summary/1` declaration binds the original, capture,
source review, context fields and complete table membership. The source's funding
year remains separate from the dates printed in the summary headers. Reviewed
label corrections retain the raw observation and an exact before/after audit;
this path refuses monetary edits. It preserves fully blank summary rows and
records a reviewed empty ledger as `observed_empty`.

A source-reviewed summary may share a page with a nonempty ledger whose rows
remain unreviewed. Its `table_roles` entry must declare `unreviewed_ledger` and a
nonblank `reason`. The reader checks the observed ledger columns and row shape,
preserves all values and uncertainties, and emits no ledger payment records.
`unreviewed_ledgers` records the observed row count, zero source-qualified rows,
an unknown complete source-row count, and an `observation_field` reference to the
original table in `structured_observation`; it does not copy the table again.
The page carries `unreviewed_ledger_present` alongside its existing text-review
issue. Ledger cells may remain null or unreadable text; this state makes no
claim about their accuracy or source completeness. Missing table roles, a false
empty-ledger claim, malformed ledger shapes, and corrections that change an
unreviewed ledger refuse. Existing pages without this state retain their shape.

The native and reviewed-summary readers share `funding_year_label`. It preserves
the printed `X` designation used by no-year or revolving appropriations. A
compact numeric label such as `0509` remains literal; it does not imply a report
date or an expanded funding span. The original label remains in source evidence.
Reviewed summary rows keep any printed annotation and span spacing in
`funding_year_literal`, separate from the normalized year fields in page context.
The generic `senate_expenditures` shaper records this context change with
`extraction_rule_version=003`; the native ledger's established X readings stay
unchanged.

If a model repeats the appropriation title or joins office and funding labels in
row context, `row_context_fields` links that text to the already reviewed
`context_fields` roles. Each declaration names distinct roles in `fields` and an
explicit `separator` (empty for one field, `; ` between multiple fields). The
observed context must equal that exact composition. The reader preserves the
model's context literal and does not claim that the combined text is a separate
printed heading.

When a model repeats the printed section heading as the summary table's title,
the reviewed `table_roles` entry supplies `title_field`, pointing to that same
`headings` or `other_text` occurrence used by `context_fields.section_heading`.
The reader requires equal text and preserves both observed references. A new,
unreviewed title or a title reference on an empty title refuses.

The financial-summary profile accepts these inputs using the existing
`structured_observations` selection, with `capture_binding`, `page_record`,
`request`, `response` and `plan` pins in addition to the result, image and
qualification. Input replay and typed reconstruction share the same bounded
loader. No new model call or native geometry follows from this interpretation.
Source ambiguity remains explicit; see the original-reviewed capture fixture
in `tests/fixtures/senate_structured_summaries`.

The summary reader uses the maintained native table extractor and the same
source-owned office context as the ledger reader:

```python
from spicy_docs.reading.senate_disbursement_summaries import iter_senate_summary_pages

for page in iter_senate_summary_pages(report_capture.body, pages=selected_pages):
    print(page["source_page"], page["status"], page["records"])
```

Appropriation grids retain the account number, literal funding-year label and
each aligned monetary column. Office summaries retain each printed component,
organization total and closing balance separately. Repeated labels remain
distinct positioned rows. Blank cells remain null; printed zeros remain zero.
Numeric annotations inside a header are retained separately from financial rows.

Rows retain their literal cells, word indices, original table observation,
governing headers and source-stated dates. Mixed font sizes are associated by
their shared vertical span. Image content, unrecognized tables, unassigned
amounts and unresolved row labels remain explicit. A successful native summary
reading does not establish that every image or financial table on the page was
read. A page containing both native summaries and image references reports that
distinction in its status.

An unrecognized appropriation grid can retry the maintained table detector with
`lines_strict`, which ignores filled text backgrounds. The page retains the
initial observation in `table_reading`; recognized grids keep their original
detector behavior. Native fragments within one ruled monetary cell retain their
individual word indices and a `money_readings` explanation when joined.

Reviewed custom-font recovery is limited to the exact original, pages, embedded
font bytes and encoding objects in
`reading/senate_summary_font_corrections.json`. `font_reading` preserves the
original encoded words, decoded interpretations and source review. Native words
and table observations remain available. Zero-opacity spans are separately
reported in `invisible_native_text`: selectable text can differ from the visible
page even when the PDF contains no raster image. Exact reviewed cell corrections
in `reading/senate_financial_summaries_corrections.json` change normalized values
through the shared financial repair helper, preserve literal cells, and attach
the source/image evidence to the affected row.

## Read selected image ledgers

`reading.senate_disbursements_ocr` accepts a retained, correctly oriented page
image and a positioned OCR observation. The seven printed column headings
identify the ledger; measured money cells identify distinct source rows. The
reader selects bounded ledger and local account regions for the maintained
[extraction API](../extraction/pdf-extraction-api.md). It shares exact crop
validation and retained model-line evidence with the House OCR reader through
`reading.ocr_observations`.

```python
from spicy_docs.reading.ocr_observations import OcrView
from spicy_docs.reading.senate_disbursements_ocr import (
    plan_senate_disbursements_ocr,
    read_senate_disbursements_ocr,
)

plan = plan_senate_disbursements_ocr(image, positioned_reading, source_sha256=original_digest, source_page=page_number)
views = tuple(OcrView(region, text_backend.recognize(region.raster)) for region in plan.regions)
result = read_senate_disbursements_ocr(plan, views)
```

The caller retains the original, rendering recipe, selected input bytes, complete
backend responses and independent review. Model lines have no invented bounding
boxes. Repeated amounts need distinct document/date/text witnesses; line order
never breaks a tie. Missing or disagreeing local account text stays unread.
Summary values outside the ledger stay inventoried in `other_measured_blocks`.
This reader does not carry account context onto following native pages.

The bounded fixture in
[`tests/fixtures/senate_disbursements_ocr`](../../tests/fixtures/senate_disbursements_ocr/)
retains the original 2023 page and source review. Its printed `03/202023` remains
in `service_end_literal`; a separate normalization inserts the missing year
separator only when the same literal has a measured witness and forms a valid
date. Geometry disagreements, unparsed financial lines and multiple readings
remain explicit. Association is derived evidence; source acceptance and broader
image coverage require independent original-image checks.
