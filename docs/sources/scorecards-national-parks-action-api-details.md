# National Parks Action Fund native API details

The reader in `national_parks_action_api_details.py` captures complete native
member-period detail arrays from the API linked by the publisher's
[online scorecard](https://nationalparksaction.org/online-scorecard/). Its
`api-details:<scorecardID>` editions are separate from the catalogue-only API
renditions and the downloadable PDF scorecards.

The original publisher JavaScript links these read-only JSON endpoints:

- `/wp-json/rds-bt50-scorecard/v1/legislators/`
- `/wp-json/rds-bt50-scorecard/v1/bills/`
- `/wp-json/rds-bt50-scorecard/v1/styles/`
- `/wp-json/rds-bt50-scorecard/v1/legislators/detail/?legislatorId=<id>&scorecardId=<id>`

The directory supplies current member names, chambers, states, districts, native
IDs and historical `score_sets`. The reader retains current identities beside
the source's historical scores. It does not reconstruct a historical roster or
infer a Bioguide ID from a photo filename. API `sessionid` identifies a source
score-set grouping, so it does not populate legislative `session_text`.

The detail endpoint supplies finite `billVotes` and `sponsoredBills` arrays.
Each source vote occurrence becomes a member result. Exact identical native
action metadata can share an item; different amendments or motions on the same
bill remain distinct. Source placeholder dates such as `01/01/1900` stay
literal. An explicit `RC#` supplies a roll number. Missing legislative chamber
and session remain unknown, including when the current member chamber differs
from the historical action's likely chamber.

Sponsorship items link to the source bill citation. Member results retain the
literal `sponsorType` and the `primarySponsor` boolean in `reason_text` JSON.
They do not create roll calls or implicit absence records for other members.

The API includes neutral actions and bills that the publisher's interface
filters out. The reader retains them. Signed `voteRating`, `sponsorRating` and
`cosponsorRating` remain source methodology metadata rather than invented
weights or contributions. Member results remain free of metric assignments
because native detail enumeration alone does not establish participation in
each published score. Source `score`, `possible_score`, `vote_index` and
`presence_score` values retain their exact numeric spellings; `-1` stays `-1`.
UI grade, lifetime, rounding and attendance calculations are not reproduced.

The PDF and API can disagree. For example, the 2024 PDF prints `H.R. 4832`
where the API reports `HR4821`. Both observations retain their original
citations in separate renditions.

Completeness requires a complete directory and bill catalogue, reconciliation
of each source-declared bill count, one successful native detail response for
every available member-period score set, and byte-identical fresh rereads of
the directory, catalogue and styles. A failed detail or a new unreviewed field
shape refuses the entire edition. HTTP 500 WordPress bodies, transport refusals
and successful recovery captures remain private qualification evidence.

Public evidence uses `hash_only`; it does not redistribute third-party source
JSON automatically. Dedicated tests cover source failures, layout changes,
sponsorship, neutral actions, historical identity context, stable item IDs and
multiple actions on one bill. Current qualification and release status belong
in the SpicyRegs support matrix and retained qualification receipts.
