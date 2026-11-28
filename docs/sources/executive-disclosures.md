# Selected public Executive disclosure documents

`ExecutiveDisclosureAcquirer` acquires bounded, explicitly selected publicly posted
OGE PDFs over direct keyless HTTPS with an explicit `User-Agent`, polite pacing,
and zero paid proxies or CAPTCHA bypasses. Two named routes separate zero-attestation
archival releases from OGE's public Level I/II collection:

- **Route A (`public_archive_url` / `public_filing_url`):** direct HTTPS PDFs under
  `/wp-content/uploads/YYYY/MM/` on allowlisted official White House hosts
  (`bidenwhitehouse.archives.gov`, `trumpwhitehouse.archives.gov`, `whitehouse.gov`,
  `www.whitehouse.gov`). No attestation is required.
- **Route B (`oge_public_level12_url` / `acquire_oge_level12_pdf`):** opt-in direct
  `$FILE/*.pdf` attachments on `extapps2.oge.gov/201/Presiden.nsf/` or
  `oge.gov`/`www.oge.gov/web/oge.nsf/` for publicly posted Executive Pay Level I/II
  and President/VP filings. Route B is disabled by default and refuses before network
  access unless the caller explicitly constructs the acquirer with
  `accepted_terms=True` acknowledging the 5 U.S.C. § 13107 unlawful-use restrictions.

Form 201 request URLs, agency requests, login walls, HTML challenge/CAPTCHA pages,
and redirects off the selected URL are always refused with capture evidence retained.
HTTP 404/410 raises `DisclosureUnavailable` (unavailable at that locator, never proof
that an official has no report); HTTP 401/403 aborts without retry.

## Cover reading and multi-part Excel Form 278e parsing

`read_form278e_cover(body)` deterministically extracts native Form 278e cover fields
(filer name, position, agency, report type such as `Annual`, `New Entrant`, `Nominee`,
`Termination`, `Candidate`, or `Amendment`, native annual year or appointment/termination
period, form revision banner, and OGE digital signature date). When a cover page has
CID-corrupted font text or is image-only (such as the retained amended 2021 package),
it returns `CoverMetadata` with explicit `status="unreadable"` and a machine-readable
reason instead of guessing or running OCR, allowing callers to supply a reviewed
`cover_override` or leave the filing lookup-only.

`read_excel_278e(body, filer_name=..., report_year=...)` implements the reviewed
`excel_278e` layout profile across Parts 2, 5, 6, and 7:

- Supports reviewed Excel Form 278e revisions (`Updated July 2020` and `Updated Nov. 2021`)
  and tolerates legitimate section continuation pages that omit the repeated top-left
  revision banner once the section's opening page established a supported revision.
- **Parts 2, 5, and 6** (asset and income tables) support both 6-column tables and
  7-column grids where `Income Amount` splits statutory range bands (col 5) from exact
  dollar amounts (col 6), coalescing into `income_amount_raw` alongside `income_exact_raw`
  and verbatim `raw_cells_json`, and refusing if both subcolumns are populated at once.
  Note that `income_exact_raw` captures **only** the split column-6 cell present on
  `Updated Nov. 2021` forms; on `Updated July 2020` forms where `Income Amount` is a
  single unsplit column, exact dollar amounts appear in `income_amount_raw` with
  `income_exact_raw == ""`. Downstream normalizers must therefore classify bands,
  below/over-threshold ranges, and exact dollar amounts across `income_amount_raw`
  (treating `income_exact_raw` as layout provenance for the split column-6 cell rather
  than the sole source of exact figures).
  Full-width in-table `Endnote ...` rows are extracted into structured `endnotes` rather
  than failing row-label validation.
- **Part 7** (transactions) parses the 5-column transaction table into
  `result.transactions` with page-scoped row keys (`part7:p{page}:{label}`) so multi-page
  reports that restart `1.`..`20.` on each page never collide while same-page duplicates
  still refuse.
- Every parsed page checks the native labeled `Filer's Name` field against both the
  cover identity (`First Name MI Last Name` order) and the declared `filer_name` under
  whitespace-only normalization; spelling, case, punctuation and partial-name mismatches
  refuse. Every source slot (including numbered and unnumbered blank slots) is retained
  with original page number, `#page=N` locator, raw cells, cell bounding boxes, and full
  page text. No OCR, point estimates, or person aggregation is performed.
- `read_part6(...)` remains as a thin backward-compatible wrapper delegating to
  `read_excel_278e(..., sections=("part6",), report_types=("Annual",))`.

## Layout profile registry and explicit refusals

`LAYOUT_PROFILES` keeps `excel_278e` separate from `integrity_278e` and
`integrity_278t`, which remain explicitly unsupported until real retained Integrity
Form 278e and Form 278-T samples are acquired and visually reviewed. Form 278-T pages,
unreviewed form revisions, detected amendments, CID-corrupted text layers, and
image-only scanned pages refuse with `UnsupportedDisclosure` and zero OCR spend.

The byte and page bounds (`MAX_BYTES` and `MAX_PAGES` in `executive_disclosures.py`)
do not bound arbitrary PDF decompression; run unqualified PDFs within host resource
limits. The OGE [public access FAQ](https://www.oge.gov/web/OGE.nsf/publicresources_disclosure-faq)
describes Form 201, agency access, and statutory restrictions on unlawful use,
commercial use other than news/public dissemination, credit-rating use, and
solicitation. Ethics agreements remain separate documents and are outside this route.

## Reuse and reproducible evidence

Reviewed `PublicI/pfd-parser` at
`c2c6f9ace1aa5c47dda4a7b1432a46c3e33693f2` (MIT; repository last pushed
2022-02-11). It describes itself as alpha, relies on `pdfjs-dist ^1.6.483`, and
uses bespoke table/coordinate logic. It was inspected, not installed or qualified;
no candidate code was copied. The thin source adapter instead reuses the existing
`spicy-docs[pdf]` PyMuPDF table reader (`pymupdf 1.28.2`, AGPL-3.0/commercial
upstream licensing) with `PARSER_REVISION = "oge-278e-excel-multi/1"`. Pin the
backend version with retained runs when replaying and visually inspect table changes
before adopting another version.

The retained fixture and pin live in
[`tests/fixtures/executive_disclosures/`](../../tests/fixtures/executive_disclosures/),
and unit tests live in [`tests/test_executive_disclosures.py`](../../tests/test_executive_disclosures.py).
The SpicyRegs consumer route is `spicy_regs.pipelines.executive_disclosures`; its
docs describe local candidate building and downstream range normalization.
