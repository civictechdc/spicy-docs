# CPAC current congressional ratings

`scorecards.cpac_current` reads the publisher's current federal edition from
[the CPAC Congress page](https://www.cpac.org/foundation/ratings/us). Its public
Wix CMS provides two catalogs: `PeopleDatabase` member profiles and
`BillDatabase` scoring items. The legacy GraphQL reader remains responsible for
its separately advertised historical editions; see `scorecards-cpac.md`.

The Congress page selects `currentRatingYear`. The reader captures the public
visitor bootstrap at `/_api/v1/access-tokens`, then sends the returned Wix Data
visitor token only as an `Authorization` header to the publisher's
`/_api/cloud-data/v2/items/query` endpoint. These are read-only queries using
normal anonymous visitor permissions. No administrator token or login is used.
The bootstrap must use `hash_only` or `metadata_only` public evidence. Header
values stay out of source tables, public capture metadata, and retained request
bodies. Private replay manifests can bind their canonical SHA-256 hash.

The reader queries the complete federal catalogs using the source filters
`peopleState == Congress` and `billState == Congress`. Every page must reconcile
its count, total, offset, and `hasNext` flag; unknown totals, duplicates, empty
continuations, and different federal scopes refuse the snapshot. Both complete
catalogs and the page-selected edition must remain unchanged on reread.

Only records whose native rating or bill year matches the selected current
edition produce source tables. Former members retain their earlier latest
rating years in the CMS: those profiles do not establish complete historical
annual scorecards. The snapshot records all native year partitions and selected
counts, so the excluded scope remains measurable.

`currentRating` and `lifetimeRating` map to separate annual and lifetime metrics.
API number spelling stays literal, including decimal suffixes. An absent or
null source field remains NULL, including for delegates and partial-year
members. The reader does not turn absence into zero or infer an exclusion rule.
The publisher's public profile metadata supplies percent units.

`ratingsMyCpacId` supplies the stable rating member identity. The separate
`myCPACId` profile slug and Wix record ID are retained as additional source
identifiers. A Bioguide-looking CPAC ID remains a CPAC identifier until
SpicyRegs resolves it. Member chamber and state come from the source's explicit
`title1`; district and party remain NULL when the CMS does not supply them.

Each native `billId` supplies a scoring-item identity. Different actions on the
same bill remain separate items. Explicit `billNumber` roll-call annotations and
bill citations remain separate typed references. `conservativePosition` stays
literal (`S`, `O`, or another source value), with its source path. The CMS does
not disclose item weights, member-level item results, or a complete scoring
formula; those fields remain NULL or absent. No official congressional action
or score reproduction is invented.

The reader uses the existing `ScorecardContext` GET/POST acquisition seam,
`Bundle` validation, and injected bounded transports. Dedicated synthetic tests
cover complete reads, pagination, token header scoping, absent values, former
member omission, repeated actions, source drift, HTTP failures, and stable
rereads. Real source capture, replay, table counts, and source pins live in the
private qualification receipts rather than redistributing publisher bytes.

The source index also links a complete member-grid PDF for 2023 and an
award-focused report for 2024. The report title and legislative year differ.
Those PDFs are retained for separate semantic extraction and do not substitute
for the current CMS member population.
