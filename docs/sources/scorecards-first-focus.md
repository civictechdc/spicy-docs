# First Focus Campaign for Children federal scorecards

`first_focus.FirstFocusPDFReader` reads a reviewed named edition from the
[original publisher archive](https://campaignforchildren.org/legislative-scorecard/).
The 119th Congress full-session 2026 report and first-session 2025 report publish
Champions and Defenders of Children, their Key Votes, their Key Bills and their
methodology. The reader publishes the complete named tier cohort. The reports do
not disclose all-member ratings, member numeric scores, numeric weights or an
individual member action grid.

The primary metric preserves `CHAMPIONS` and `DEFENDERS` as literal tier values,
with NULL numeric values. Member labels, chamber, party and state remain as
printed. House districts appear in the 2026 report; the 2025 report omits them,
so they remain NULL. No publisher ID, Bioguide ID or unlisted person is invented.

Every printed `FFCC Position` entry becomes a scoring item. Vote entries retain
their explicit chamber, session and roll-call number. Bill entries retain their
literal citations and all named sponsors in source-backed item methodology.
`SUPPORT`, `OPPOSE`, `MIXED` and `MONITOR` remain distinct publisher positions.
The explicit position text takes precedence over a conflicting icon; the source
presentation remains documented. One 2026 entry prints only a position and
sponsors: it retains a NULL title and citation, with an occurrence-based identity.
The 2025 citation `H.R.E.S. 81` remains as published. Duplicate citations retain
separate source occurrences. Sponsors are not converted into member item results.

The published methodology preserves positive and negative points, sponsorship
and cosponsorship, original-sponsor weighting, political-courage bonuses and
letters, speeches and hearings. Weight and participation fields remain NULL
where the publisher supplies no numeric rules. Score reproduction is unavailable.

Inputs pass through shared `DefaultReader` document rendering and Gemini
`gemini-3.8-flash` with medium thinking and publisher-specific data-shaped output.
Every semantic member field and scoring entry is compared with original encoded
text, source page populations, explicit citations and directly inspected source
images. Private receipts retain the original inputs, first attempts, corrective
passes and source comparisons. Production acquisition uses the reviewed facts;
it does not launch a model.

The reader requires private observation retention and exact source and reviewed
fact SHA-256 pins. It re-reads the complete original PDF before admitting an
update. Changed bytes, failed requests, incomplete facts, invented scope and
unretained observations refuse the update and preserve prior rows. Public
evidence defaults to `hash_only`; source PDFs and model outputs remain private.

Measured qualification and ordered SpicyRegs replay are recorded under
`receipts/scorecards-expansion-20261004/first_focus/{2026,2025}-qualified/` in the
private source corpus. See `*-original-comparison-qualification.json`,
`captures.json`, `shared-replay-qualification.json` and `integration-entry.json`
for populations, exact source and reader pins, and acceptance evidence.
Synthetic fixtures exercise tier scope, mixed and monitoring positions, absent
districts, duplicate citations, unidentified items and failure preservation.

The publisher also links older original reports. Their retained source captures
and remaining edition-specific qualification work are listed in
`first_focus/archive-next-actions.json` in the same corpus. The obsolete
`ffccscorecard.org` domain and one stale 2025 PDF URL fail, while publisher-linked
original sources work. Those failures do not establish publisher retirement.
The linked PolicyNote Bill Tracker PDF is a separate discovery input with a
different observation period; it does not supply a member score grid.
