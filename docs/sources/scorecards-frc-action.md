# FRC Action congressional scorecards

The explicit reader in
[frc_action.py](../../src/spicy_docs/sources/scorecards/frc_action.py)
acquires the original [publisher scorecard](https://www.frcaction.org/scorecard),
its House and Senate wrappers, and each wrapper's public Quorum sheet.
Call `list_scorecards(context)` for current and publisher-advertised
PDF editions, then `acquire_scorecard(edition, context)` for the
qualified current rendition. Scheduling, official identity resolution and
publication remain downstream.

The publisher's iframe selects the sheet slug. The source client uses:

- GET `https://www.quorum.us/api/sheet/<slug>/?fetch_cache=true&archived=false`
- GET `https://www.quorum.us/api/sheet/<slug>/?format=csv&archived=false&is_public_sheet_download=true`

JSON supplies literal member and column IDs, source filters, cached measurements,
and formula references. CSV supplies the publisher's reported scores and complete
visible item cells. A JSON formula with no cached value does not authorize a
local calculation. Quorum IDs keep the `quorum` namespace; numeric
resemblance to another civic-data ID is not a crosswalk.

The reader requires a public, unarchived, complete in-memory sheet; JSON
`row_count` must equal the unique member population and CSV rows at EOF.
Every CSV member and visible column must agree with the JSON order and names.
Both wrappers and complete JSON/CSV source facts must agree on reread. Cache
maintenance timestamps remain in captures but do not establish score drift.
Truncation, transport refusal, an unknown column shape or source disagreement
refuses the whole snapshot.

Scores remain literal decimals, with `%` recorded as the metric unit.
Blank final scores preserve ungraded members without creating zero ratings.
Blank item cells remain `result_text=""` and `action_text=NULL`.
Native Support/Oppose cells are publisher observations, not official Yea/Nay
votes. Source district values remain literal, including distinctions from the
publisher's display-name district.

The current HTML narratives disclose fewer House items than the complete grid.
Undisclosed descriptions, preferred positions and legislative citations stay
null. Exact reviewed title pairs associate the disclosed narratives with source
columns, including “PROTECT Kids Act” and “Stopping Indoctrination and Protecting
Kids Act.” The linked original Clerk roll page confirms the latter publisher
narrative's bill/action. Changed aliases require qualification. Compound bill
and amendment citations remain separate occurrences.

The welcome text and JSON state Second Session, while the source narrative
caption says 1st Session. Both observations survive. The reader does not repair
the caption or infer a bill's Congress from its calendar year.

`list_scorecards` exposes the original PDF archive without treating
it as current-only coverage. Historical acquisition requires qualified, complete
DocSpec/Gemini semantic outcomes and currently refuses before producing rows.
Private campaign receipts retain each advertised edition's original route,
resolved PDF, body pin, acquisition disposition and exact extraction action.
Captured originals are available inputs, not qualified historical records.

Use the shared bounded transport and `hash_only` public evidence by
default. The public sheet requires no API key or password in the qualified
observations; redistribution rights and a durable API service agreement remain
unestablished. See the dedicated publisher and public-sheet tests for admission
and refusal examples.
