# Public Citizen archived congressional vote charts

The [`public_citizen` reader](../../src/spicy_docs/sources/scorecards/public_citizen.py)
acquires the named Senate and House HTML renditions in its source selectors.
These are archived original Public Citizen documents, not a live rating API.
The current publisher release
[Public Citizen Vote Analysis Shows](https://www.citizen.org/news/public-citizen-vote-analysis-shows/)
links the original `vchart00/map.htm` index. The archived index advertises
`allsen_1.IDC` and `allhs_1.IDC` forms. The CFM charts are separately recovered
publisher-owned archive routes; the reader does not assert direct index links
that the source does not contain.

Each rendition retains the acquired archive URL, original publisher URL and
archive timestamp. The Senate chart states `1999 - 2000` and the `106th
Congress`. Its year and session remain unstated. The House chart states
`1997/1998`, while the containing index states `1999-2000`; its Key and Return
to Map links point to `vchart98`. The reader preserves those period and
navigation observations and leaves House year and Congress null. Dates,
roster names and upload or archive timestamps do not resolve that conflict.

Every native member cell survives with its literal surname, state, district,
party, score and result glyph. Native `AL` and `N.H.` stay literal. Stable
member keys use exact source chamber/state/district/name context; no official
identity is assigned. Percentages retain the printed percent sign and exact
numeric magnitude. `Score` has no invented primary designation or scale.
The PAC, Other and Total dollar columns remain source-located financial
context in member notes, with the separate publisher explanation retained.
They do not become score metrics. Native `NA` uses `N/A` in output values;
notes preserve the original spelling.

The acquired `vchart00/key.htm` defines `+`, `-`, `O`, `I`, `P` and `S`.
Results retain those glyphs and the key's literal explanation. The House
chart's numeric `0` has no disclosed definition in that key; it remains a
separate glyph with no inferred official action or eligibility. Preferred
positions come only from the item's explicit `Public Citizen Vote = Yes/No`
or `PC Vote = Yes/No` statement. Roll numbers, bill and amendment citations,
dates and reference occurrences retain their source spelling. Sessions and
Congress numbers are never derived from dates or bill numbers.

The House source contains additional and repeated numbered descriptions beyond
its scoring columns. Each description occurrence becomes a distinct item and
keeps its complete authored explanation. Only the exact first-block fragment
references receive grid results and metric participation. Additional
occurrences have no fabricated results. The Senate's final numbered description
has no fragment anchor despite the grid's link. Its unique numbered publisher
presentation survives without creating an anchor. That defect remains explicit
in the rendition context.

Admission requires the closing HTML boundary, selected archive route, native
heading, exact column links, full rectangular grid, literal state subtotals,
all description occurrences and the complete key and financial explanation.
The reader rereads each original document and compares all native facts,
including complete authored text. Missing responses, malformed or partial
tables, unfamiliar glyphs, changed scope and unstable rereads refuse the
entire update. Completeness covers the source's observed table, without
claiming an official congressional roster or a publisher-declared row count.

Public evidence defaults to `hash_only`; redistribution rights remain
unestablished. All complete original HTML and authored strings remain in the
private qualification corpus. The committed
[fixtures](../../tests/fixtures/scorecards/public_citizen) use bounded synthetic
prose. The [focused tests](../../tests/test_scorecards_public_citizen.py) check
period conflicts, repeated occurrences, the broken anchor, glyph distinctions,
source locators, finance normalization and full-snapshot refusals.
