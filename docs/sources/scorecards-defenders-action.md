# Defenders of Wildlife Action Fund

`defenders_action.DefendersActionPDFReader` reads a named original Conservation
Report Card from the publisher's current document host. See
`defenders_action.SPECS` for admitted original renditions and their measured
member, page, item and glyph bounds. The 2005 first-session report and the
2005–2006 whole-Congress report remain separate editions.

## Source data and scope

The reader preserves every printed member, literal score and ordered criterion
cell, including replacement members, `Incomplete`, the unlegended `?`, unusual
name punctuation and missing at-large district cells. Native `NA` becomes `N/A`
in rating and result columns, following the user's selected normalization;
original codes remain in private inputs, the original source legend and rating
notes where applicable.

`SCORE` percentages keep their literal display text and directly printed number.
The reader preserves the published value even when a calculation from displayed
cells would differ. A primary metric, scoring weights, bonuses, contributions,
eligibility and official actions remain NULL unless disclosed by the source.

Each numbered source criterion becomes one item, with its exact title and
paragraph. The later report states roll numbers and dates; the earlier report
usually does not. Exact citations remain ordered occurrences. Different actions
on the same bill stay separate items. Preferred Yea/Nay is not inferred from
the publisher's narrative or from a plus/minus member cell. The later report's
dates do not supply a session. The earlier cover explicitly states `1st Session`.

Publisher methodology includes the selected introduction, original legend,
incomplete-score note and criterion paragraphs with original page locators.
The later report's item-page legend says `Voted For Conservation` while its
grid says `Voted With Us`; both remain explicit, and result meanings follow the
grid's printed legend.
The full privately retained native member grid is not copied into a public
methodology field. `www.defendersactionfund.org` is the original printed site;
these historical files do not establish its current operation.

## Acquisition and admission

The caller supplies pinned qualified observations and an existing private
retention callback. The reader uses the shared bounded `ScorecardContext`,
`require_reviewed_pdf` and `retain_qualified` helpers. It validates exact URL,
source hash, PDF completeness, every grid page and row ordinal, complete member
and item populations, literal glyph counts and private observation retention.
A second byte-identical source acquisition must finish before an accepted
snapshot can close. An HTTP error, missing or changed PDF, partial observation,
unknown rendition or failed retention refuses the whole snapshot.

`list_scorecards()` returns only the configured admitted rendition. It does not
claim a complete historical archive or treat a failed route as zero editions.
The host may use its existing bounded Zyte recovery for a public transport
blocker; the reader does not select a transport or introduce another OCR path.

## Qualification and evidence

Qualification retains the existing Docling/OvisOCR2 pilot and schema-oriented
Gemini outcomes (`gemini-3.8-flash`, medium thinking). The outcome describes
members, scores and ordered criterion results. Every original grid page was
compared with its native text; conflicting model candidates and direct-render
adjudications remain private. Independent admission re-extracts the original
native pages and checks every item title, paragraph, date, roll and citation
before complete-family retained replay.

Original PDFs, page images, raw models, context, corrections and complete table
references stay in the private campaign corpus. Public evidence defaults to
`hash_only`; `full` refuses because redistribution rights are unestablished.
See `tests/test_scorecards_defenders_action.py` for fictional regressions and
the retained campaign handoff for real-source pins, comparisons and gates.
