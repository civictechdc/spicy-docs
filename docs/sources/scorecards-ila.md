# Institute for Legislative Analysis scorecards

`ila_catalogue` reads the original federal JSON catalogue selected by the
[publisher application](https://analysis.limitedgov.org/). The original
`scorecard.limitedgov.org` address redirects to that application. The application
identifies organization `1`, its original website and its federal score periods
in `__NEXT_DATA__`. Its selected `_app` JavaScript names the native API routes.

The reader acquires these original routes, with organization `1` and state `US`:

- `/api/leaderboardPage/leaderboardData`, with the publisher-selected `year` and
  `needCongressAndState=false`;
- `/api/legislationPage/articles`, the complete weighted item array;
- `/api/legislatorScorecard/categories`, the original category taxonomy;
- the publisher's [methodology](https://www.limitedgov.org/methodology/).

The API exposes complete arrays rather than a paginated walk. Admission checks
each native member and item identity, federal period membership, both chambers,
category summaries and complete success shapes. Every authoritative input is
read again before completion. Changed values, duplicate identities, incomplete
arrays, unreviewed fields, missing periods and transport failures refuse the
selected scope.

The named `*-api-catalogue` rendition preserves the native `score`, `points`,
`total`, `votes` and `weightSum` measurements separately. Scores keep their exact
numeric spelling and ranks. The native `meetsThreshold` flag remains beside each
reported value; a false flag does not erase the source's numerical score. Member
constituency state comes from native `from`, while the complete member record
retains native `state: US`. Source `id` values remain publisher identities under
`limitedgov.org:person`; their spelling alone does not establish an official
identifier.

Each original `articleId` identifies one scoring item. The item preserves its
native bill/amendment citation, title, narrative, explicit publisher position,
category metadata and signed weight. Negative weights retain their signs.
Distinct actions on the same bill stay distinct. This reader does not manufacture
roll calls, infer Congress or reconstruct a formula from points and denominators.
Lifetime keeps the complete native item catalogue and has no inferred year.

This complete catalogue rendition excludes member-specific detail responses and
the application's display rounding or calculated `N/A` presentation. The native
detail route `/api/lawmakerPage/personDetail` requires separate qualification. Dynamic
category labels, detail failures and alternate observations stay in the private
qualification receipts; they do not become absent member actions.

Captures and independent raw JSON comparisons are retained under the private
scorecard expansion campaign. Public evidence defaults to `hash_only`; rights
remain unreviewed. See `tests/test_scorecards_ila_catalogue.py` for bounded refusal,
source drift, stable identity and exact native precision checks.
