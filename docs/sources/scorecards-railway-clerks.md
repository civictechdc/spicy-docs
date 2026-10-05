# TCU / RCPL 2001 Senate voting record

`spicy_docs.sources.scorecards.railway_clerks` reads the complete original
**107th Congress, first-session Senate voting record** and its same-session
captions. The catalog ID remains `railway_clerks`; the source-time publisher
name is **TCU**, and the series is the Responsible Citizens Political League
(**RCPL**). IAM hosts the migrated originals. These are not substituted IAM
ratings.

The original TCU history identifies its earlier BRAC name and the 1987 TCU
name change. Publisher identity and legislative-department pages supply the
source attribution used by the reader. The exact selected routes are in
[`railway_clerks.py`](../../src/spicy_docs/sources/scorecards/railway_clerks.py).
This establishes edition-specific attribution, not an uninterrupted rating
series across organizational names.

## Source fields and completeness

The reviewed original has fifty state headings, 100 member occurrences,
eleven action captions and four printed totals per member. The reader checks
the complete ordered source inventory, every row width, the same-session
caption ordinals and explicit right-vote statements. Calendar year 2001 is
supported by the paired caption dates; the later CMS date is retained
separately and does not become the original publication date.

Literal marks remain source results. Each result's reason is the matching
original legend sentence. The four metrics retain session Right/Wrong and
cumulative Right/Wrong totals. Cumulative wording spans the 90th Congress
through this edition. Only literal `R`/`W` counts are checked against printed
session totals; no percentage, special-mark contribution or cumulative score
is calculated.

Printed names, party labels, state headings, cell syntax and occurrence order
remain source facts. Cell syntax is retained once in member notes; rating
columns carry the printed totals. Exact bill-citation and link occurrences
survive in the full captions. Unstated roll numbers, official member IDs and
metric-item formulas remain unset.

## Acquisition limits

Existing bounded source acquisition and complete-bundle validation require
the full grid, captions and attribution witnesses. The reader verifies source
routes, headings, period, legend and authored content, then rereads the full
selected inputs. Failures, missing captions and changed source scopes refuse
the update. Evidence defaults to `hash_only`.

Recovered House grids lack their action captions; one 2002 House row is also
truncated. Second-session Senate captions lack the member grid. Listed
108th Congress originals remain unrecovered, and a 2006 article supplies
only selected ratings. These scopes do not inherit the complete 2001 Senate
scope. Retained offline rereads establish reproducibility, not fresh network
stability or complete historical coverage.
