# National Retail Federation federal scorecard

The [`nrf` reader](../../src/spicy_docs/sources/scorecards/nrf.py) acquires the
original [publisher index](https://nrf.com/advocacy/action-center/congressional-voting-scorecard)
and the House and Senate routes that it lists for one Congress. It reads the
complete HTML member grids, item descriptions and image legends. See the
retained qualification entries for the exact captured editions and source
pins. This rendition exposes no external rating API.

`list_scorecards(context)` returns the publisher's labelled periods and paired
chamber routes. `acquire_scorecard(edition, context)` checks that selection,
reads both chambers, and repeats the grids and index before accepting one
complete observed snapshot. Source filters, pagination, inconsistent grid
widths, unrecognized image outcomes, missing item descriptions, altered
legends and changed rereads refuse the update. Transport failures and missing
grids cannot establish an empty chamber. A chamber without a grid must state
the publisher's literal “No data is available” message.

The output preserves a grid without creating an aggregate score. Metrics,
member ratings and metric participation remain empty. Each publisher item
keeps its own native identifier, title, header, complete description and
linked letter URLs. Repeated actions on a bill remain separate items. Source
dates and explicit roll numbers survive; sessions are not inferred from a
date. References retain each citation occurrence and the explicit Congress
period. Linked letters remain unfetched references in this rendition.

Item types follow the disclosed title. Explicit committee votes,
cosponsorship and letter co-signers remain distinct from roll calls. A
bill-only title remains a bill observation; the publisher's internal item
identifier prefix does not establish an action. Explicit publisher positions
retain their literal statement, including punctuation and spacing. Prose
without an explicit position does not create one.

Every member/item cell survives. Image `alt` values retain “supports nrf's
position”, “opposes nrf's position” or “absent”; an empty cell retains an empty
string and the source legend's “blank = no data” explanation. `action_text`,
contributions and scoring eligibility remain null. In particular, “absent”
on a cosponsorship grid does not become an official missed vote or an inferred
non-cosponsorship observation.

Member names, party text and district text come from the publisher's displayed
name. State abbreviations and member IDs come from the publisher's profile
link; the full display, state name and profile URL survive in notes. A literal
`null` party string remains that string. IDs are publisher IDs without an
asserted external namespace. Stable member keys use chamber, publisher ID,
link state and displayed district; no official member matching occurs here.

The completeness proof covers the full published HTML pages observed in the
capture. NRF does not state independent numeric population counts on these
pages. Snapshot metadata distinguishes observed complete row/column counts
from absent publisher-declared counts and retains explicit no-data chamber
statements. It does not establish a complete official congressional roster
or a finalized edition. Public evidence defaults to `hash_only`; rights for
republishing the original HTML or linked letters remain unestablished.

The bounded synthetic inputs and refusal checks are in
[`tests/fixtures/scorecards/nrf`](../../tests/fixtures/scorecards/nrf) and
[`test_scorecards_nrf.py`](../../tests/test_scorecards_nrf.py). Private live
captures, direct raw-source comparisons, ordered replay receipts and frozen
integration entries belong in the campaign corpus rather than this repository.
