# House filing discovery and qualified native PTR cells

Read the official House financial-disclosure index independently from PDF
transaction extraction. `parse_index_zip(body, year=2025)` reads the named
`2025FD.txt` member and retains all filing categories, original cells and physical
line numbers. A repeated DocID remains a repeated index observation. `P` selects
periodic transaction reports (PTRs); it does not represent annual, candidate or
other filing categories. Index year, filing date and transaction date are separate
facts, and a filing date can fall after the index year.

The deterministic index functions adapt `parseHouseIndexTsv` and
`parseHouseIndexZip` from [congressional-disclosures at its pinned revision](https://github.com/austin-starks/congressional-disclosures/blob/2965e8796bd4cb9423a83b964a1f9dbd076a0ad6/packages/congressional-disclosures/src/sources/house.ts).
The MIT attribution and permission notice are in [NOTICE](../../NOTICE).
This port preserves extra columns and source occurrences, rejects inconsistent
row widths and years, and bounds the selected ZIP member before decompression.
The upstream model-assisted pipeline is not imported.

## Capture exact selected originals

`HouseDisclosureAcquirer.acquire_index(year=2025)` and
`acquire_ptr(year=2025, doc_id="20030591")` use the maintained sequential bounded
source transport. They return the validated source facts and exact capture.
Retain transport responses through the application's `CaptureEvidence`, before
source parsing. Direct public file routes require no search-form interaction.
Refusal or unavailable responses do not establish empty source data; no proxy,
acknowledgement bypass or alternative trading feed is used. Consult the
[publisher's access and use conditions](https://disclosures-clerk.house.gov/FinancialDisclosure/ViewSearch).

`report_url` constructs a publisher file locator from category, year and DocID.
An index entry and a constructed URL establish neither downloaded bytes nor
current file availability. The SpicyRegs consumer checks for a unique selected
index occurrence before acquiring a PTR. Check the shared raw catalog and exact
retained capture identities before requesting missing files.

## Read the declared native layout

`spicy_docs.reading.house_ptr.read_ptr_pdf(body, doc_id="20030591")` uses the
existing PyMuPDF extra and positional grid helpers. It does not invoke OCR or a
model. The result records the reader revision, backend version, original hash,
every visited page, status/reason and qualified transaction observations. PDF
filing identity must match the selected DocID. An image page, unplaced content,
unfamiliar grid, missing row cells or exceeded page budget refuses transaction
qualification for the entire report. A report with no qualified rows is refused,
not described as a valid empty PTR. The caller owns process resource limits.

The qualified native format places each filer label and its value on one visual
row, even when the PDF text stream separates them. A missing or repeated name
never consumes `Status:` or another field. The reader preserves the labeled
name and requires one matching native signature name, comparing whitespace only.
Missing or contradictory native identity refuses transaction qualification; the
original page text remains available. SpicyRegs additionally requires the native
name to match the literal index prefix, first name, last name and suffix in that
order. Unqualified spelling differences remain explicit; no aliases, initials
expansion, case folding or fuzzy matching are inferred.

The supported cells retain native transaction ID, blank ownership, multiline
asset text, action, dates, reported amount bracket, New/Amended status and row
details. Row evidence includes native word indices, PDF-point bounds and every
page fragment; details continued on the next page remain with their row. No
exact cash amounts, new tickers, Self ownership or replacement trade identity
are inferred. Capital-gains and IPO checkbox values are **not qualified**; the
original pages retain those marks. Annual sections and paper extraction remain
outside this native PTR reader.

The bounded fixture originals and their exact identities are listed in
`tests/fixtures/house_disclosures/manifest.json`. They cover blank ownership,
an original/amended comparison with different printed years, a cross-page row
description and a rotated image form. The source-completion lane records the
independent original-image review and larger local consumer population; fixture
success alone is not source-wide or published acceptance.

## Consumer and replay

SpicyRegs owns the filing, report, page, transaction and reviewed-amendment-link
tables through `spicy_regs.pipelines.house_disclosures`. It reopens selected
central raw objects, checks every original size/hash, and builds the existing
generation format with source evidence. Index occurrences and document versions
stay distinct. A reviewed date-reference link in an amendment letter does not
qualify extraction of its scanned transactions or establish complete supersession.

Use `uv run --frozen pytest -q tests/test_house_disclosures.py` for the focused
source-risk checks. The normal source workflow, retention and publication
boundaries remain unchanged.
