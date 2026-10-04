# SBA's native profile term catalog

`spicy_docs.sources.scorecards.sba_profiles` reads the complete continuing
National Pro-Life Scorecard profile catalog published by Susan B. Anthony
Pro-Life America. It complements the
[native grade-index rendition](scorecards-sba.md).

The source index supplies Current and Former members in complete native House
and Senate tables. Its reviewed JavaScript paginates those supplied rows locally.
Each original profile identifies a publisher member object and declares the
public WordPress JSON request that its own client uses:

- `POST https://sbaprolife.org/wp-admin/admin-ajax.php`
- Senate action `get_senator_data`, page-issued `nonce`, and `senator_id`.
- House action `get_representative_data`, page-issued `nonce`, and
  `representative_id`.

The endpoint was verified against original successful JSON responses, rather
than inferred from a script alone. The caller injects bounded GET and POST
acquisition through `ScorecardContext`. Its request callback retains exact
URL-encoded bodies and `Content-Type: application/x-www-form-urlencoded` headers.
Direct acquisition works for the qualified corpus; the caller can use the shared
Zyte transport for refused public routes.

The reader acquires every index-listed original profile and walks its full
`currentTerm`, `pastTerms`, `votesScore`, Senate `pastVotesScore`, and
`activitiesScore` arrays. It repeats every exact JSON request and the complete
index. HTTP failures, source `success: false`, malformed or missing objects,
conflicting shared identities, a changed renderer, and unstable rereads refuse
the complete update. The caller preserves the prior accepted scope.

The measured source qualification is retained under the private campaign's
`sba/profiles-catalog/qualification.json` and `source-reconciliation.json`.
`RECOMMENDED_MAX_REQUESTS` supplies a bounded margin above that measured complete
walk. The reader caps catalog members, member terms, and individual item arrays
before emitting tables. A default request budget that cannot cover the whole
walk is refused before profile requests begin.

The continuing scorecard has separate metrics for each explicit chamber and
publisher `termId._id`. A shared period ID used by both chambers produces distinct
chamber metrics. Native names, start/end years and Congress lists remain literal;
a Senate term can span multiple Congresses and future years. These are term
rating periods. Each member-specific term `_id`, grade, summary HTML, native
period metadata, collection counts and current/past source location are retained
beside its rating. The generated native term catalog identifies the exact periods
for later term selection from retained captures, without another source scrape.

Member identity uses the original profile URL, chamber and native object ID.
The original `senatorId` and `repId` fields survive in source notes. The publisher
does not declare an external ID namespace for these fields, so downstream exact
identity resolution must establish the scheme separately.

Every distinct native item retains its source ID, title, literal date, target
position, full short/long HTML descriptions and advertised links. Multiple
actions on one bill remain distinct items. Exact Senate vote URLs supply their
literal Congress/session/roll identifiers. Clerk vote URLs supply the literal
roll number; their calendar year does not become an inferred Congress. Some
records in the publisher's vote collection link to discharge petitions. Those
records retain the petition URL and have no invented roll number. Activities
remain activities, including cosponsorships, briefs and letters.

Member-item score tokens remain literal, including `other`, `missed`, `present`
and blank strings. Their source term and collection associations are retained.
The source app does not disclose numeric weights, a grade formula, or whether
its separate past-vote collection counts toward the grade. Those calculation
fields stay null. The publisher's HTML unrated/new-member notices remain
separate from any JSON activity observations supplied for those members.

Native JSON blank, null, dash and N/A grades remain distinct observations.
`NA` and `n/a` normalize to `N/A` in the rating column with their original
spelling retained. No grade-to-number conversion is applied. Source flags such
as `hasHistoricalData` remain literal even when actual past-term arrays contain
records. Original-source comparison and fresh-capture-ID offline replay check
the entire table family.

Public evidence defaults to `hash_only`; private receipts retain raw responses,
request bodies, source failures, exact hashes, qualification references and
rereads. A transient publisher-side JSON error remains in the acquisition
history alongside its successful bounded retry. Item detail pages and
`readMore` attachments are advertised renditions pending separate acquisition.
The complete JSON rendition retains their links and disclosed descriptions.

Run the dedicated checks with:

```sh
uv run --frozen pytest tests/test_scorecards_sba_profiles.py
```
