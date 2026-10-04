# Alliance for Retired Americans

`scorecards.ara.ARAReader` reads the complete original 2025 voting record through
reviewed semantic outcomes. It requires exact original PDF and private outcome
hashes, a private observation receipt, complete member-page counts, and the full
House and Senate action keys. Changed source bytes require requalification.

The reader preserves the publisher's surname-only identities, state and district
labels, annual and lifetime scores, and original member-action glyphs. The annual
metric participates in the reported actions; the lifetime metric has no invented
item ledger. Original glyph legends remain methodology text. Native PDF font codes
are never accepted as action observations.

The final House chart prints a preferred-position header that conflicts with its
earlier charts and the explicit narrative for action 9. The original final header
remains in the methodology table; preferred actions come from the publisher's
explicit narrative instructions. Qualification records the discrepancy.

Roll calls, procedural votes, nomination votes, bills, and amendment chains remain
distinct source facts. Each amendment in a compound citation is retained in
`references_json`; no arbitrary amendment is selected. Member resolution and
official vote linkage belong downstream.

Qualification uses existing DocSpec/SpicyDocs PDF rendering and Gemini semantic
outcomes. Reviewed narrow member bands resolve ambiguous full-page action cells.
Original candidates, model settings, page hashes, and source comparisons stay
private. Public evidence uses `hash_only`. See provider constants and
`tests/test_scorecards_ara.py` for the qualified scope and refusal checks.
