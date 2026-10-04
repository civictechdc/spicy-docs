# NFIB federal scorecards

`nfib.py` reads the National Federation of Independent Business's original
`how-congress-voted` page and its linked candidate scorecard. The publisher
selects one public Quorum sheet for each chamber. Each sheet has complete JSON
member and column caches plus a CSV export of the displayed cells. The reader
reconciles source row counts, member order, visible columns and action labels,
then rereads both complete sheets and the publisher selections.

The live sheets are the `119-current-quorum` edition. Dated downloadable
reports are distinct source renditions; their periods, actions and populations
can differ from the continuously updated sheets. Historical reports remain
available for separate qualification. A Guardian of Small Business award list
alone does not establish a complete member scorecard.

The reader preserves the published `Score` cell and hidden numeric measurement
caches. Formula dependencies become source component links; the reader does
not evaluate formulas. Blank primary score cells remain null. It retains the
publisher's 70 percent award threshold and every source configuration field,
including cache entries outside the selected roster as methodology context.

Member identities use Quorum IDs with the literal name, chamber, party, state
and district printed in the display label. Action IDs are Quorum vote IDs.
Bill citations in column titles are retained separately. Quorum IDs do not
establish official roll numbers. Displayed `Support`, `Oppose`, `Present` and
`Delegate` cells remain those literal values; no official vote or publisher
target is inferred from them.

Acquisition requires bounded HTTP callbacks and defaults to public
`hash_only` evidence. Blocked publisher HTML can use the existing Zyte
transport. Original JSON, CSV and HTML bodies remain in private captures.
HTTP errors, incomplete exports, unreviewed column types or enum labels,
changed periods and unstable rereads refuse the whole edition update.

Dedicated synthetic fixtures and tests cover these refusals, literal values,
blank scores, delegates, source formula links and stable rereads. The retained
original-source qualification receipts record measured source populations,
table counts, parser version, hashes and replay results.
