# IPAA and BIPAC Momentum source readers

`ipaa_momentum` reads the named, retained 2026-10-05 IPAA item/action snapshot.
`bipac_momentum` records the exact public catalogue request as unresolved when
it returns `[]`; it never produces a successful empty scorecard. Central
integration owns registration, qualification-ledger changes and adoption.

## Accepted source and boundaries

IPAA's `ipaa1` tenant supplies bills with `Session`, nested `vote_records`, and
nested `legislators`. The publisher client constructs its offered Congress and
chamber choices from that complete array. `SCOPES` in
[`ipaa_momentum.py`](../../../src/spicy_docs/sources/scorecards/ipaa_momentum.py)
names the reviewed editions, newest first. The captured bill with a 112th
Congress label has no vote records and does not establish an offered edition.
Earlier holdings and the latest publication outside this site remain unknown.

The accepted rendition contains native items, publisher positions and member
actions. Session scores are calculated in the publisher browser, while lifetime
scores require a separate request. Neither a complete rendered score table nor
a lifetime response was retained in the survey. The reader therefore creates
no metrics or ratings. It does not reproduce the publisher's weighted formula.
Native `NA` action text stays an action, not a rating or an inferred `N/A` value.
A later rendered-rating reader must apply the established native missing-score
display handling while retaining the original values.

Each edition requires the exact publisher homepage, application page, shared
client and catalogue byte pins. The native JSON must reach end of file, use the
reviewed fields and types, and reconcile the selected vote IDs and every vote's
member-occurrence count. These counts are reviewed capture measurements, not
publisher-declared totals. The snapshot separately retains the publisher's
literal vote tallies, including NULL values and discrepancies with member lists.
A second catalogue observation captured later on the same day matched the
survey bytes and supplies the reread in qualification replay.

This is a named historical capture, including the ongoing 119th Congress as it
was observed. `is_current=False` prevents the frozen rendition from claiming to
refresh today's service. A changed hash, incomplete list, schema change, wrong
tenant, wrong native relationship, HTTP refusal or unsupported edition fails
the acquisition and preserves prior rows.

## Field and identity preservation

| Original data | Retained output |
| --- | --- |
| Bill fields other than the nested vote list | Complete native JSON in a bill methodology row, with the bill's JSON path |
| Vote fields other than the nested member list | Complete native JSON in a vote methodology row, including both native IDs, weights, disabled status, summaries and tallies |
| Vote motion, date, bill citation, chamber and publisher position | Literal item fields and explicit source paths; no inferred roll number |
| Each original member object | Complete native JSON in member `notes_text`, plus literal identity fields and source path |
| Member `Vote` | Literal `action_text` with a metric-free item result |

Bill and vote metadata remain separate from the nested records. The reader
retains all selected occurrences; it does not fabricate missing member/item
cells. A bill's `Votes` field is not interpreted as the count of selected
`vote_records`.

Keys use the tenant, native vote ID, native legislator ID and an occurrence
ordinal. Duplicate native IDs are ranked by their complete original member
object, so array reordering preserves the set of keys. Exact duplicate records
retain their multiplicity. Different votes keep separate member contexts,
including differing names, parties and districts. Zero `KnowWhoPersonID` stays
zero. These are publisher identifiers; no identity joins or district decoding
occur. Source paths retain original array positions even when stable keys do
not depend on array order. A corrected source requires a newly qualified pin.

## BIPAC availability

The `bipac` tenant's anonymous catalogue request returned `[]` in both the
survey and a fresh request. The focused follow-up retrieved the same semantic
CMS page catalogue, including membership and login page metadata, but recovered
no congressional rating edition. This is `original-unrecovered`, not proof of
retirement, historical absence or a particular gated scorecard.

The next missing input is an original, edition-identifiable *Review of the
Congress* or an explicitly authorized member-portal scorecard export. General
marketing about scoring and IPAA's data cannot substitute for BIPAC's original.
Discovery stopped after the surveyed exact vote route and its focused page
catalogue follow-up. No account login, archive outreach or purchase occurred.

## Capture and reuse

[`momentum_capture.py`](../../../src/spicy_docs/sources/scorecards/momentum_capture.py)
is a narrow helper for the two observed tenants. Their original client files
have identical SHA-256 digests, and both original anonymous-token recipes work.
The helper delegates byte bounds, request budgets, pacing and HTTP behavior to
`BoundedHttpCapture`. It allows only reviewed URLs, sends the token only to the
selected tenant, stops on access refusal, omits authentication bodies and
rejects credential echoes before a caller can retain them. When opening
successive clients, callers must also pace the transition between tenants;
each client's interval starts with its own first request.

Callers inject this fetcher into `ScorecardContext` and retain source bodies
privately. Public evidence defaults to `hash_only`; inspected public access
establishes no redistribution license. The frozen reader primarily supports
retained replay and refuses live drift until requalified.

Later consolidation can promote anonymous tenant-scoped capture and exact
native-tree validation after another populated tenant is qualified. Keep
tenant identity, offered editions, item semantics, source inconsistencies and
score availability in explicit publisher modules. BIPAC's empty response does
not justify a shared rating parser.

## Verification and review inputs

The synthetic cases in
[`test_scorecards_momentum_predry.py`](../../../tests/test_scorecards_momentum_predry.py)
cover literal fields, repeated and zero IDs, reordered occurrences, incomplete
membership, unknown fields, wrong relationships, byte drift, transport errors,
tenant isolation and credential-safe failures. The task also ran the repository
gate and qualified originals through the shared `RetainedScorecardBatch`.

Private receipts live beneath
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/finish-20261004/root/parallel-publisher-implementation-20261005/momentum/`.
See `input-verification.json` for source-document and original-body pins;
`native-qualification.json` for the independent locator-driven field comparison;
`canonical-entry-proposals.json` for proposed edition entries;
`shared-replay-*/receipt.json` for independently issued snapshots, full-family
semantic comparisons and admitted hash-only evidence; and `implementation.json`
and the final handoff manifest for status and validation pins.

The replay runtime is a privately copied, hash-pinned SpicyRegs source tree.
Temporary registration exists only in the replay process and is restored before
exit; `temporary-registration.patch` records its equivalent source edit for
central review. No central source file, registry, schema, version, ledger,
publication state or deployed service changes as part of this implementation.
