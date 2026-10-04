# Chamber historical HTML grids

The [`us_chamber_html` reader](../../src/spicy_docs/sources/scorecards/us_chamber_html.py)
supports the named editions in its source selectors. It acquires both complete
original publisher HTML chamber grids through explicit Internet Archive
captures, then checks the source rows, columns, legend and item declarations
against independent rereads. These archived HTML files are distinct from a
live publisher API. See the campaign qualification entries for captured
edition, route and byte pins.

Every `source_url` identifies the actual acquired archive response. Original
publisher URLs and archive timestamps remain in each chamber's source custody
metadata; `methodology_url` points to the original publisher route. Admission
requires the original route, canonical identity, chamber heading, final HTML
trailer, complete rectangular member rows and every numbered item declaration.
The literal state-heading sequence must match the named original; this prevents
a missing middle heading from assigning members to the preceding state.
Missing responses, changed legends, unmatched columns, malformed rows and
unstable rereads refuse the whole update.

The reader preserves the source's year and cumulative or lifetime measurement
headers. It keeps printed numbers as numbers, percentages as printed
percentages, and absent values without grade conversions. `NA`, `N/A` and
`n/a` use `N/A` in native output columns; notes retain the original value.
Units are stated only where the column contains a percent sign. No formula,
weight, member exclusion or specific item participation in either measurement
is inferred from the juxtaposed tables.

Each numbered action remains distinct, including multiple votes on a bill.
Congress, session and roll number come from explicit publisher roll
declarations. Amendment, bill and nomination references retain literal
spellings and occurrences. Published `Position: Y/N` targets are kept where
disclosed; their absence in another edition does not create a target. Native
`+`, `-`, `?`, `S`, `P` and blank cells remain literal publisher observations.
The source legend explains only the first three tokens in these renditions;
the others keep that disclosure limit rather than acquiring an official vote
meaning. Member action and scoring eligibility remain null.

Source first and last names, state fields and districts survive in member
notes. Surname-only editions remain surname-only observations. State headings
remain literal, including spelling errors; an explicit state code is retained
separately when supplied. Source-labelled Senate `District` values are kept
without giving them House district semantics. Stable keys use exact publisher
name and chamber/state/district context. No external member identifier or
historical resolution is invented.

This proves completeness for the full observed publisher HTML grids, rather
than an official congressional roster. The publisher does not state separate
numeric row counts on these pages. Public capture evidence defaults to
`hash_only`; redistribution rights remain unestablished. Fixtures and focused
checks are in [`tests/fixtures/scorecards/us_chamber_html`](../../tests/fixtures/scorecards/us_chamber_html)
and [`test_scorecards_us_chamber_html.py`](../../tests/test_scorecards_us_chamber_html.py).
