# Peace Action native scorecards

`spicy_docs.sources.scorecards.peace_action` reads the original
[Know the Score application](https://www.peaceaction.org/know-the-score/), its
selected WordPress client, the advertised REST route schema, complete publisher
member directory and ID census, and paginated vote JSON. The publisher page
states that coverage runs only through summer 2024. This is a source coverage
statement, not evidence that the publisher or its archives have retired.

The reader names two kinds of complete rendition:

- `api-stored-record` retains every native directory profile, its unscoped stored
  `wpc_score`, `wpc_voted_with_score` and `wpc_voted_against_score`, all available
  vote items, and their member group occurrences. The source does not identify
  the period of those stored metrics.
- `<year>-api-vote-record` retains every vote item for one explicitly reported
  native year, every associated native member group occurrence, and the exact
  reported `honor-roll/?percent=0&year=<year>` query cohort. That cohort is not a
  complete annual rating universe. The reader does not fill missing or zero
  scores by calculation.

The original client selects `wp/v2/legislators/`, `wp/v2/votes/`, and
`wp-congress/v1/honor-roll/`. The native `wp-congress/v1/legislator-ids` array
reconciles the complete directory including repeated `wpc_id` values. Public
browser keys and nonces stay outside table rows and request headers; the observed
routes accept direct keyless GET requests. These application endpoints are not a
promise of a supported public API.

The route schema supplies the pagination bound. Vote acquisition requests
`per_page=100`, checks unique WP item IDs across every full page, and requires a
nonempty short final page. `votes/?nopaging=true` is unsuitable as completeness
proof: the retained original returned only its default page. Complete directory,
ID census, paginated votes, selected annual query, client and route schema are
read again before acceptance. Any HTTP failure, malformed source, duplicate
identity, inconsistent census, empty vote page, empty reported annual cohort,
or changed substantive input
refuses the scope and preserves prior downstream rows.

WP member IDs remain the primary native identities. A `wpc_id` spelling is
retained under the publisher's namespace rather than labeled an official ID
merely from its appearance. Profiles can share that value or retain outdated
districts. The reader preserves every relevant profile field and native query
identity beside the reported ratings. Standalone `NA` becomes `N/A` in native
value and status columns; notes retain the literal source field.

Each item retains its original title, date, preferred `favor`/`opposed` position,
HTML narrative, complete native fields, blank collections and ProPublica vote
URI. Congress, chamber, session and roll tokens are copied only when that URI
states them explicitly. Conflicting native chamber labels remain beside the URI
occurrence. No official congressional data is reacquired.

Member-item rows preserve each native `wpc_voted_with_us`,
`wpc_voted_against_us` or `wpc_voted_other_us` occurrence. A member can occur in
opposing groups, and a group can reference an ID absent from the complete
profile directory. The reader keeps those contradictions and creates only an
identifier-bearing member context for the missing profile. It does not infer
an official Yea/Nay, metric participation, item weight or score. The original
client display formula is retained as publisher methodology; it is not executed.

The historical release posts link joint Peace Action / Peace Action West
reports and older interactive sites. Some original legacy routes currently fail
both direct acquisition and Zyte. Retain those failures and trace alternative
publisher-owned renditions rather than marking the publisher retired. The
original [2010 joint voting record](https://www.peaceaction.org/wp-content/uploads/2017/05/2010vr.pdf)
is a separate PDF rendition under qualification through shared document
extraction and independent original text/image reconciliation.

Campaign captures, raw-field reference files, qualification receipts and ordered
replay manifests belong in the private `scorecards-expansion-20261004/peace_action/`
corpus. Public evidence defaults to `hash_only`; redistribution rights remain
unreviewed. Run the focused checks with:

```sh
uv run --frozen pytest tests/test_scorecards_peace_action.py
uv run --frozen ruff check src/spicy_docs/sources/scorecards/peace_action.py tests/test_scorecards_peace_action.py
```
