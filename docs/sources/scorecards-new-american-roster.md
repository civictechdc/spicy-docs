# Freedom Index: original congressional roster scores

`new_american_roster.py` captures the original application's complete federal
roster at <https://freedomindex.us/us/legislators/>. This rendition is separate
from the named reports in `new_american.py`.

The source's native Congress filter identifies each scope. Its internal
`session` ID belongs to the application and is not an official legislative
session number. The reader uses the application's original pretty route and
requires its selected native ID and printed Congress label to agree. A query
string can return HTTP 200 while silently retaining the default Congress; that
response does not qualify for a historical scope.

Every source card must reconcile to the declared roster count and contiguous
card indexes. The complete native issue JSON must contain exactly those member
IDs. Fresh roster, filter catalogue and methodology rereads must remain stable.
Each scope fails as a whole when any of these checks fail.

The source publishes cumulative Freedom Scores and grades in `data-fs` and
`data-fg`, selected Congress Session Scores and grades in `data-ss` and `data-sg`,
and issue scores in the `fi-legislators-score-issues` JSON map. The reader retains
all native values. Percentages and grades remain separate measurements. A native
empty percentage remains null; `NA` grades normalize to `N/A`, with the original
attribute value in rating notes. The reader does not convert grades or reproduce
scores.

The issue-label JSON omits some IDs present in the native score map. Those IDs
remain separate metrics with no invented name. An issue absent for one member
does not become a zero or an invented `N/A` rating. The label map and each exact
JSON score retain their source locators.

A historical Congress filter supplies source roster context. Cumulative Freedom
Scores observed today do not become a score as of the end of that Congress.
Issue periods remain unspecified where the source does not disclose them. The
source's roster is preserved as published; the reader does not claim that it is
a complete official historical membership roster. Downstream resolution uses
the existing congressional tables.

Source names, chambers, state names, district text, parties and native member
IDs remain literal. Apparent official identifiers in photograph filenames do
not become identity crosswalks. This rendition contains scores and methodology;
named-report items, profile action histories and downloadable PDFs have separate
qualification boundaries.

Private ordered captures, native references, reconciliation summaries and
integration entries are under the scorecards expansion campaign's
`existing/new_american/roster-*-qualified/`. See each receipt for exact native
filter, module, input hashes and parsed counts. Focused tests live in
`tests/test_scorecards_new_american_roster.py`. Public evidence uses `hash_only`
until redistribution rights are established.
