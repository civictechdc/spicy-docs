# Children’s Defense Fund Action legislative report card

`childrens_defense` reads CDF Action’s original
[directory](https://cdf-action.org/legislative-report-card/), linked member
profiles, [bill list](https://cdf-action.org/reportcard-bills/) and
[methodology](https://cdf-action.org/about-the-report-card/). Publisher pages
link to their Pantheon host for pagination and most member profiles; both
originally advertised hosts are allowed. No congressional source is re-ingested.

The supported edition is the explicitly stated **117th Congress** on each member
detail page. The index banner says “Updated through 2023 Q1 of the 118th Congress.”
The reader retains both source period observations and the conflict. It refuses
profiles from another Congress instead of treating the banner as sufficient
evidence to relabel the underlying member population.

The primary metric preserves the published `A`, `B`, `C`, `D`, `F` and `L` values.
The publisher uses `L` for congressional leadership because the model does not
fully capture that role. No grade becomes a numeric score. Additional measurements
preserve votes for children, bills sponsored, bills cosponsored, the reported
sponsored-or-cosponsored total, and actions against children. Singular/plural
display labels share the corresponding measurement; each rating retains its
literal label. Directory, profile counters and narrative counts must agree.
Member names, party, state, district and publisher post IDs remain unchanged.
Bioguide-looking profile slugs remain publisher locators; they do not become
invented standard identifiers.

Every published member action occurrence survives, including repeated entries
and combined actions such as “voted for and co-sponsored.” Actions remain
publisher-reported statements. The reader preserves positive/negative source
classifications and the literal bill labels and official links. It does not
manufacture roll calls, official actions or contributions.

Some profile HTML item IDs disagree with their linked bill numbers. The bill
catalog and profile items therefore have separate source identities. Profile
items use the native HTML ID plus the exact citation/link/title fingerprint;
their action occurrences also retain source order. These identifiers do not
claim to be official bill numbers. Matching and analysis remain downstream.

The source bill list uses bold text for bills publicly endorsed by CDF. That
attributable position survives alongside the methodology’s extra-credit rule.
Other listed bills have NULL publisher positions. Numeric weights, bonuses,
grade thresholds and undisclosed exclusions are not inferred. The original
methodology describes the discontinued vote-only scorecards through 2011 and
the broader model introduced in 2020. The current reader covers the disclosed
117th-Congress rendition; historical editions require their own source evidence.

Completeness requires every advertised page, reconciliation against source
grade/party/chamber/state facet populations, every linked profile with its
expected publisher ID and explicit Congress, and every disclosed bill-list
entry and profile action. The reader repeats the entire directory, every
profile, the bill list and the methodology and compares their semantic facts.
Failures, challenges, changed populations, incomplete pagination and conflicting
summaries refuse the update. Historical rows remain additive downstream.

The bill list and narrative claims about the underlying scored corpus differ.
The reader establishes completeness of the **published list and profiles**;
it does not claim that the publisher disclosed every underlying scored bill.
Measured original-source comparisons, those discrepancies, source hashes and
the complete ordered replay are retained outside the repository under
`receipts/scorecards-expansion-20261004/childrens_defense/`. See
`original-comparison-qualification.json`, `117-qualified/captures.json`,
`117-qualified/shared-replay-qualification.json` and
`117-qualified/integration-entry.json` for acceptance evidence.

Public evidence defaults to `hash_only`. Raw HTML, source comparisons and failed
attempts remain in the private corpus. WordPress advertises a public API index,
but its inspected routes do not expose the member report-card data; it is a
discovery input rather than the source of these ratings. Synthetic fixtures
exercise complete pagination, leadership grades, source period conflicts,
repeated actions, misleading HTML IDs, endorsements and failure preservation.
