# C4IP scorecard readers

The current interactive scorecard uses original publisher JSON. The historical
First Edition uses reviewed semantic records from its original PDF. Both routes
preserve publisher grades and source identities; they never calculate a grade.

## Current interactive edition

`scorecards.c4ip_api` reads the publisher's complete member and bill catalogs,
then every catalog member's `/public/members/{bioguideId}/complete` response.
It repeats every catalog page and requires unchanged membership, grades, bill
identities and publisher-declared totals before accepting the edition.

The publisher [interactive page](https://c4ip.org/interactive-scorecard/) loads
`https://scorecard.c4ip.org/config.txt`, which identifies the current public
JavaScript bundle. That bundle configures `https://cscp.c4ip.org` and the normal
application `X-API-Key` header. The reader captures the original index, config
and JavaScript before it extracts that header through
`public_app_headers(script_bytes)`. It passes the normal application headers
through `ScorecardContext.read_request` only to `cscp.c4ip.org`. The injected
bounded transport supplies the headers to the original endpoint. Keep the
returned values private. Never add them to a URL,
public evidence, an exception or a log.

The API exposes `/public/members/browse` and `/public/bills` with `skip` and
`limit`. A catalog is complete only after observed rows reconcile to its declared
`total`; duplicate IDs, cut pages, changing totals and changed repeated catalogs
refuse the entire edition. The qualified source caps each requested page at the
reader's `PAGE_SIZE`. Direct requests were refused during qualification; native
Zyte recovery with the normal application headers served the original JSON.

Each member detail supplies explicit Bioguide identity, district, current and
prior grades, and their reported years. The API's score years remain independent
of the interactive page's edition label. The reader retains both years and
grades literally, including missing values; it does not infer annual editions.

Source bill relationships retain `sponsored_bills` or `cosponsored_bills` as
their result. They link to publisher bill IDs with explicit Congress context.
They have no invented roll call, score contribution or metric participation.
The source's `impact_on_score` phrase remains a publisher text observation; it
is not converted into a vote instruction, numerical weight or official action.
Publisher bill rationale stays separately attributed in source methodologies.

The private campaign's `c4ip-api/qualification.json`, ordered `captures.json`
and retained original bodies establish the measured complete scope. Replay uses
the same reader and exact captures, including private canonical header hashes;
changing the API data requires a new capture
and qualification decision. Source qualification and public deployment are
separate operations.

## Historical First Edition

`scorecards.c4ip.C4IPReader` accepts the exact privately retained qualification
asset and an explicit `retain_observations` callback. The shared
`retain_qualified` helper binds both asset and original PDF to their SHA-256
pins before invoking retention. The provider checks complete grade-page
membership, source identities, literal grades, component definitions and
methodology pages. A changed PDF, asset, page scope or identity refuses.

The semantic asset uses named member, grade and methodology facts rather than
visual table cells. It retains locators and digests for original Gemini 3.8 Flash
medium observations, independently retained Docling observations, and source
readback decisions. Original candidates and uncertainty text remain unchanged.
The qualified semantic surname on original page 40 fixes the earlier OvisOCR2
reading of `Reschenthaler`; the rendered original confirms the corrected
reading. The historical Docling route remains a diagnostic alternative and does
not establish this semantic qualification.

The report defines three scoring dimensions and gives grades, but names a
separate standalone Data Annex for its bill/member action ledger. This reader
accepts the complete report scope. It makes no claim to have captured that
separate annex or reproduced the publisher's score.

Keep original PDF/model bytes and public-application configuration in the
private campaign corpus. Public scorecard evidence defaults to `hash_only`.
