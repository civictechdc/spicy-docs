# Reproductive Freedom for All annual scorecards

`ReproductiveFreedomPDFReader` reads a named original annual federal scorecard
from the publisher's
[download archive](https://reproductivefreedomforall.org/resources/congressional-records-downloadable-pdf/).
It accepts pinned reviewed facts and a private retention callback, verifies the
original PDF, emits source tables, and rereads that PDF before accepting a
complete snapshot. See `SPECS` in
[`reproductive_freedom.py`](../../src/spicy_docs/sources/scorecards/reproductive_freedom.py)
for admitted editions, exact original URLs, measured populations and pins.

The qualified `2024` rendition states `118TH CONGRESS, 2ND SESSION`; the `2025` rendition states `119TH CONGRESS, 1ST SESSION`.
Its filename mentions Senate grids, but the complete original includes both
chambers. The scoring year differs from the storage path's year. Neither a
storage date nor a proof filename becomes an inferred publication date or a
different scorecard period. A configured listing describes only its reviewed
named edition, rather than claiming publisher-wide discovery.

## Source members, ratings and cells

Completeness means every printed source row and action cell, including
replacement, deceased, resigned and vacant observations. The reader invents
no congressional roster or missing member. Stable source keys use literal
chamber, state, district and name. All capitals, accents, initials, honorifics,
`AL` district labels and parenthetical annotations survive. No official member
identifier or outside identity correction is supplied.

The `%` column contains plain integers and `N/A`; literal integer scores retain
their printed spelling without an added percent sign. Numeric helper values
copy those disclosed numbers. They do not calculate scores. A blank rating
remains NULL. The user-requested normalization changes source `NA` and lowercase `n/a` to `N/A` in native
rating columns while notes retain its source spelling.

Every displayed action cell has a row, including blank cells. The Texas
`VACANT (Sylvester Turner dec. 3/5)` row has a blank rating and blank action
cells. Its complete source row survives with NULL values. The other printed
`VACANT` observation uses literal `N/A` values. Neither vacant observation gets
an inferred member identity or party.

The original legend uses all capitals for `DEMOCRATS`, initial capitals for
`Republicans` and italics for `Independents`. Party values retain those literal
legend terms. Some names combine an uppercase first name with a mixed-case
`Mc` surname or another mixed-case surname. That presentation does not strictly fit either capitalization
rule. Their parties remain NULL; member notes retain exact names, source font
names, model observations and the reason for withholding a party. The reader
does not consult an external party record to repair the source.

## Items and source methodology

House and Senate numbered items remain distinct, including repeated actions on
the same bill, motions, cloture, amendments and confirmations. Source dates,
short titles, action labels, preferred-position statements, differently spaced
bill citations and unnumbered amendment descriptions remain attributable to
their original occurrences. Undisclosed roll numbers and nomination identifiers
stay NULL. Contextual or descriptive citations do not become invented official
IDs.

The PDF's `+` and `-` cells describe the publisher's comparison with its preferred
position. They are not official yea/nay actions. `A`, `I`, `P`, `L`, `N/A` and
blank cells remain distinct. A glyph receives a meaning only when its exact
form appears in the original legend. Official actions, numerical item weights,
eligibility calculations, contributions and score-reproduction formulas remain
undisclosed. The publisher's statement that a total score may reflect a past
vote or a confirmed position remains explicit. No primary metric is invented.

Public methodology includes factual item fields and the short source legend.
Complete explanatory paragraphs and model conversations remain private
evidence. Source page coordinates identify physical PDF pages, which can
contain multiple printed pages. PDF layout does not become the data model.

## Qualification, archive and recovery

Private campaign evidence lives under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/reproductive_freedom/`.
See the edition-specific `original-comparison-qualification-<year>.json`,
`original-reread-receipt-<year>.json`, `<year>-qualified-v2/` and
`frozen-handoff-2024-2025-v2.json`. The prior `2025-qualified-v1/` and
`frozen-handoff-2025-v1.json` remain immutable.

Shared extraction retains complete native text, raw font spans, table
observations and original renders. Gemini 3.8 Flash medium emits data-shaped
member and item outcomes. Independent source comparison caught adjacent Senate
column shifts despite empty model uncertainty arrays. Narrow original crops
with their numeric headers resolved those shifts. Incomplete corrective
outcomes remain refused evidence; a schema keyed by exact source item numbers
established complete corrective results. Native byte encoding and visible
source strokes reconcile model whitespace and alternate dash code points.
Public cells retain original glyphs established by native text or a directly
reviewed source image. In 2024, three Ohio cells have visible glyphs but missing
native text spans. Original row crops and independent keyed recognition establish
their values; the incomplete native layer remains retained. A missing text span
does not establish a blank source cell. A mistaken corrective crop and an invalid
model glyph remain explicit refused attempts.

The 2024 PDF applies a shear in the original text matrix to render italic names
while its font name omits `Italic`. Reviewed native transformation observations
establish the source's italic party presentation and survive in member notes.
No external party record supplies that observation. A source item with no separate
action label retains NULL in its methodology; its disclosed title, position and
date remain complete.

The original reread agrees byte-for-byte. Every member field, rating, action
cell and item fact passes direct original comparison. Ordered retained replay
consumes both original captures and reproduces the exact table reference.
The verifier writes new receipts without rewriting frozen inputs.

The observed archive advertises annual originals from 2013 through 2025, all
retained with complete native page streams. The 2024 and 2025 renditions qualify separately. Earlier historical
qualification continues separately. The live HTML directory and vote pages expose different annual
member/action renditions; they remain attributable discovery inputs until
their own completeness proof exists. The PDF reader does not silently merge
them or infer publisher retirement.

A changed original or observation pin, HTTP refusal, incomplete reread, missing
row or cell, duplicate identity, unsupported glyph, uncertain recognition or
failed private retention refuses the update. The caller preserves prior rows.
The reader performs no model call at ingestion time. Redistribution rights
are unverified; public evidence supports `hash_only` or `metadata_only`, while
`full` refuses.

```sh
uv run --frozen pytest tests/test_scorecards_reproductive_freedom.py
uv run --frozen ruff check src/spicy_docs/sources/scorecards/reproductive_freedom.py tests/test_scorecards_reproductive_freedom.py
```
