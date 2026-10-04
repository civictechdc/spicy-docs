# AAUW Action Fund

`scorecards.aauw.AAUWReader` reads the publisher's final 118th Congress PDF through
injected, reviewed semantic observations. The reader requires both the pinned
original report and pinned private observations. It retains a fresh observation
receipt and refuses changed inputs or incomplete member pages.

The complete report supplies House, Senate, and delegate identities, separate
118th, 117th, and 116th Congress scores, and current Congress votes and
cosponsorship results. Only the current metric has item participation. The reader
preserves the publisher's grade footnotes, empty cells, `NV`, ineligibility `I`,
and literal state spelling, including `HAWAI`. Standalone `NA` values normalize to
`N/A` in native rating columns; the pinned observations preserve the original.

The source explicitly gives votes and cosponsorships the same weight and describes
member exclusions. These remain methodology text; the reader does not invent
numeric weights or reproduce scores. Cosponsorship items retain bill citations
without an invented roll call. Distinct passage and cloture actions remain
separate items.

Qualification uses existing DocSpec/SpicyDocs PDF rendering and Gemini structured
outcomes. Original model candidates, settings, page hashes, source reconciliation,
and refusals stay private. The outcome schema describes members, metrics, items,
and actions rather than a visual table grid. Public acquisition evidence uses
`hash_only`. See the provider constants for exact source and observation pins and
`tests/test_scorecards_aauw.py` for refusal and fidelity checks.
