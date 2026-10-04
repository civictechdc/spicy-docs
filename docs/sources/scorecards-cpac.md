# CPAC legacy congressional scorecards

`spicy_docs.sources.scorecards.cpac` reads annual federal editions from the
GraphQL service configured by CPAC's legacy ratings application. The current
CPAC.org report is a separate rendition; this reader never labels a legacy API
edition current. `list_scorecards()` returns the federal years the API advertises,
and `acquire_scorecard(edition_for_year(year), context)` reads one selected year.

The publisher's application configures
`http://production.data.conservative.org/v1/graphql` with anonymous headers
`X-Hasura-Role: anonymous` and `X-Hasura-User-Id: -1`. Supply the module's public
`REQUEST_HEADERS` to the existing bounded HTTP capture and inject that capture
through `ScorecardContext.fetch_request`. The request callback accepts
`(url, *, method, content)` and must return `CapturedBodyResponse` preserving the
exact POST body. The reader sends only fixed read queries; it does not use an
administrative credential or mutation. HTTP is admitted only for this explicitly
selected publisher endpoint. A failed route produces no edition rows.

The source defines the selected population through federal annual and lifetime
rating identities. Each list must reconcile with its corresponding API count;
the member table contains their union, including members with a lifetime value
and no annual value. This avoids the legacy search function, which was observed
returning an empty historical roster while the rating tables contained data.
Current member fields cannot replace missing historical context. Distinct
historical contexts remain in `notes_text`; a flat context field is NULL when
those observations disagree. A member may have actions in both chambers during
a year, so its summary chamber does not constrain its item results. The source's
`state` identifies the jurisdiction, while historical `from` identifies the
member's represented state in its application. Preserve both in evidence and
retain the current member fields in `notes_text`.

The reader preserves `acuRatings.rating`, `votes`, `acuVotes`, and `total`, and
`acuLifetimeRatings.rating`, `totalVotes`, and `acuVotes` as separate metrics.
It preserves exact numerical spelling from JSON, including decimal trailing
zeros and NULL values. It neither rounds to the application's display nor
calculates a rating. Lifetime item participation is not synthesized from an
annual item list.

Each scored article keeps its publisher ID, bill citation, action title,
chamber, date, explicit `acuVote` target, and `weight`. A roll number can come
from `rollCallNumber` or the source's literal `Roll Call`/`Rol Call` annotation in
`amendmentNumber`. An action without a roll number remains a bill action. The
reader does not create a roll number, Congress number, amendment, or official
member identity from the identifier's spelling. Source member IDs use the
`cpac` identifier scheme; nonempty OpenSecrets and Vote Smart IDs retain their
named schemes. Identity resolution belongs downstream.

Member results retain the native vote text, result rating, contribution points,
and the native `value`, `withAcu`, and date fields. The API rating fields `votes` and `total` can count weighted participation,
including double-weighted actions. They stay distinct from the aggregate query
counts used to prove complete acquisition. `NV` rows remain retained.
The `withAcu` flag remains a publisher observation; the reader does not use it
to compute agreement or replace the published rating. Placeholder dates and
missing citations remain visible.

Completeness requires complete bounded JSON responses; no GraphQL errors;
source counts, rating identities, and parsed records in agreement; unique member,
item, and result identities; and results inside their captured member/item scope. Every selected value and every count must agree on a complete
second read. An older edition with explicitly empty item and result catalogs
can retain its reported aggregate ratings. An incomplete response, changed
snapshot, duplicate historical contexts, or unsupported source shape refuses the whole edition and preserves prior downstream rows.

Public evidence defaults to `hash_only`. Original response and request bytes,
application queries, qualification scripts, and source hashes belong in the
private corpus. See `tests/test_scorecards_cpac.py` and its synthetic fixture
for reproducible error, completeness, identity, and drift checks.
