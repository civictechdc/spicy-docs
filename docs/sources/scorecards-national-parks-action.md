# National Parks Action Fund scorecards

`NationalParksActionReader` supports the complete downloadable **2024 PDF
rendition**, attributed through the publisher's
[scorecard index](https://nationalparksaction.org/scorecard/). The original public
Google Drive document redirects to the pinned Googleusercontent download in
`national_parks_action.URL`. The captured PDF is larger than the default context
bound; use a transport and `ScorecardContext` bound of at least 32 MiB. Ordinary
changes to the source or reviewed observations refuse the update.

The edition is published as 2024, rates historical House members of the 118th
Congress and describes votes in its first session during 2023. The publisher
explicitly says the Senate had no park votes it could score. Senate ratings are
therefore absent by source scope. Every historical member occurrence, separately
printed percent and grade, source exclusion, vote narrative and colored action
cell remains part of the complete rendition.

Source `All` districts, `NMI` territory spelling, asterisks and exact names remain
literal. Standalone `N/A` values produce no invented numeric rating. Eligibility
and denominator rules, source notes and the grade scale stay in methodology
records. The reader reports both printed rating forms independently and never
calculates one from the other. Exact source-native vector RGB fills map to the
printed legend: Pro-Parks Vote; Anti-Parks Vote; Member Absent or Did Not Vote;
Not Applicable (N/A) or Ineligible to Vote. They do not become official yea/nay
actions. Original candidates, raw model responses, native text and vector checks,
source images and reviewed corrections remain private. Semantic outcomes reuse
SpicyDocs `DefaultReader`, `DocumentExtractor`, `FullPage` and
`gemini-3.8-flash` at medium thinking.

The publisher also runs an unauthenticated JSON API at
`https://nationalparksaction.org/wp-json/rds-bt50-scorecard/v1/`. The original
[online scorecard](https://nationalparksaction.org/online-scorecard/) loads its
own `rds-bt50-scorecard` JavaScript, which identifies `legislators/`, `bills/`,
`styles/` and `legislators/detail/?legislatorId=...&scorecardId=...` routes.
Successful primary JSON responses are retained separately. The API provides
several Congresses, raw scoring fields and member vote records. It is a distinct
rendition pending full qualification.

The API's current directory does not match the historical PDF roster. Some
current Senators retain their earlier House score. The PDF prints `H.R. 4832`
for scoring items whose API bill is `H.R. 4821`; printed PDF citations stay
literal. Exact roll, chamber, Congress, session and date references remain
available for downstream resolution, which must document inconsistent bill
citations. The source's printed Carlos Gimenez district is `27`. PDF and API
observations must retain separate identities and source attribution.

The index links prior 2020 and 2016 PDF editions; the publisher's 2022 release and
online API also establish a 117th Congress edition. Archive discovery is not
complete historical qualification. Each edition needs its own complete original
capture, native comparison and retained observation pins.

See the private campaign's
`existing/national_parks_action/semantic-qualification.json` for the ordered
original capture, independent native reference, complete parsed scope and reader,
asset and table hashes. Public evidence uses `hash_only`.
