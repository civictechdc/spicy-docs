# National DAV archived federal scorecards

`spicy_docs.sources.scorecards.dav` reads named original national Disabled
American Veterans (DAV) Capwiz HTML renditions. The reader's `list_scorecards()`
lists explicitly recovered originals; it does not assert a complete historical
archive. `acquire_scorecard()` requires the complete selected HTML twice.

The 110th Congress, Second Session rendition contains the House grid. The
109th Congress, Second Session rendition contains both chamber grids. The
original application's state selectors hide existing rows in the browser;
every state and member occurrence is already present in the acquired HTML.
The older original has malformed surrounding layout and repeats HTML IDs;
ordered chamber, table and explanation locators preserve those occurrences.

Completeness requires closing HTML, exact archive custody, the original's
explicit Congress/session/chamber headings, all state selectors and measured
original state populations, every member and scoring cell, complete key-vote
explanations, matching repeated column links and the complete action legend.
The measured populations include published replacement occurrences. They are
qualification bounds, not official-roster totals or publisher-declared counts.
Every selected native field and remaining authored context must agree on
reread. A failed, empty, truncated or changed source refuses the update.

Native Capwiz numeric member and vote IDs remain publisher IDs. The member
key includes chamber; no official identity namespace is inferred. Names,
party/state parentheticals, printed district prefixes/suffixes, all cell
attributes, blank scores and replacement notes remain source-located.
An explicit numeric district prefix is retained when the parenthetical omits
it. Missing at-large labels remain null; no district is supplied from an
official roster. Repeated replacement districts remain separate members.

`Score` retains its literal percent and exact decimal, including blank values.
Every action cell remains present with its native glyph and legend wording.
`NV`, `I` and `S` do not become calculated eligibility or official actions.
The 110th rendition's preferred-position header is literal `+`; the older
rendition lacks that header and has null positions. No preferred Yes/No,
primary metric, equal weights, score formula or recalculated score is invented.
The explicit Congress and Second Session remain separate from vote dates and
archive timestamps; an edition year is not inferred from them.

Complete item titles, paragraphs, detail links and repeated citation
occurrences survive. Remaining source context includes the legend, member
change notes, filters and attribution, without copying member grids into a
methodology. Public evidence defaults to `hash_only`; original bytes,
discovery captures, archive custody and full qualification references stay
in the private campaign. Public fixtures contain synthetic prose and members.

The shared `capwiz_html` helpers retain observed DOM syntax; DAV still owns
its edition, population, grid and legend rules. The 110th original's detail
links are in direct description spans, while the 109th original's links are
direct description children. Reader version `/2` corrects the former's
detail locators to `dd/span/a/@href` and explicitly refuses a changed link
structure. All literal item, member, score, action and context facts remain
unchanged from `/1`; the private qualification retains both references and
the original locator failure.

DAV Minnesota's separately branded federal delegation spreadsheet is a
distinct publisher lead. This reader does not merge it into national DAV.
Unrecovered national editions and the current DAV advocacy application remain
discovery work, not absence or retirement.

See [scorecard infrastructure](scorecards.md) and
[synthetic tests](../../tests/test_scorecards_dav.py).
