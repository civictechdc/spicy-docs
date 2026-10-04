# AFGE recent annual score grids

`AFGERecentPDFReader` reads qualified recent annual editions from the
[original AFGE voting-record archive](https://www.afge.org/take-action/afge-on-capitol-hill/issue-papers--voting-records/).
See `QUALIFIED_EDITIONS` in `afge_recent_pdf.py` for exact original URLs, source
hashes, per-page population bounds and publisher-specific topic/column mappings.
The [older annual reader](scorecards-afge-pdf.md) and
[current tracker reader](scorecards-afge.md) retain their separate source shapes.

The reader requires exact qualified observation bytes and an injected private
retention callback. Shared bounded acquisition records the original PDF, checks
its complete reviewed hash and verifies an identical reread before acceptance.
A changed original, incomplete member/item/cell population, changed legend or
period, unbound mapping, or failed private retention refuses the entire edition.
Public evidence defaults to `hash_only`.

## Source topics and scoring columns

Numbered publisher topics remain distinct from their individual described
actions and the score grid's ordered columns. A confirmation topic can contain
multiple nominations; a funding topic can contain multiple bills and preferred
positions. `scorecard_metric_items` preserves each distinct grid participation,
and `scorecard_member_item_results` assigns a distinct result ID to every cell.
Topics with several actions have no invented single date, roll call or target.

All described actions survive even when they do not appear in the score grid.
The qualified 2024 House original lists funding roll calls and a Social Security
action absent from its published grid. Their topic observations and citations
remain available; the reader creates no member results for absent columns.
The source's declared scoring statement, enumerated descriptions and complete
grid population retain their separate count bases.

Most column/topic associations use exact publisher roll numbers. One qualified
Senate association uses the unique original phrase “supplemental appropriations”
to connect a grid heading to its action description. The narrative roll remains
NULL while the grid's explicit number remains a citation. The versioned mapping
uses publisher source context and never joins official congressional records.

## Ratings, annotations and periods

Literal percentage signs stay in `value_text`. The exact numeric portion is
optional decimal text. The printed legend supplies the meanings of `R`, `W`,
`?` and `I`; unexplained `(W)` tokens remain distinct with no inferred meaning.
Official actions, contribution values, numerical weights, formulae, eligibility
and score reproduction remain unassigned.

Member names, party, state headings, district and row context remain literal.
Partial names, reversed names and mixed full/abbreviated state headings do not
gain official expansions. Missing House districts remain NULL. Source placement
can itself be inconsistent: the 2024 House grid prints `Wicker` without a district
and places `Duncan` below `RI` before the following `SC` heading. Those source
contexts remain visible rather than receiving official-data corrections.

Bold type and attached asterisks retain the publisher's co-sponsorship statements
and the original priority-legislation lists. They do not gain bonus points or
per-bill member actions. The priority-legislation statement covers the full
Congress; the vote-rating statement covers an annual session. Separate literal
period observations prevent the broader annotation period from being relabeled
as an annual rating. Conflicting native bill citations and action statements
also remain observations.

## Qualification and history

Private receipts live under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/afge/`.
See `2024-qualification/qualification.json`, `source-reconciliation.json` and
`shared-replay.json` for measured populations, exact source/reader/asset pins,
native comparisons and fresh-ID replay. The comparison rereads every original
page and checks every member, score, ordered cell, topic, participation and
priority-legislation entry.

Shared `DefaultReader` retains native content, font/coordinate observations and
page images. Gemini `3.8-flash` medium outcomes use data-shaped member, grouped
action and edition schemas. Shared Docling defaults and OvisOCR2 retain separate
candidate observations for representative chamber grids. Raw model candidates,
refusals, prompts, settings, native disagreements and geometry-backed correction
receipts remain unchanged. Earlier available originals retain exact qualification
actions in the private `archive-discovery.json`; pending editions are not empty
or unsupported source snapshots.

Run focused checks with
`uv run --frozen pytest tests/test_scorecards_afge_recent_pdf.py`.
