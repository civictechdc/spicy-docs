# NETWORK congressional voting records

`spicy_docs.sources.scorecards.network.NETWORKReader` reads the publisher's
[2025 voting-record page](https://networklobby.org/2025-voting-record/) and its
[original PDF](https://media.networklobby.org/uploads/2026/01/2025-NETWORK-Voting-Record.pdf).
The named scope is `network:2025-pdf`, the first session of the 119th Congress.
See the module for the exact source and qualified-observation hashes.

The reader requires caller-supplied, privately retained semantic observations.
Qualification used the shared SpicyDocs `DocumentExtractor`, `DefaultReader`,
`FullPage` and Gemini structured outcomes, followed by independent comparison
with the PDF's embedded text, individual text spans and rendered source pages.
The outcome describes members, published ratings and scoring items; it does not
reconstruct a visual table as the data model.

The complete source charts contain 100 Senate and 446 House rows, including
delegates and members who did not serve the full term. The PDF states seven
Senate and ten House scoring items. Qualification checks every published rating,
all 5,160 item symbols and each original item narrative. These measurements
describe the pinned PDF, not general publisher coverage.

## Literal mapping

Each chamber has its own published percentage metric. Preserve `NV` and `N/A`
with a NULL number. Preserve every printed percentage independently of its
action grid; do not reproduce the score or assign undisclosed item weights.

The four original result glyphs remain `+`, `–`, `o` and `|`, respectively
representing publisher agreement, disagreement, nonparticipation and inactive
membership. The reader leaves `action_text` NULL because the grid reports
agreement with NETWORK, rather than literal official Yea/Nay actions. Item
preferred positions are separate source-stated `Yea`/`Nay` values.

Keep the original member label in `notes_text`, including composite labels
`R–GU` and `D–VA–8`. Split only the source's explicit components: the latter
supplies district `8`; other districts remain NULL. Keep exclusion stars and
the publisher's explanation. Printed names remain abbreviated where the source
abbreviates them. The independently printed honor rolls and contextual essay
remain source methodology observations, rather than a second invented metric.

Item identities combine chamber and publisher ordinal. The source-stated bill,
roll, date and preferred action remain separate fields, with literal citation
occurrences available to downstream resolution. Descriptions that refer to
another PDF page remain literal references rather than copied implied text.

## Source conflicts and completeness

Qualification preserves the Laken Riley Senate date/tally that repeats the
reconciliation item's statement; the TAKE IT DOWN Senate roll citation beside
an outcome describing unanimous consent; and the House date `April 2025, 2025`.
These are publisher observations. Official resolution may expose the conflict
but must not rewrite the source layer.

Acquisition checks the original page's canonical URL, edition heading and PDF
link; verifies the pinned source and semantic-observation bytes; then rereads
the PDF and original page. Exact PDF bytes must remain stable. The publisher
page contains an empty header before the edition heading, so its observed
header structure is handled explicitly.

All reviewed page membership counts, chamber/ordinal item identities, glyph
domains and methodologies must reconcile before producing a complete snapshot.
Changed bytes, missing source links, HTTP refusals, incomplete observations or
repaired source facts refuse the update. Prior accepted rows remain the caller's
responsibility. Public evidence defaults to `hash_only`; retention does not
establish redistribution rights.

The publisher's [Connection archive](https://networklobby.org/newsroom/connection/)
provides historical discovery leads. Earlier annual voting records require
separate acquisitions and qualification; this reader does not imply complete
historical coverage.

Focused checks: `uv run --frozen pytest -q tests/test_scorecards_network.py`.
