# Planned Parenthood current cumulative profile rendition

`planned_parenthood_current.PPFACurrentReader` preserves the publisher's current
congressional roster, its selected current-office cumulative percentage, and
that office's native score history. It reuses the frozen Planned Parenthood
bootstrap, catalog and item interpretation plus `votervoice_public` transport
primitives. It has a distinct `current-cumulative` edition identity, separate
from the [per-Congress and archived-action renditions](scorecards-planned-parenthood.md).

The original publisher page describes the period as “current and preceding six
sessions of Congress.” The reader preserves that relative period and the complete
methodology rather than inventing annual bounds or treating it as a lifetime
score. The native client renders the selected office's score with `%`. The reader
preserves that literal display and its unambiguous numeric value. The response's
politician-wide `score` can differ; it remains a separate native value in rating
notes and never replaces the selected office's percentage.

The scope begins with the entire original `/Governments/USA/Officials` response
and selects exact `US House` and `US Senate` entries. President and Vice President
rows remain in source evidence. Every selected native politician ID is fetched
from the source client's `/Scorecards/Politicians/{id}?association=PPFA&user=null`
route. The occupancy ID selects the exact current office; there is no name match
or inferred correction. Roster names and profile names remain separate native
observations, including familiar and given-name differences.

An explicit null office score stays NULL. A complete profile with `offices=[]`,
`score=null` and `scorecards=[]` also remains a no-score observation. Those exact
conditions establish the source-defined empty shape; a missing requested office
in a nonempty profile refuses. Source errors and partial objects cannot become
that empty observation. The reader invents neither zero nor an `N/A` display.

Every selected-office score-history row retains its native `position`, `symbol`,
`score`, `notes`, title and outcome. The displayed symbol and position code remain
source observations; the reader does not translate them into official votes.
Every history criterion must belong to its exact source `cardName` edition. Item
metadata and preferred positions come from the original catalog and details;
differing profile titles remain in the raw result notes. Item references retain
literal source conflicts. Other office histories remain outside this selected
current-office rendition and survive in private original captures.

Completeness requires every selected roster member and profile, every observed
history criterion and detail, unique source identities, exact current-office
selection, and equality on complete independent roster/profile/catalog/detail
rereads. The qualification retains measured array lengths rather than claiming
separately publisher-stated counts. It compares every row directly against the
original JSON and passes the complete ordered manifest through SpicyRegs'
`RetainedScorecardSequence` and `check_reference`.

Use `hash_only` public evidence. The anonymous bootstrap header is private and
confined to fixed read-only routes on the original VoterVoice host. The shared
bootstrap refuses `full` byte redistribution. A caller supplies the bounded
transport and capture callback; the reader does not schedule, publish, resolve
members, or evaluate the publisher's score formula.

Originals, manifests, complete references and qualification receipts are retained
outside the repository under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/planned_parenthood/current-qualified/`.
The sibling `current-frozen-handoff.json` pins this rendition and its dependencies.
Fixtures are synthetic; source acceptance relies on the original comparisons and
exact retained replay receipts.
