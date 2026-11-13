# Selected public Executive disclosure documents

Use `ExecutiveDisclosureAcquirer.acquire_pdf(url)` for an explicit, publicly
posted PDF on `bidenwhitehouse.archives.gov/wp-content/uploads/`. The bounded
HTTP client retains exact capture bytes and refusal context for the caller's
`CaptureEvidence`. It never submits OGE Form 201, agency requests or identity
attestations. Other access routes refuse before network access. HTTP 404/410
means unavailable at that locator, not that an official has no report. A 401/403
aborts; a success-shaped HTML challenge fails PDF validation.

`read_part6(bytes, filer_name=..., report_year=...)` reads the ruled November
2021 Form 278e annual-report Part 6 layout. It checks the native annual year,
the native labeled `Filer's Name` field, form revision, section heading, table
header and row shape. The declared name must equal that field after collapsing
surrounding/repeated Unicode whitespace only. Case, punctuation and spelling are
significant; partial names, ownership labels and aliases are not accepted. The
cover's labeled First Name, optional MI and Last Name cells must agree in that
order. Missing/ambiguous identity fields and cover/section disagreement refuse.
`filer_identity_json` preserves raw labels/values and page/section cell locators;
a mismatch reports the declared and native name without guessing a correction.
Every source slot is retained, including wholly blank slots. A populated trust row
with blank financial cells remains populated. Raw cells, original PDF page,
cell coordinates and complete page text preserve ownership labels, ranges and
footnote context. No OCR, point estimates or person aggregation is performed.
Other sections, 278-T, unreadable covers, changed columns and detected amendments
fail explicitly. A reviewed amendment flag in the consumer selection also
blocks interpretation when the amendment itself has unreadable embedded text.

The byte and page bounds are code constants in `executive_disclosures.py`; they
do not bound arbitrary PDF decompression. Run unqualified PDFs within the host's
execution/resource limits. The qualified retained fixture is the archived Harris
2024 annual package. Its cover states annual period **2023**; the filename states
the release year. Its form template's expiry is not the public record's access
expiration. The amended 2021 package remains a consumer lookup with no qualified
facts. No complete executive, intervening-year or amendment coverage is claimed.

The OGE [public access FAQ](https://www.oge.gov/web/OGE.nsf/publicresources_disclosure-faq)
describes Form 201, agency access and restrictions on unlawful use, commercial
use other than news/public dissemination, credit-rating use and solicitation.
These conditions continue to apply to public documents. Ethics agreements are
separate documents and are not acquired or interpreted by this route.

## Reuse and reproducible evidence

Reviewed `PublicI/pfd-parser` at
`c2c6f9ace1aa5c47dda4a7b1432a46c3e33693f2` (MIT; repository last pushed
2022-02-11). It describes itself as alpha, relies on `pdfjs-dist ^1.6.483`, and
uses bespoke table/coordinate logic. It was inspected, not installed or qualified;
no candidate code was copied. The thin source adapter instead reuses the existing
`spicy-docs[pdf]` PyMuPDF table reader. The qualified run used PyMuPDF 1.28.2
(AGPL-3.0/commercial upstream licensing) and `oge-278e-ruled-part6/2`. Pin the
backend version with the retained run when replaying; inspect table changes
before adopting another version.

The original fixture and acquisition pin are in
[`tests/fixtures/executive_disclosures/`](../../tests/fixtures/executive_disclosures/).
The source tests exercise real-original replay plus changed-heading, year,
identity, unsupported-section, amendment and access-route controls. They establish
bounded source behavior, not hosted/public acceptance. The SpicyRegs consumer
route is `spicy_regs.pipelines.executive_disclosures`; its docs describe local
candidate building and ordinary SQL lookup.
