# Chamber legacy HTML grids

The [`us_chamber_legacy_html` reader](../../src/spicy_docs/sources/scorecards/us_chamber_legacy_html.py)
acquires the named original publisher pages through explicit Internet Archive
captures. Each edition includes both chambers, every continuation table,
published year and cumulative ratings, every numbered scoring column, and the
complete item narratives available in that rendition. Archived native HTML is
distinct from a live publisher API. Campaign integration entries retain the
exact source, reader, qualification and replay pins.

Admission checks the original route and canonical identity, edition and chamber
heading, complete HTML trailer, expected table family, literal legend, full
state-heading sequence, rectangular rows, numbered item inventory and column
links. Independent rereads must agree on all source facts. House continuation
tables can begin inside a state; context follows the preceding table. Literal
`(cont.)` headings remain headings, preserving their source spelling and
locations. Missing tables or middle state headings refuse the update.

The reader preserves source names, district prefixes, state context, party
parentheses, unlabeled identity columns and surname-only observations. Blank
first names remain absent. The source's unlabeled Senate numeric column is
retained without asserting an identifier namespace. Keys use literal member
name and chamber/state/district context. No official identity is invented.

The legend's original statements remain beside the grid headers. This includes
the source's second-session statement in its 2007 edition and the copied 2008
year and Congress text in its 2009 and 2010 editions. The reader keeps the
edition/year headings and these conflicting statements separately; it does
not repair the publisher's periods or assign a Congress or session to items
from a calendar year. Cumulative header spellings and their original period
description remain literal.

`+`, `-`, `?`, `S` and `P` keep the publisher's legend meanings. The vacancy
token `*` is supported where that edition explains it. Blank cells remain
blank with undisclosed meaning. Native `NA`, `N/A` and `n/a` ratings use `N/A`
in output columns while notes retain the original value. Reported numeric
scores remain published values; this reader does not reproduce the scores.

Each publisher item remains distinct, including multiple actions on the same
bill. Literal bill and amendment citations come from the numbered titles.
Full original narratives remain in chamber methodology observations. General
policy support or opposition in those narratives does not automatically become
a vote-specific `Y/N` target. Roll numbers, official actions, item weights and
exact metric participation remain absent where the publisher does not state
them in a separately qualified form.

Completeness covers the observed full source grids; it does not mean the
publisher includes every official congressional member. Numeric population
counts are not declared separately on these pages. Current original-route
failures remain acquisition observations, without declaring the publisher
retired or deleting historical rows. Public evidence defaults to `hash_only`;
redistribution rights remain unestablished. See the bounded synthetic
[fixtures](../../tests/fixtures/scorecards/us_chamber_legacy_html) and
[focused tests](../../tests/test_scorecards_us_chamber_legacy_html.py).
