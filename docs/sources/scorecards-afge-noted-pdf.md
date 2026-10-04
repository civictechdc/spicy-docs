# AFGE annual scorecards with numbered End Notes

`AFGENotedPDFReader` reads a qualified original annual PDF and retained semantic
facts. See `QUALIFIED_EDITIONS` in
[`afge_noted_pdf.py`](../../src/spicy_docs/sources/scorecards/afge_noted_pdf.py)
for the available named editions, exact original URLs and input hashes.
The [publisher index](https://www.afge.org/take-action/afge-on-capitol-hill/issue-papers--voting-records/)
links the source archives. The
[2023 original](https://www.afge.org/globalassets/images/apps/legcon/2024/2023-voting-record_feb8.pdf)
provides grouped vote descriptions, chamber grids and numbered member End Notes.
No external rating API is established by this PDF rendition.

The input must include the complete original, the reviewed observation bytes
and an observation-retention callback. Shared `DefaultReader` exposes native
text and page images. Gemini structured outcomes use data-shaped member,
topic, action and note fields. Shared Docling defaults and OvisOCR2 provide
retained corroboration. Acquisition does not invoke a model or silently accept
new model output. A changed original or observation hash requires qualification.

Printed topic numbers may repeat. The reader keeps `publisher_item_id` literal
and identifies topics by chamber and original occurrence order. Each ordered
grid column has a separate participation ID, so multiple selected votes inside
one topic retain separate member cells. Original bill, amendment and nomination
citations remain literal, including conflicting publisher designations.

The 2023 source labels bare numeric ratings `AFGE Score %`. The reader retains
the printed number in `value_text` and the header unit on the metric. It keeps
blank cells distinct from `?` and `I`. `R` and `W` describe the publisher's
alignment; they do not supply an official congressional action. Numeric weights,
score formulas, contribution values and per-item eligibility remain absent when
the publisher does not disclose them.

Each numbered End Note remains a source methodology observation. A member's
literal reference links to the original note text and PDF locator in
`notes_text`. The reader preserves the source's names, number gaps and ordering.
It does not substitute a grid name for a different name printed in a note,
assign a general note to a particular action, or invent bonus points from
credited absences or parliamentary actions.

The Kalpana Kotagal confirmation has a named source topic without a prose roll
number. The source grid separately prints `Kalpana Kotagal EEOC Confirmation
(184)`. A pinned publisher-specific title association connects that grid column
to the unique nomination action. The prose roll and undisclosed nomination ID
remain null. The explicit grid citation stays in `references_json`.

Completeness requires the pinned original, every named member row and rating,
all ordered grid cells, every topic occurrence, every numbered End Note and its
member reference, exact chamber/page counts, and an identical source reread.
Missing pages, members, cells, notes, ambiguous associations, HTTP failures or
source changes refuse the entire edition. Preserve the prior published scope
after a refusal. A historical edition remains available when its landing-page
link disappears.

The private campaign receipt directory holds ordered captures, raw model
outcomes, reviewed native facts, rendered correction crops, qualification and
independent original-source comparison. Preserve those records together. Public
source evidence defaults to `hash_only`; redistribution rights remain unknown.
Earlier available AFGE editions require separate source qualification using
their own glyph legends, periods and note structure.

Focused checks:

```sh
uv run --frozen pytest tests/test_scorecards_afge_noted_pdf.py tests/test_scorecards_common.py
uv run --frozen ruff check src/spicy_docs/sources/scorecards/afge_noted_pdf.py tests/test_scorecards_afge_noted_pdf.py
uv run --frozen ty check src/spicy_docs/sources/scorecards/afge_noted_pdf.py tests/test_scorecards_afge_noted_pdf.py
```

The 2022 original additionally labels its score header `AFGE Score (%)` and
preserves leading-zero House districts. Its Senate Omnibus narrative explicitly
names roll `#412`; the grid separately labels `Omnibus (421)`. The reader keeps
both citations and records the title-based source association as a source
conflict. It does not correct either roll or substitute an official vote. Literal
`SA 5185` citations remain amendment observations without conversion to an
invented canonical identifier.
