# Official election workbook rows

`spicy_docs.sources.fec.election_results.workbook_rows` reads reviewed official
FEC Federal Elections workbooks through the existing `literal_sheets` reader.
See `EDITIONS` in `src/spicy_docs/sources/fec/election_results.py` for the
reviewed cycles, title assertions, result worksheet names, and required header
cells.

Before yielding any rows, the reader verifies the retained original SHA-256
digest, checks the edition title and sentinel cells, and checks every reviewed
Presidential, Senate, and House result header. It then emits every physical row
across all worksheets in the workbook. Null cells, zero votes, cached formulas,
notes, summary tables, and overlapping appendix observations survive. The
reader does not select winners, collapse party lines, add electoral and popular
votes, or infer financial candidate identities.

## Supported editions and ballot-roster refusal

Official Federal Elections editions compile certified state returns, including
primaries, runoffs, unexpired/special terms, combined-party witnesses, and
ranked-choice rounds. The FEC's congressional ballot-candidate roster
(`2024congressgecands.xlsx`) is a different product with no vote totals and
fails the title/header checks before yielding any rows. Unreviewed cycles or
changed layouts refuse closed rather than borrowing another cycle's column map.
A refresh selects exact retained original bytes and rebuilds downstream
observations in a new output directory.

## Reuse and boundary decisions

Reuse research identified the MIT-licensed
`pmheideman/us-county-election-results` revision
`588d57b509a32203bffe7391c12df46c7f891685` and `adhni/vic-election` revision
`c241ec36ad9d7f1656f23e0b90824914504d10e6`. Their header and fusion examples
informed the review; no third-party parser code was copied or introduced as a
dependency, and their analytical filters were not adopted. The maintained local
OOXML reader handles all reviewed `.xlsx` editions. MEDSL is a secondary schema
reference, not the publisher or an ingestion dependency.

SpicyRegs owns multi-cycle interpretation, contest reconciliation, and
candidate/district queries. Its `fec_election_workbook_rows` table retains the
literal workbook rows across all sheets, while `fec_election_results`
interprets the reviewed Presidential, Senate, and House sheets while keeping
ballot lines, combined-party witnesses, ranked-choice rounds, electoral votes,
and appendix sheets strictly distinct.
