# Official election workbook rows

`spicy_docs.sources.fec.election_results.workbook_rows` reads the retained
Federal Elections 2022 workbook through the existing `literal_sheets` reader.
It checks the original digest, publication title and reviewed Senate headers
before emitting every physical worksheet row. Null cells, zero votes, cached
formulas, notes, summary tables and overlapping appendix observations survive.
It does not select winners, collapse party lines or infer candidate identities.

The official workbook contains certified result compilations, including
primaries, runoffs and special terms. The FEC's congressional ballot-candidate
roster is a different product and fails the result-title/header checks.
Unreviewed editions refuse rather than borrowing this layout. A refresh selects
new exact original bytes and rebuilds downstream observations in a new directory.

Reuse research identified the MIT-licensed
`pmheideman/us-county-election-results` revision
`588d57b509a32203bffe7391c12df46c7f891685` and `adhni/vic-election` revision
`c241ec36ad9d7f1656f23e0b90824914504d10e6`. Their header/fusion examples informed
the review; no third-party parser code was copied or introduced as a dependency.
Their analytical filters were not adopted. The maintained local OOXML reader
already handles the selected XLSX, so an XLS parser is unnecessary. MEDSL is a
secondary schema reference, not the publisher or an ingestion dependency.

SpicyRegs owns interpretation and candidate/district queries. Its separate
`fec_election_workbook_rows` table retains the literal workbook, while
`fec_election_results` interprets only the reviewed Senate sheet. Appendix and
House observations remain literal; they are not silently added to Senate totals.
