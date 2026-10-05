# IAM congressional scorecards

`spicy_docs.sources.scorecards.machinists` reads the publisher-selected
`IAM Scorecard 2024` native API rendition. The
[original IAM article](https://www.goiam.org/news/departments/hq/politics-and-legislation/iam-issues-2022-legislative-report-card-to-hold-federal-elected-officials-accountable/)
links the [publisher's application](https://www.goiam.org/iam-legislative-scorecard/#/).
The article's separate 2022 PDF does not supply the API edition's facts.

The original application loads its own `rds-bt50-scorecard` client. Its routes
under `https://www.goiam.org/wp-json/rds-bt50-scorecard/v1/` are `bills`,
`legislators`, `styles` and
`legislators/detail/?legislatorId=<native-id>&scorecardId=3709`.
These are observed public GET routes, not a promised third-party API service.
The `bills` response declares the selected federal catalogue's native ID and
item count. The complete directory supplies the publisher's member cohort;
the client applies its pagination locally to that array.

The reader uses shared acquisition, JSON, application and completeness checks
from `rds_bt50`. IAM explicitly supplies native score-set ID `3709`, session ID
`822` and period label `2024`. The internal session ID is not a congressional
session. Congressional linkage stays unset because the API does not explicitly
state it. The source's internal member IDs and `legislatorKey` values remain
publisher identities. A Bioguide-looking photo filename is retained as source
context, without becoming an official identifier.

The four reported numeric fields remain separate measurements: `score`,
`vote_index`, `presence_score` and `possible_score`. Decimal spelling, zero and
null remain literal API values. The `score_type_to_display` setting explicitly
designates the displayed primary measurement. The reader does not add percent
signs, reconstruct browser rounding, calculate lifetime scores or reproduce
the publisher's scoring formula.

Catalogue `PN` citations are nomination items. Their literal citations remain
ordered references, and their member actions remain `nomination_vote` items.
They never populate `bill_citation_text`. Legislative actions on a shared bill
stay distinct by publisher bill ID, chamber, source date and complete motion.
Only a literal terminal `RC#` supplies a roll number; nomination motions without
that token stay unlinked. Source conflicts between `lastAction`,
`lastActionDate` and a member's `voteDate` survive unchanged.

The member notes preserve every native directory field and selected score-set
field. Located methodology records retain catalogue metadata, display settings,
each native item and every complete member-detail response. Empty comments and
explicit zero sponsorship weights remain source facts. A successful empty
action array is distinct from an empty HTTP response.

Admission requires the original public application and its explicitly selected
client scripts, a nonempty federal catalogue whose declared item count agrees,
unique native member and item IDs, the exact configured score period, and a
successful complete detail response for every directory member. The reader
repeats every detail and all catalogue, directory and settings responses and
refuses any change. HTTP failures, zero-byte answers, unsupported adjustments,
truncated JSON or missing application behavior preserve the prior scope.
Completeness covers the publisher's observed array, without asserting that it
contains every congressional member.

The private qualification packet retains the original responses, refused and
empty attempts, independent field comparison, two fresh ordered full-family
replays and the bounded source mutations. Public fixtures contain synthetic
facts only. Use `hash_only` evidence unless redistribution rights are established.
The separately captured 2022 PDF remains profiled and unqualified; its original
period, member grids and structured observations are retained for later work.
