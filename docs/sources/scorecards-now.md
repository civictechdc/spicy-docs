# NOW archived congressional action grids

`spicy_docs.sources.scorecards.now` reads the original National Organization
for Women **2008 combined-session House and Senate grids** and a separately
named **2006 combined-session Senate grid**. Selected archive URLs and source
population bounds are in
[`now.py`](../../src/spicy_docs/sources/scorecards/now.py).

The source supplies member-level actions and explicit item descriptions, but
no aggregate member score. The reader emits items, members, action results
and source context; metrics and ratings remain empty.

## Source fields and completeness

The reviewed 2008 originals contain 447 House and 102 Senate member
occurrences, including replacements, with sixteen actions per chamber. The
2006 Senate original contains 101 occurrences and twenty-three actions.
These are measured source populations, not official roster sizes.

Complete all-state selectors, state boundaries, member rows, item columns and
every narrative must reconcile. Native biography IDs and row IDs remain
publisher identities. Party, state and district come from source labels;
the reader does not add official member identifiers.

`+`, `-`, `NV`, `I`, `P`, `S`, `Y` and `N` remain literal source marks. The
original legend explains their meaning. No mark becomes an inferred official
vote, numeric contribution or published percentage.

Each item's literal date, roll number and native detail URL establish its
source Congress and session. Combined sessions remain combined at edition
level. The shared `capwiz_html` helper keeps the scored-item detail link
separate from contextual links, preserving every original href, attribute and
occurrence. The 2006 doubled route prefix is retained verbatim; removing it
for query validation does not repair the published URL. Literal malformed
2008 header attributes also survive in source context.

Source context preserves the original character-set declarations. A change to
that metadata on reread refuses the snapshot, as other authored source changes
do.

## Acquisition limits

Existing `ScorecardContext`, bounded HTML reads and complete-bundle checks
cover the selected originals. The reader requires closing HTML, the expected
publisher and period, complete ordered tables and narratives, explicit
position sentences and stable authored rereads. Failures refuse the entire
scope and preserve prior rows. Evidence defaults to `hash_only`.

The 2006 House original has twenty-two action columns but only nineteen
narratives. It remains unsupported; no Senate or later-edition description
fills the missing items. Other editions remain unqualified. Retained offline
rereads prove reproducibility for the captured originals, not fresh live-site
stability or archive-wide completeness.
