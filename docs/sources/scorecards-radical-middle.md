# Radical Middle online congressional reports

The explicit `radical_middle` reader consumes the original historical HTML
reports linked from the [publisher homepage](https://radicalmiddle.com/).
See `REPORTS` in the reader for the complete reviewed online selection. The
107th and 108th Congress reports publish leader ratings and lettered issue-area
narratives. The combined 109th/110th report publishes an expert nomination poll.
These are distinct source editions and methods.

`list_scorecards(context)` validates the original archive links.
`acquire_scorecard(edition, context)` checks the complete article boundaries,
edition identity, native leader population and all lettered issue areas, then
compares every selected source fact against an independent reread. HTTP errors,
missing members/items, unknown shapes, changed source facts and an empty or cut
report refuse replacement. Source-defined online populations were reconciled
against the original reports in retained qualification receipts; no official
congressional roster count substitutes for that check.

Each rating keeps its exact unit spelling: `75%`, `65 points`, `6 votes` or a bare
number stays literal. An explicit decimal supplies `value_number`; the reader
does not calculate missing scores, append omitted units or convert a grade.
Member keys use literal chamber, name and source context, with no fabricated
publisher or official member ID. Place descriptions remain in member notes;
numeric districts and omitted states/parties stay NULL. An explicitly named
honorable-mention party cohort remains literal beside its source statement.

Issue-area IDs retain the publisher's `a` through `t` labels. The native bold
headings supply titles, while all original narrative paragraphs and exact
bill/amendment citation occurrences remain traceable. Sponsorship,
cosponsorship, caucus membership, letters and bundled votes are not forced into
individual roll calls. The expert poll's nomination votes are ratings, not
legislative actions. No member-item grid or official preferred action is invented.

The early online reports explicitly say their full printed scorecards cannot be
reproduced on the web page. The named online rendition is complete for what they
publish there; the unavailable printed grid remains an archive recovery task.
The poll identifies a larger set of nominees than the winners it actually lists;
unlisted nominees receive no fabricated zero or inferred identity. Its HTML title
and article use different period wording, and both survive unchanged.

The original FrontPage pages declare `windows-1252`. The reader decodes that
charset directly, preserving curly quotes and place names. Unclosed paragraph
tags near the poll certification are handled without duplicating later paragraph
contents into earlier records; independent raw HTML reconciliation checks this
boundary. Source publication issue text remains literal.

Original bytes, exact captures and independent references stay private. Public
evidence defaults to `hash_only`; redistribution rights remain unreviewed. Every
row uses its captured response's actual resolved URL. Focused synthetic checks
are in `tests/test_scorecards_radical_middle.py`.
