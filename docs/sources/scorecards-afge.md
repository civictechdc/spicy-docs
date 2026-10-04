# AFGE federal voting records

`AFGEReader` reads the publisher's [2025 voting tracker](https://www.afge.org/take-action/legislative-resources/legislative-bill-tracker/voting-record-tracker/)
and its linked House and Senate PDF score grids. The native HTML supplies vote
explanations, preferred positions, dates and original legislative links. Reviewed,
data-shaped PDF observations supply the complete printed member populations,
percentage ratings, member notes and ordered action cells.

The reader requires exact qualified observation bytes and an injected private
retention callback. It uses the shared bounded `ScorecardContext` acquisition and
`retain_qualified` evidence check. Changing an original PDF or the selected HTML
facts refuses the complete update until the new rendition is reviewed. Every
original is reread before acceptance. Public evidence defaults to `hash_only`.

## Source fidelity

The year comes from the tracker introduction. The edition's Congress remains
NULL; exact Congress/session identifiers inside individual official vote links
remain citation occurrences. The H.R. 1968 description is one publisher item
with three distinct scoring participations: House final passage, Senate cloture
and Senate final passage. Both Senate cells remain separate.

Percentage signs remain in `value_text`. The numeric portion is an exact
optional decimal field. `R`, `W`, `?`, `*` and blank cells remain literal source
tokens; the selected current originals do not print a token legend. Official
actions, item weights, formula, eligibility and grade reproduction remain
undisclosed. Member notes remain on the source member and rating without
inventing which action they adjust.

Member keys include the source chamber, physical page, source row ordinal, printed
state/district and name. This preserves a member printed twice at a page boundary.
Source party `E` and state spelling `New Hamshire` remain unchanged. Where the
native text contains a full string but its rendered final glyph is clipped, both
observations remain in the reviewed PDF facts and chamber source observations.
No official name expansion, state crosswalk or member identity inference runs here.

## Qualification and history

Campaign receipts live outside the repository at
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/afge/`.
See `current-qualification/qualification.json`, `source-reconciliation.json` and
`shared-replay.json` for measured populations, original hashes, per-page counts,
model corrections and replay evidence. Original model outputs, schemas, prompts,
settings and rendered inputs remain under `current-semantic/`. Shared Docling
defaults and OvisOCR2 observations from the first grid page of each chamber remain
under `docling-corroboration/`; final rows are checked against every original
native page and semantic page outcome.

The [publisher archive](https://www.afge.org/take-action/afge-on-capitol-hill/issue-papers--voting-records/)
also links earlier PDFs and legacy HTML pages. Their originals and exact remaining
qualification actions are retained in `archive-discovery.json`. This reader's
supported scope is the named 2025 rendition; available historical renditions
remain pending qualification and are never represented as absent or unsupported.

Run the focused behavior checks with
`uv run --frozen pytest tests/test_scorecards_afge.py`.
