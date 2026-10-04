# NTU historical HTML renditions

`scorecards.ntu_historical` reads the original National Taxpayers Union
[historical archive](https://www.ntu.org/ratecongress/page/past-congressional-ratings)
and the original rating pages and weighted vote lists linked there. It supports
the qualified HTML editions named in `REVIEWED`; the current PDF reader remains
`scorecards.ntu`.

Each edition uses a separate `YEAR-html-ratings-items` scope. Acquisition reads
the entire archive, both rating tables and the complete linked vote table, then
reads them again. A different edition, unknown cell layout, lost state group,
changed measured roster/list bound, partial row, duplicate vote, HTTP error or
changed reread refuses the whole update. The acquisition records actual resolved
publisher URLs on every row. Public evidence defaults to `hash_only`.

The member tables use parallel state groups. Older tables print abbreviated
names; the later qualified format places last and first names in separate
columns. The reader preserves their printed order and exact fields in member
notes. It preserves separate same-state duplicate surnames using a versioned
occurrence key, rather than inventing a publisher or official member ID. Party
and district remain absent when the source does not state them. These identities
require downstream historical resolution; an ambiguous abbreviation remains
unresolved.

Scores and grades remain separate metrics. Percentages retain their literal
asterisk suffixes; the numerical column reads the explicitly printed percentage
without its footnote marker. `N/A` stays nonnumeric, and standalone `NA` normalizes
to `N/A` while member notes and captures retain the original spelling. Blank
grades do not become reported grades. A member with blank measurements remains
in the member table. State/total averages and isolated percentages with no row
label remain separate literal methodology observations. An unlabeled percentage
does not become an inferred member score or inferred state average.

The weighted list supplies each native vote label, preferred position and weight.
An exact chamber/year prefix can identify the roll-number component; the complete
native label always survives. The 2019 House source prints labels such as
`119-7` beside its 116th Congress edition. The reader keeps that label unchanged
and does not reinterpret its prefix as the Congress or silently repair it.
Bill citations, amendments, titles, dates and member actions remain absent when
the list does not supply them. Grades are not recalculated from percent scores.

The source's introductory totals and observed finite vote list are independent
observations. In the retained 2018 originals, the introduction reports 39 Senate
and 168 House votes while the original list contains 37 and 166. In the retained
2020 originals, it reports 178 House votes while the original list contains 78.
The named HTML rendition retains these conflicts. It establishes complete
acquisition of that finite HTML rendition; it does not claim that the list
accounts for the full scoring methodology. No missing items are synthesized.
Alternate PDFs and earlier archive editions require their own qualifications.

Qualification inputs, independent raw-table references, source discrepancies and
ordered replay receipts live in the private campaign's `existing/ntu_history/`.
See `tests/test_scorecards_ntu_historical.py` for the acquisition and drift checks.
