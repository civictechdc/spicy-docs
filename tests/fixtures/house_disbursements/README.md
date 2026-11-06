# Official House CSV excerpts

These files contain the original header and selected complete records from
official House Statement of Disbursements CSVs. Records were copied byte for
byte, including line endings, header padding and whitespace-only fields.
The 2016 Q1 and 2019 Q1 detail excerpts retain their original Windows-1252 encoding.

`provenance.json` pins each complete original by URL, capture time, SHA-256 and
byte size. It maps each fixture record to its original record and physical line
coordinates, and pins the excerpt's own bytes. An excerpt is not a complete
quarter and its hash differs from the original's hash.

`expected_refusal` marks the malformed 2021 Q1 detail excerpt. Original line
92784 fills its unnamed trailing column and shifts the named fields. The parser
refuses that unqualified excerpt. The full retained original has a separately
qualified PDF-backed correction that quotes the complete CSV vendor name and
restores column alignment. The PDF prints a semicolon where the CSV has a
comma; normalization preserves the CSV comma. An excerpt does not inherit the
full original's correction.

`approved-corrections.json` contains the independent PDF review's exact source
records and expected values. `pattern-corrections.json` retains reviewed
transaction patterns, historical invoice evidence, unresolved findings and a
separate proposed correction, including supporting original records from
adjacent quarters. Each source includes its original header and explicit
encoding, so tests can exercise a reviewed record without assuming a layout
from its year. Aggregate cases name the allocation corrections they depend
on. Tests inject bounded fixture pins to exercise qualified repair paths;
the production rules require the full original's hash, size and coordinates.
The complete-inventory review adds exact approved date cases, the independent
review verdict, whole voucher peers and supported advance renewals. Rejected
date proposals remain unresolved fixtures; a valid renewal must retain both
its source dates and its descriptive future-service flag.

`inventory-corrections.json` adds independently reviewed split-vendor and
encoding cases from the complete advertised CSV inventory. It retains the
different PDF typography alongside expected CSV values, including accents and
inverted question marks, and exercises the identifier layout's empty trailing
column. The review also checks affected account totals independently of row
parsing; campaign receipts retain those full-file checks and mutation results.

The selected records exercise transactions, subtotals, organization totals,
negative and zero amounts, different YTD/QTD amounts, repeated identical rows,
alphanumeric vendor IDs, legacy accented text and unusual source dates. Synthetic
quoted multiline fields and leading-zero values are labeled separately in the
tests; they are not represented as publisher observations.

Original captures, receipt metadata, reproducible selection script and the
independent manual raw review are retained outside Git under
`~/Work/corpora/supply-2026-09-02/receipts/house-disbursements-20261105/`.
The expanded inventory and independent review are retained under
`~/Work/corpora/supply-2026-09-02/receipts/congress-disbursements-2008-20261106/`.
