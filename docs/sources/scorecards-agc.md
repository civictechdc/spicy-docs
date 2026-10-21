# AGC aggregate tables and selected action renditions

`scorecards.agc` reads the publisher-designated Voxara HTML tables linked from
[AGC's guide](https://advocacy.agc.org/legislator-scorecard/). Select one qualified
Congress with `edition(congress)`. `list_scorecards(context)` checks the native
congressional selector before returning the qualified editions.

The reader captures the complete unfiltered House and Senate member tables,
their literal `CURRENT` and `LIFETIME` percentages, and both key-vote indexes.
It preserves the publisher's bill citations, titles, preferred positions, bill
outcomes and item URLs. Bill outcomes remain in source-located index context;
they are not member actions. Percentages have literal decimal companions, with
no recalculation. Primary metric designations and undisclosed weights stay NULL.

Completeness requires closed HTML, the exact reviewed native columns and named
cohort sizes, unfiltered controls, unique source identities, and stable rereads
of both chambers, both indexes and the original guide. The reader also captures
the native stylesheet's explicit `span.hide` rule: its sorting surname is
retained separately from the displayed member name. Source-layout, cohort or
period drift refuses the update and preserves the prior edition.

Source IDs remain publisher IDs. A Bioguide-shaped profile URL does not establish
the identifier scheme. Native district labels, including a House row labelled
`Senate`, remain unchanged. Multiple actions on one bill remain separate. The
Senate index can reuse a detail URL for differently titled actions; item keys
include the source title so those observations do not collapse. Duplicate URL
and title identities refuse rather than invent an action number.

This rendition excludes linked profiles, individual vote grids, sponsorships,
past profile scores and item detail pages. Those accessible source shapes remain
separate qualification work. The selected indexes do not establish a specific
roll call or a metric's item weights. Source bodies stay private under
`hash_only`; source URLs, acquisition metadata and opaque capture IDs support
the published rows. Qualification receipts retain exact private input pins and
whole-family replay evidence.

## Selected Senate key-vote detail

`key_vote_edition()` selects the Senate's `H.R.1 — One Big Beautiful Bill Act`
item in the native 119th-Congress key-vote index. Pass it to the existing
`acquire_scorecard(edition, context)` entry point. This is a separate rendition
of that item's complete member grid; `list_scorecards` continues to list the
aggregate editions. It does not establish a complete Senate scorecard.
Retained-input hosts select `AgcKeyVoteReader` through the existing named-reader
seam so edition-reader evidence and snapshots identify `agc-selected-key-vote/1`.

The reader binds the exact index URL, bill citation and title to the detail page,
checks every member's native Congress-qualified profile link, and reconciles
individual actions against every publisher-stated party tally and their total.
The guide, name-display stylesheet, selected index and detail must agree on
reread. Source IDs retain the `agc` scheme; no official roll number, scoring
weight, member credit, rating or metric participation is inferred. Results are
literal, metric-free member actions. The publisher explanation, party totals
and bill outcome remain source-located context.

This detail route requires `spicy-docs[html,reconstruct]`: the existing optional
`lxml` parser recovers the publisher's unmatched closing `div` inside table
headers. Exact originals remain unchanged. The regular HTML parser drops tally
cells from their table; that output must not be treated as an empty result.
Missing parser support, altered columns, hidden notes, duplicate members, a
changed period, tally disagreement or changed reread facts refuse the snapshot.
Native sorting ties can reorder members; rereads compare source IDs and values,
while output locators retain the primary capture's row positions.

The captures under `receipts/agc-detail-20261019/` preserve
why the Senate `H.R.7148` detail remains unqualified: its visible member grid
does not reconcile with the publisher's party totals. It is neither silently
completed nor accepted as a complete item. Retained profile samples expose
individual grids, sponsorships and historical scores, but do not prove a
complete profile cohort or historical roster. The selected Voting Record slices
below qualify only their exact member/period pages. Other profile shapes and
detail items remain separate qualification work. Member keys are
rendition-scoped: vote rows key by chamber and member index identifier, while
past-score and sponsorship rows key by profile page; joins fall back to the
retained identifier fields.

## Selected profile Voting Records

`profile_vote_edition(chamber, congress, member_id)` selects the retained Voting
Record for Pelosi in the 118th or 119th Congress, Begich in the 119th House, or
Cruz in the 119th Senate. `acquire_scorecard` accepts those exact selections;
retained-input hosts use the named `AgcProfileVoteReader` with parser version
`agc-selected-profile-votes/1`. Aggregate discovery remains unchanged.

Each rendition contains one member and every literal action in that profile's
Voting Record. The member URL and name must match the complete native member
index. The complete vote-item set must match the selected chamber/Congress index
by URL, bill, title, AGC position and bill outcome. Repeated actions on a bill
remain separate. This publisher linkage establishes the selected period: the
profile's relative `Current Congress` label does not establish it on its own.

The reader uses the existing `lxml` dependency for the publisher's malformed
table headers. Closed HTML, exact columns, no pagination or hidden notes, unique
items and complete index agreement are required. Unknown selections, missing
items, ambiguous members, changed identifiers or context refuse the rendition.
Member votes remain literal; bill outcomes remain index context. No member
credit, official roll number, score weighting or metric participation is inferred.
The native index district and profile affiliation remain separately located
source facts, including their observed disagreement for Begich.

Qualification uses one existing observation of each profile and checks its
rows deterministically against retained originals. It establishes those
observed pages, without a second acquisition, a stability claim or evidence of
current availability. Other members are outside the selected scope. Sponsorships
and Past Scores use the separate renditions below. The incomplete H.R.7148
full-item grid remains unqualified. These profile slices do not
complete that item grid or the remaining AGC source ticket.

## Selected profile Past Scores

`profile_past_score_edition(chamber, congress, member_id)` selects the Past Scores
table from each of the same retained profiles. Retained-input hosts use
`AgcProfilePastScoreReader` with parser version
`agc-selected-profile-past-scores/1`. The source's selected page Congress binds
the profile through its native member index; it remains acquisition context,
not a period assigned to every score. The edition has no single Congress or
chamber, and its publisher edition key stays NULL.

Each row becomes a `Session Score` metric with the exact `Congressional Session`
label and a literal percentage rating. The existing decimal helper supplies
the parsed number; scores are not recalculated. `105th and Prior` stays one
period. The 118th Pelosi page includes `119th / 20%` under Past Scores, so that
tab label is preserved without interpreting it as strictly earlier sessions.
Both retained Pelosi pages remain separate observations with their own source
locators and capture dates.

The reader accepts only the reviewed literal session set in each selected table.
It requires closed HTML, the exact labelled tab and columns, unique sessions,
plain percentage cells and no pagination or unreviewed notes. Begich's present
empty table produces an empty score observation, not a zero rating or a claim
about prior service. Missing tables and added or missing session labels refuse
the rendition.

Member rows retain the source name and AGC identifier. The observed profile and
index party, chamber and district remain separately located methodology context;
they are not assigned to historical ratings. Historical rosters, official IDs,
weights, item participation and primary metric status remain unstated. No new
schema, acquisition, whole-cohort qualification or current-availability claim
is introduced. Qualification compares every retained session/value pair and
checks the normal retained-reader path; original observations remain distinct
from local replay.

## Selected profile sponsorship tables

`profile_sponsorship_edition(chamber, congress, member_id)` selects the retained
Sponsorships and Co-sponsorships table for Pelosi or Begich in the House query
119, or Cruz in the Senate query 119. Retained-input hosts use
`AgcProfileSponsorshipReader` with parser version
`agc-selected-profile-sponsorships/1`. The selected query and native member index
identify the profile, but the section states no bill Congress or action date.
The edition, items and member results therefore carry no inferred period.
The publisher edition key and official identifiers remain NULL.

Every native row becomes an item and a metric-free member result. Bill citation,
title, AGC position, detail URL and sponsorship cell stay literal. In particular,
the string `None` is preserved; it is neither a missing value nor official proof
of non-sponsorship. The section describes sponsored/co-sponsored bills while
displaying these cells, so its explanatory paragraph is retained alongside every
row. The source's two explicit `Co-sponsor` observations are Pelosi/H.R.20 and
Cruz/S.1064. Current profile affiliation remains methodology context, separate
from unknown-period actions. No score, weight or metric participation is invented.

Completeness covers the entire labelled table in each selected original profile.
The reader requires closed HTML, exact columns and section structure, reviewed
table sizes, plain literal cells, unique item identities and no pagination or
unreviewed notes. A missing table, changed population, bill/detail-route mismatch
or unsupported action refuses the scope. The query-118 Pelosi page has no
sponsorship table and is not an accepted empty sponsorship edition.

Qualification reuses the original observations and compares every row and locator
through local replay. Linked details remain unacquired; none of their URLs occurs
in the selected qualified key-vote indexes. Exact official bill matching,
sponsorship comparisons, additional members, a complete sponsorship history and
current availability remain unqualified. H.R.7148's own declared party totals
still disagree with its retained member grid; its complete-item refusal is
unchanged.
