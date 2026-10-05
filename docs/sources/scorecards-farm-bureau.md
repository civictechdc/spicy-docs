# American Farm Bureau Federation key-vote tables

`scorecards.farm_bureau` reads the named original archived Congress 115 Senate
tables from the publisher's `scorecard.fb.org` application. The
[original overview](https://web.archive.org/web/20171121171212id_/https://scorecard.fb.org/partials/home)
names the Congressional Voting Record; its
[selection criteria](https://web.archive.org/web/20180410203306id_/https://scorecard.fb.org/partials/scorecard)
describe key floor votes. The original application code establishes the
Congress and chamber filters and the complete client-side member list.

The reader selects every Senate item for Congress 115 from the native key-vote
catalogue and consumes each item's complete member response. It retains the
publisher's item IDs, roll numbers, session, epoch date text, titles, rationales,
citations and `approve`/`oppose` positions. Nomination references remain
nomination references. No bill or official action is invented for them.

Members keep their original IDs, displayed names, parties, states and literal
`false` district values. A Bioguide identifier is declared only where the
source's own Bioguide photo URL explicitly names it. Other publisher IDs remain
untyped. Original name components, portrait URLs and identity fields remain in
source-located member notes. Empty item numbers and the complete native item
objects remain in item context; the original action key and state filter remain
in methodology context. Missing `standing` fields produce NULL actions; an explicit
`Not Voting` action remains distinct. The application renders both alike,
but that display does not supply a missing API assertion.

The named original responses are pinned in the reader. Completeness requires
valid JSON EOF, the complete original cohort on every selected item, unchanged
member fields across those responses, and identical fresh rereads of the item
catalogue and every vote table. Empty, failed, changed or incomplete responses
refuse the update so the caller preserves the previous scope.

This rendition supplies preferred positions and member actions, with no
reported aggregate score or metric. House records, other Congresses, sample
entries and current-route refresh are outside this implementation. Recovery of
an archived original does not establish current API reliability. Source bodies
remain private under `hash_only`; publication retains URLs, metadata and hashes.
