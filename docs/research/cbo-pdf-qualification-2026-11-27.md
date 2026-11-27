# CBO PDF-Only Qualification & Rendered/LLM Parity (November 27, 2026)

Ticket `ss-938z`. Completes the rendered/LLM numeric parity oracle across all 241
verified primary page/PDF pairs (2,050 non-null numeric cells) and reconciles the
5 PDF-only 119th-Congress CBO cost estimates confirmed across all 44 Common Crawl
index slices (`unread_indexes = 0`).

## Measured Route Comparison (241 Verified Primary Pairs, 2,050 Numeric Cells)

| Route | Tested population | Numeric cells matched | Exact answers / units / periods | Disagreements |
| --- | --- | ---: | ---: | --- |
| PyMuPDF native (`DefaultReader`) | 241 primary page/PDF pairs | 2,050 / 2,050 (100.0%) | 241 / 241 | 0 |
| Optional pypdf (`PypdfReader`) | 241 primary page/PDF pairs | 2,050 / 2,050 (100.0%) | 241 / 241 | 0 |
| Gemini Vision structured (`gemini-2.5-flash`, `thinkingBudget=0`, 150 DPI) | 241 primary page/PDF pairs | 2,028 / 2,050 (98.93% raw; 2,028 / 2,028 = 100.0% on 239 returned) | 239 / 239 returned | 2 `RECITATION` blocks on public-domain CBO footer prose (`61607`, `61653`); 0 numeric misreads |
| Gemini Vision structured (`gemini-2.5-flash` + `gemini-3.8-flash` fallback on `RECITATION`) | 241 primary page/PDF pairs | 2,050 / 2,050 (100.0%) | 241 / 241 | 0 numeric misreads (15 non-boolean flag-coercion notices + 2 Unicode minus/en-dash literal notices on `2.5-flash`, all with exact typed numeric cells and exact literal answers) |

On all 5 PDF-only 119th-Congress items (`61402`, `61407`, `61575`, `62227`, `62593`),
PyMuPDF native, pypdf native, and rendered Gemini Vision structured extraction agree on
all **45 / 45 (100.0%)** non-null numeric cells, all 5 answer sets, all 5 period triples,
and all 5 source units.

## Publication-to-PDF Identity Rule (`verified-feed-pdf-content-match/1`)

An audit of all 241 verified primary page/PDF pairs proved that `0 / 241` CBO PDFs embed
their own `publication_id` in PDF text, metadata/XMP, or URI links. When no archived
`/publication/<id>` page exists across all 44 Common Crawl slices, filename-only
`bill_month` matching remains refused. `identity_from_feed_pdf` admits a PDF-only original
only when all five independent checks pass simultaneously:

1. Valid canonical `https://www.cbo.gov` PDF URL (no query/fragment) and verified WARC pin;
2. The feed item names a single bill that appears uniquely once in that Congress's CBO feed;
3. The PDF URL path matches `bill_month_document_paths`;
4. Page 1 parses as a valid CBO cost-estimate card (refusing supporting baselines such as
   the Toxic Exposures Fund PDFs `61413`, `61399`, `61454`);
5. The PDF's printed publication date, heading, and committee/stage subtitle match the
   pinned feed item's `Date`, `Title`, and `Description`.

All 5 PDF-only 119th-Congress items pass all five checks (`5 / 5`), with PDF `CreationDate`
timestamps 9 to 37 minutes before the feed's `Date` and visually verified 150-DPI Page 1
renders. Full receipts, JSONL API logs, PNG checksums, and the offline 777-row additive
candidate proof live under `output/ss-938z-parity-20261127/`.
