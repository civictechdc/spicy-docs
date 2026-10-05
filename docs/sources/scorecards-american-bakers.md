# American Bakers Association federal scorecards

`AmericanBakersReader` in
[`american_bakers.py`](../../src/spicy_docs/sources/scorecards/american_bakers.py)
reads the publisher's original federal VoterVoice JSON editions. The authority
chain starts with [American Bakers' grassroots page](https://americanbakers.org/take-action/grassroots-advocacy?vvsrc=%2FScorecard),
its linked `LwkAAAAAAAA/Plugin.js`, the plugin's `/iframes/ABA` tenant, and the
tenant's original scorecard application and client. The plugin defaults to
`/Home`; the reader selects `/Scorecard` through the plugin's own exact
`vvsrc` mechanism. It does not describe Home as a scorecard.

## Source selection and complete snapshots

The application's public bootstrap header is sent only to reviewed GET paths
under `https://www.votervoice.net/Api`. Header values stay outside public
evidence. Shared `votervoice_public` primitives handle only proven application,
request and JSON syntax; Bakers' authority, selected periods and table meaning
remain explicit in this reader.

- `/Governments?association=ABA&activeScorecards=true` selects `Federal` and
  `./USA`.
- `/Scorecards?association=ABA&government=./USA&active=true` and the separate
  `active=false` response enumerate the original offered periods.
- `/Scorecards/{native_edition_id}/Scorings` supplies the complete selected
  member-office array, native scores and scoring factors.
- `/Scorecards/Criteria/{native_criterion_id}?association=ABA` supplies each
  configured item, explanatory HTML, publisher target and member-position groups.

The reviewed arrays are unpaginated. Every bounded response must reach EOF,
with unique native editions, items, member-office IDs and per-member factors.
For each criterion, the exact member IDs with a scoring factor must equal the
complete criterion position-group population. This reconciles the publisher's
own source cohort without filling from an official congressional roster.
Complete catalogs, scoring arrays and criterion objects must reread unchanged.

The implemented editions are the named `117th Congress (2021-2022)` House
rendition (`2351-1541`) and `116th Congress (2019-2020)` House/Senate rendition
(`2351-1413`). The original catalog's earlier offered periods remain catalog-only.
The latest explicitly offered Congress is marked current; this is an observed
catalog fact, not a claim that no newer publication exists elsewhere. The newest
offered Senate period differs from the newest offered House period.

HTTP errors, incomplete JSON, empty selected populations, missing or repeated
identities, factors outside the selected catalog, mismatched member populations,
wrong publisher attribution, changed score-display syntax and reread drift
refuse the edition. The caller preserves the prior scope after refusal.

## Literal values and identities

Native numeric score spelling survives unchanged, including zero. No percentage
unit, scale, denominator or formula is invented. The client explicitly names
the column `Score` but does not designate a primary metric, so `is_primary`
is NULL. Its original missing-field display is `N/A`; native value and status
columns use that spelling with a NULL numeric value. Notes preserve the absent
numeric field, the full source row, and a separate exact client byte locator
for that display. Missing data does not establish an exclusion reason.

`official.id` remains the VoterVoice occupancy ID; `politicianId` remains a
separate VoterVoice identity. Neither becomes a Bioguide or GovTrack ID.
Full member objects preserve source display names, title, photo URL, party,
constituency, padded districts, source omissions and additional fields. Senate
districts remain NULL in the native column with the literal empty source field
retained in notes.

Criteria retain their native IDs, type, title, bill spelling and printed date.
Separate House and Senate actions on the same bill stay separate items. Every
native motion and bill URL survives as an independently located occurrence.
The reader does not infer a roll number, session or official member action
from those URLs. Source `supportsMotion` stays explicit `true` or `false`, with
the publisher's own attribution checked before use.

Member result labels come from exact occupancy IDs in the original `For`,
`Against` or `Other` groups. Signed position codes and negative, positive or
zero effects remain separate source values; `Other` does not become an inferred
absence or eligibility status. Complete factor objects survive in result
reasons. Complete edition and criterion objects preserve every explanation,
group member and source omission in `scorecard_methodologies`.

## Qualification and rights

The private qualification packet retains original bytes, ordered captures,
independent field comparisons, fresh whole-family references, repeated shared
consumer-batch replays and failures. Earlier catalog periods remain discovery
evidence until independently qualified. Failed routes never establish publisher
retirement or source absence.

Public evidence defaults to `hash_only`. Bootstrap and original API bodies
stay private; full redistribution rights have not been established. Public
fixtures use bounded synthetic names and prose with the reviewed native shape.
See [scorecard source boundaries](scorecards.md) for evidence policy and the
consumer's scoped replacement behavior.
