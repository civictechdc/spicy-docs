# FreedomWorks WordPress member tables

`freedomworks_wordpress.py` reads the complete original member tables in the
[archived Senate page](https://web.archive.org/web/20240509063510id_/https://www.freedomworks.org/senate-scorecard/)
and [archived House page](https://web.archive.org/web/20240509063156id_/https://www.freedomworks.org/house-scorecard/).
The House and Senate pages use the same native card and table syntax, with
explicit chamber-specific routes, roles, population bounds and state/district
formats. Each named rendition includes the entire native table, both member
score columns, every item title and the publisher's member action text. See the
reviewed source bounds and retained qualification for populations and digests.

Both headings say `117th Congress`, and the graph selectors default to `2022`.
Several Senate item titles explicitly name `118th`; the House item titles do
not supply a Congress. Retain each label without choosing a corrected year.
The card's Congress reflects its heading; an item's Congress is populated only
when its own title states one. Archive timestamps record custody rather than
new publisher editions or proof that the scores are final.

`Lifetime Score` and `Session Score` retain exact percentage strings and numeric
spelling. Every card shows both side by side, and neither the cards nor the page
designates a primary score, so both metrics leave `is_primary` NULL. Normalize
native `NA` to `N/A` in both value and status columns,
preserving the original in notes. Native card classes and the publisher's party
filter labels establish the displayed party mapping; retain both. Numeric IDs
remain unlabeled publisher member IDs. Neither a Quorum image URL nor a familiar
number proves an official crosswalk namespace.

House role labels include `US Representative`, `US Resident Commissioner` and
`US Delegate`. Preserve these, source omissions, prior/current member occurrences
and repeated district labels. Split a literal `NC-12` into state `NC` and district
`12`, keeping the complete original district string in notes. Senate state
labels have no district suffix. Do not substitute an official current roster.

Items retain exact titles and separate bill/amendment citation occurrences.
Titles are read with the [print reader's](scorecards-freedomworks.md#citations)
citation helpers: the shared `bill_number` grammar, including concurrent
resolutions, and its explicit `H.Amdt.`/`S.Amdt.` amendment pattern. Distinct
actions on the same bill retain
separate item IDs. The reader does not infer roll calls, preferred actions,
weights, official votes, scoring points or formulas. The page does not disclose
which metric receives an action, so the grid remains independent of metrics.
`Voted For Freedom` and `Voted Against Freedom` remain literal publisher actions.

Completeness requires the original unfiltered table, every reviewed row and
column, unique native IDs, matching repeated item titles, both score columns,
known chamber roles and district syntax, and the original footer. A separate
complete reread must agree on every selected fact. A failed response, missing
row, inconsistent title or class, changed value or unreviewed layout refuses
replacement. These are complete native table renditions, not a claim of complete
official congressional membership.

Overview cohorts, leadership previews, aggregate charts, individual member
profiles and other historical application responses remain separate
qualification work. Their values cannot replace these observations. Recovered
original JSON for `/wp-json/wp/v2/posts/get_single_chamber_graph_data` contains
leadership cards and chart arrays, not a complete member roster. It does not
establish a working current API. The earlier annual
[print reader](scorecards-freedomworks.md) remains independent.

Original bytes, ordered captures, independent raw-field comparisons, fresh
receipt replay and full table-family references remain under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/freedomworks/`.
The initial House byte-budget refusal remains beside the successful bounded
recovery. Public evidence uses `hash_only`; redistribution rights remain
unreviewed.

## Native rating tooltips

The reader retains each native `.score-tooltiptext` occurrence inside the rating's
`notes_text`, with its literal visible text and HTML source locator. Repeated and
blank occurrences stay distinct. Tooltip text does not establish an exclusion
category or official eligibility. A changed tooltip on the required reread
refuses the complete edition update.

The qualified House archive contains duplicate `N/A` tooltip text beside the
Session Score for Connie Conway and Mayra Flores. The Senate rendition has no
tooltip occurrences. These observations remain tied to the retained original
archive responses and exact qualifications.
