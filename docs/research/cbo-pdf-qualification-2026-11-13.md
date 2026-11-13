# CBO card qualification, November 13, 2026

The ordinary bill-family path can now add retained archive-page cards using one
shared JSON Schema. The complete owner-selected 119th population remains open;
the retained controls do not replace that scope or qualify a PDF production route.

The evidence directory is the workspace's
`output/source-completion-20261113/lanes/cbo-estimates/`. Its
`pages-acquisition/selected-pages.json` pins the final feed and retained
index/page/PDF receipts. `candidate-qualified/cbo_archive_population.json`
accounts for every selected feed item. The feed SHA-256 is
`910aab108ffb03d9be9aa5c7109dd35551ef7133cbc919eaa5c410848d2516d9`,
captured with items through September 17, 2026. The owner-approved page run used 931 additional Common Crawl reads and
10,859,071 response bytes, separate from the historical 193/200 accounting.
It retained all 926 missing latest pages within the grant: 1439.8 seconds,
0.216 GiB peak process-tree RSS. `RESOURCE-COMPLETE.json` retains the bounds
and the admitted source-evidence artifact.

The complete selected feed now accounts for 1,196 items: 772 cards, 174 genuine
no-card pages, five unresolved bill/month PDF-only candidates and 245
neither-observed items. All 946 indexed status-200 pages are retained; no parser
refusals remain. Five index slices remain unread. These are observations against
this pinned population, not proof of publisher absence.

Full-population qualification exposed twelve valid layouts missed by the prior
sample. The fixes retain printed billions while converting exactly to whole
millions, preserve blank measure absence with explicit unreviewed-appropriation
notes, recognize a literal footnote marker, and keep committee components plus
the publisher-stated total as ordered `reported_measures`. `source_unit`, native
labels and literals, `notes` and source coordinates preserve the evidence.
Five additional original tables were rendered locally and visually inspected;
see the lane's `visual-review.md` and exact WARC controls in
`tests/fixtures/cbo/archive/observed-20261113.json`.

## PDF readers and measured controls

The maintained backends were inspected before adding the CBO-specific layout
reader: `extraction/pages.py` (PyMuPDF), `extraction/pypdf.py`, and
`extraction/docling.py` (rendered Docling/Apple Vision). No PDF backend was added.
`pdf-comparison.json` records the exact originals, explicit publication-page PDF
links, per-route elapsed time and disagreements.

| Route | Tested population | Result | Selection status |
| --- | --- | --- | --- |
| PyMuPDF native | Every explicit page/PDF pair among the retained originals: see the publication identities in pdf-comparison.json | All period labels, financial literals and answers equal the independent page cards | Bounded control only |
| Optional pypdf | Same retained pairs | Same agreement | Bounded control only |
| Rendered Docling/Apple Vision | Not run in this lane | Requires admitted work over the complete paired population | Pending |
| Structured model | Injected interface/failure control only; no paid calls | Schema, request identity and retained conversation checked; accuracy unmeasured | Paid extraction remains held |

Both native backends agree on all nineteen explicitly page-linked retained PDF controls. One retained bill/month candidate remains unresolved. This remains a subset of the complete archive-paired 119th population.

The comparison records individual elapsed times, including import/startup cost;
it is too small to establish a backend performance ranking. The owner-required
full paired comparison, separate native/model 99.5% parity and review of every
disagreement remain required. No primary PDF backend is selected by this work.

## Identity and source review

`identity_from_page` requires the validated publication page's explicit PDF link
and original pin. Bill/month matches remain candidates. The paired controls reviewed here do not establish an independent publication
number for the PDF-only candidates.
The consumer admits no PDF-only rows from this bounded work.

The accepted [D12 original review](cbo-archive-visual-review-2026-10-30.md) is reused
only for matching originals. Fresh hash checks matched its original page/PDF
sample, and `source-value-replay.json` matched all 144 financial cells in the
previous accepted retained-page candidate. `visual-review.md` records two
re-inspected first-page images, their original pins and the sample limits.
The required original review of 20 qualified PDF-only cards remains unavailable;
paired controls do not satisfy it.

## Shared schema and recovery

`schemas/cbo_estimate_cards.py` declares the single JSON Schema and generated
table columns and types. It imports only standard-library and schema modules.
`sources/cbo.py` owns row shaping and runtime semantic validation against that
same definition. Page parsing, PDF observations and the existing injectable
structured interface share those source helpers. Literal answers retain
thresholds; only a leading Yes/No yields a typed flag. An asterisk or unestimated
amount retains its literal with a null numeric value. Model observations retain
the existing conversation and a request digest; they remain observations.

The schema declares Draft 2020-12 for DocSpec's existing `jsonschema_rs` adapter.
That adapter's compilation probe requires `jsonschema_rs` in the shared runtime;
the current source/consumer environments lack it. The Python schema compiler and
focused source checks pass. Shared runtime adoption, both full landing gates,
mirrored-live comparison and independent integration acceptance remain with the
coordinator. No release or public publication is claimed.

## Approved PDF batch and identity findings

The separate approved exact-member batch is retained in the lane's
`pdf-acquisition/selected-pdfs.json`; `PDF-RESOURCE-COMPLETE.json` records its
requests, bytes, pacing, interruptions, recovery and resource limits. The prior
page grant and historical accounting remain separate. Original captures and
negative evidence are retained through `CaptureEvidence` and the central archive.

The expanded native replay exposed valid printed billions, footnote-letter
amounts, non-boolean answers, revised dates and reconciliation headings. The
source-owned reader preserves these literals and the complete first-page tail,
while `reported_measures` retains every recognized financial row. Unknown cells
continue to refuse. The unchanged schema and ordinary page-card table remain
separate from PDF observation qualification.

An explicit page link can name supporting material. Three linked candidates
(publications 61413, 61399 and 61454) point to the same Toxic Exposures Fund
baseline from footnotes; their primary estimates have different `View Document`
links. `identity_from_page` now requires the primary link under the distinct
`verified-publication-page-primary-pdf-link/1` rule. All original explicit links
remain available, and no prior page-card field is rewritten. The ordinary archive
caller uses primary estimate links when selecting PDF candidates.

The previously multiple-link page 61851 identifies `s1139.pdf` as primary. That
member is outside the approved exact batch and remains an explicit input gap.
See the lane's population, native comparison, findings and bounded original
visual review for the final measured outcomes. This evidence does not replace
the complete paired 119th population, rendered comparison, separate model parity,
PDF-only identity or required PDF-only visual population. No PDF production
backend or PDF-only table row is selected by this work.
