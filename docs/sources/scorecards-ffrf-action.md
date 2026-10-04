# FFRF Action Fund congressional scorecards

The explicit reader in
[ffrf_action.py](../../src/spicy_docs/sources/scorecards/ffrf_action.py)
acquires the publisher's [House](https://ffrfaction.org/scorecard/) and
[Senate](https://ffrfaction.org/senate-scorecard/) wrappers, their public Quorum
sheets, the separate chamber methods, and the original House edition-period
notice. Call `list_scorecards(context)` and
`acquire_scorecard(edition, context)`. Official joins remain downstream.

Each publisher iframe supplies its public sheet slug. Confirmed source routes:

- GET `https://www.quorum.us/api/sheet/<slug>/?fetch_cache=true&archived=false`
- GET `https://www.quorum.us/api/sheet/<slug>/?format=csv&archived=false&is_public_sheet_download=true`

JSON supplies members, column IDs and scoring configuration; the publisher's
CSV supplies final scores and visible member actions. Reported final values
remain exact decimals in a `points` metric. Hidden numeric measurements,
parameters, adjustments and formula edges remain separate, auxiliary metrics.
Empty formula caches produce no invented rating. Negative manual values remain
negative; cache entries outside the selected roster do not fabricate members.
Source item and member IDs retain the Quorum namespace.

The reader reconciles JSON `row_count`, unique members, complete CSV
EOF and every member/visible-column name and position. Exact column IDs and
literal method titles associate every visible scoring item with its disclosed
weight and preferred action. Both full JSON/CSV grids, chamber methods, wrappers
and edition-period notice must agree on reread. Refusals preserve the prior
snapshot.

The chambers use different source methods. Caucus membership, sponsorship,
cosponsorship and roll calls remain distinct native column kinds. Percent
weights retain their source text and exact numeric part; they are not converted
to fractions. Color-category thresholds remain in the original method prose
without assigning derived tiers. Blank action cells remain blank, without
substituting No, Not Voting or zero. Sponsors and original cosponsors retain
the publisher's literal labels.

Legislative references retain original Congress.gov and chamber roll-call URLs.
The reader does not construct a roll call for a sponsorship item. Compound
references stay occurrence arrays. The current source names state the 119th
Congress; the original launch notice explicitly states the House 2025-2026
period. The method's “As of” date is a method version, not an annual rating year.
The House wrapper supplies the edition title; both native chamber sheet titles
and their periods remain available.

Historical launch and update articles reuse the current scorecard URL.
They establish earlier source activity without reproducing past ratings.
Private research receipts retain the original dated articles and exact next
actions to recover former publisher sheet slugs or downloadable snapshots.
A distinct historical edition must reconcile its own complete member/item/score
scope before admission.

Use the existing bounded acquisition infrastructure and `hash_only`
evidence. The qualified public routes require no API key or password.
Redistribution rights and API longevity remain unestablished. See the dedicated
publisher and shared public-sheet tests for source drift, incomplete grids,
unknown method mappings, negative values, cache exclusions and literal scores.
