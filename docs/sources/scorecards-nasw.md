# National Association of Social Workers federal scorecards

`spicy_docs.sources.scorecards.nasw.NASWReader` reads the national publisher's
original federal VoterVoice JSON editions. The original authority chain begins
with [NASW's legislative alerts](https://www.socialworkers.org/Advocacy/Legislative-Alerts?vvsrc=%2FScorecard),
which links its national plugin. That plugin names the `/iframes/NASW` tenant
and uses the original page's `vvsrc=/Scorecard` selection. Its ordinary default
is `/Home`; a chapter application or a third party's tenant is not substituted.

## Original routes and completeness

The linked application supplies its anonymous API header and scorecard client.
The reader sends that header only to reviewed GET routes under
`https://www.votervoice.net/Api`; publisher and bootstrap reads receive none.
Shared `votervoice_public` primitives implement this proven read syntax, while
this reader establishes NASW's authority and preserves its source meaning.

- `/Governments?association=NASW&activeScorecards=true` must select `Federal`
  with `./USA`.
- `/Scorecards?association=NASW&government=./USA&active=true` and the separate
  `active=false` catalog enumerate the native editions, including empty ones.
- `/Scorecards/{native_edition_id}/Scorings` supplies the complete selected
  member-office array, scores and factors.
- `/Scorecards/Criteria/{native_criterion_id}?association=NASW` supplies every
  configured criterion's original object and member-position groups.

These arrays and objects are unpaginated. Bounded complete response reads must
reach EOF. Native edition, member-office, item and factor identities must be
unique; every factor must belong to a configured item. Complete catalog,
scoring and criterion objects must agree with independent rereads. Array
lengths measure source populations; the API supplies no separate roster total.
The latest explicitly named Congress is marked current. Source `active` catalog
membership is retained separately through its original capture and URL.

HTTP errors, malformed JSON, unexpectedly empty catalogs or scoring populations,
undisclosed factors, duplicate identities, nonfederal offices, wrong publisher
attribution and reread drift refuse the selected edition. The host preserves
prior rows. A requested-empty source is never an accepted zero-rating snapshot.

## Preserve native meaning

Native `official.id` is a VoterVoice occupancy ID; `politicianId` is a separate
VoterVoice identity. Neither becomes a GovTrack, Bioguide or other official ID.
Original display names, title, photo URL, padded district, constituency, party,
remaining office fields and every source field survive in the member notes.
Historical member occurrences are not replaced with today's roster.

The reader preserves the API's literal score number, including zero. It does
not multiply a native `0` or `1` into a percentage or assume a universal scoring
formula. The original scorecard client renders an absent score as `N/A`; the
native value and status columns use that spelling, with the original absent
field retained in notes. An absent score does not establish an exclusion reason.

Sponsorship and roll-call criterion IDs remain distinct. Native titles, bill
citations, explicitly printed dates and roll numbers remain literal. Official
reference URLs survive as independent occurrences with the exact detail
capture locator. No session, roll call or official action is filled from those
links. Complete criterion JSON, including all position groups and their members,
survives in `scorecard_methodologies` even when a group member is outside the
scoring array.

`supportsMotion` preserves explicit `true` or `false`. The observed unconfigured
sponsorship target is NULL, with its literal null retained in the original
criterion object. Member action labels come only from an exact occupancy ID in
the publisher's native groups. A factor without such a group action keeps a
NULL action; its native numeric position, effect and complete factor still
survive. Zero effects, negative effects and absent position codes are distinct.
No weight, eligibility, denominator or formula is inferred.

## Qualified scopes and retained recovery

The retained national source qualification covers the named 119th-Congress
House array and 118th-Congress Senate array, each with every configured criterion
detail. Their native array sizes are source-defined cohorts, not a claim to
cover every member of both chambers. See the pinned manifests, independent
original JSON references, full table-family references and qualification receipts
under `~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/finish-20261004/modern-publisher-recovery/nasw/`.

The inactive 117th-Congress catalog advertises no criteria and its scoring route
returns HTTP 200 with `[]`. The complete requested-empty refusal is retained
and replayed; earlier ratings remain unqualified rather than retired. The
West Virginia chapter's separate VoterVoice application currently selects a
state government and has no federal edition arrays. That observation does not
replace or invalidate the national publisher.

Public evidence uses `hash_only` or `metadata_only`. The reader refuses `full`
because the original application configuration contains an anonymous header.
Public route metadata contains URLs, HTTP status, content type, timestamps,
byte sizes and hashes. Source bodies and header values remain private.
