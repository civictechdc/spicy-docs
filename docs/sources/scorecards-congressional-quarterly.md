# CQ Roll Call native vote-study tables

`congressional_quarterly` reads the original CQ Roll Call 2025 presidential-support
and general-participation House/Senate tables. These are separate named
renditions selected by `edition("presidential-support")` and
`edition("participation")`. `list_scorecards()` enumerates these supported choices;
it does not claim to enumerate CQ's archive.

The publisher's presidential-support article links to
[presidential-support House](https://media.cq.com/pub/table/index.php?id=547) and
[presidential-support Senate](https://media.cq.com/pub/table/index.php?id=548).
The original CQ-hosted participation tables are
[participation House](https://media.cq.com/pub/table/index.php?id=553), and
[participation Senate](https://media.cq.com/pub/table/index.php?id=554).
The complete public native HTML tables supply literal names, state headings,
House districts, three measurement cells per member, a typography party key,
and chamber-specific definitions. The source defines the metrics, rather than
preferred legislative actions; the reader emits no scoring items or action grid.

## Preserve what each table reports

Each chamber has its own metrics and source-located methodology containing the
complete table metadata, heading, definitions, source/footnotes where present,
column headers, state headings, presentation script and publisher footer.
Embedded metadata is decoded as literal JSON through the shared strict decoder;
the reader does not execute JavaScript or treat that object as an API.
Source creation and revision dates remain publication metadata, separate from
the explicitly stated 2025 measurement period. No Congress or session is inferred.

Presidential support/opposition use the votes with a presidential position on
which the member voted yea or nay. The source says failure to vote does not lower
those scores. Their participation metric uses the distinct chamber denominators
stated in the original definitions. General participation instead reports
eligible floor votes, votes cast and a percentage; its definitions exclude
quorum calls and do not count voting present as participation. These values
are retained without recomputation. The Senate support table's procedural-vote
footnote stays in its original chamber context.

Bold, plain and italic member names follow the source key's literal
`Republicans`, `Democrats` and `independents` labels. The native name-cell HTML and
format remain in each member's notes. No publisher or official member ID is
invented. Keys use literal chamber/state/district/name and an occurrence ordinal,
so in-year replacements and repeated native occurrences survive.

Literal `--` cells have a NULL number; empty cells remain an empty `value_text`
with a NULL number. The all-blank `Gluesenkamp PГrez, Marie` row remains a member
with all three ratings, including the original Cyrillic spelling. `AL` remains
a district literal. The two unstyled participation-House state headings are
recognized only at their reviewed positions, with exact labels, empty cells
and the full surrounding state sequence. Neither CSS alone nor blank values
alone classifies a row.

## Establish a complete named snapshot

Acquisition reads both chamber originals, checks complete HTML EOF, the exact
unfiltered table identity, all source state cohorts and every member cell, then
rereads both originals. All parsed facts, literal metadata and retained authored
context must agree. Measured cohort counts in the module are qualification
bounds from those original tables, not publisher-declared or official rosters.
The two renditions intentionally keep their differing House populations.

Unexpected rows, pagination, notes in structural containers, attributes, metric
syntax, failed HTTP, truncated HTML, changed metadata or a differing reread
refuse the whole rendition. The caller preserves prior rows. Bounded HTTP,
captures, strict JSON decoding, literal decimals and whole-family validation
reuse the existing scorecard infrastructure. Public tests use bounded synthetic
HTML; original inputs and complete field/reference replay evidence stay private.

The original CQ footer reserves all rights. Public evidence defaults to
`hash_only`; public access establishes no redistribution permission. The
publisher-linked perfect-attendance Datawrapper subset has conflicting prose
and dataset counts and remains a separate unsupported discovery shape. It is
not substituted for a complete member roster. 2025 is the newest rendition
located in the qualification survey; other current series, later years and
archive intervals remain catalog questions.
