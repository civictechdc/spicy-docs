# Observe source and extraction failures

SpicyDocs owns reusable observations of source responses and extracted text.
Applications retain the original bytes, join capture history, choose review
thresholds and decide whether to retry, reparse, OCR or accept an output.

| Input | Shared reader | Result and limit |
| --- | --- | --- |
| Complete retained HTML/XML bytes | `spicy_docs.reading.response_roles.assess_response` | Narrow publisher error, maintenance and Atom-feed structures, with the original body hash and byte-anchored fields. Quoted, mixed, ambiguous and unsupported structures stay `unassessed`. The default bound is 1 MiB. |
| A fetched answer | `spicy_docs.reading.error_pages.detect_error_page` | Existing wall, title and format checks plus the shared complete House/storage error checks. A structural match has family `publisher-response`; other advisory template observations do not become fetch refusals. Callers keep their existing recovery decisions. |
| Retained PDF bytes | `spicy_docs.reading.pdf_bytes.assess_pdf_bytes` | Header/version, stated linearized length, nearby EOF, terminal xref and bounded zero-tail facts. A file longer than its older linearization length can be an appended revision. No result certifies a readable or complete document. |
| PDF bytes needing a body identity alongside those facts | `assess_response(..., format="pdf", max_bytes=MAX_PDF_BYTES)` | The same facts and original SHA-256, with role `unassessed`. The explicit PDF ceiling is 64 MiB; larger documents need a dedicated reader. Empty input remains `empty_response`. |
| One extracted text string | `spicy_docs.extraction.quality.text_corruption_measures` | Replacement, control and private-use characters and Latin single-letter runs. Plausible wrong words and values can pass, so source fidelity remains unknown. |
| Related intermediate and final text | `spicy_docs.extraction.quality.compare_intermediate` | Bounded ordered token differences, preserving repetitions and original character spans. Missing input and budget limits remain explicit. Cleanup differences nominate review; they do not establish defects. |

The PDF observations reuse the same witnesses as document acquisition routes.
Only the last 64 KiB is scanned for a zero suffix; `zero_tail_scan_complete`
distinguishes an exact count from a lower bound. A missing nearby EOF or
unverified xref can also describe padding or repairable syntax. Use an actual
PDF reader and the raw pages before declaring a source unusable.
The `zero_filled_tail` issue requires enough zeros to fill the standard 1 KiB
trailer window; shorter terminal zero counts remain visible as facts.

The response and text measurements originated in Congressional Tech's retained
source review. Their shared tests preserve known publisher templates, quoted
counterexamples, Unicode behavior and refusal bounds. CT retains its accepted
reading identities, physical-page checks, inventory, retry state and search
review thresholds. Reusing these observations does not require a corpus OCR
rerun or turn a clean measurement into a source-quality guarantee.
