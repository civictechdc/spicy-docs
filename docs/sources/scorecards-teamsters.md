# Teamsters archived federal scorecard

`spicy_docs.sources.scorecards.teamsters` reads the named original House
rendition of the International Brotherhood of Teamsters' Capwiz scorecard.
The current [political action page](https://teamster.org/political-legislative-action/)
links to the publisher's [Scorecards index](https://teamster.org/political-legislative-scorecards/).
That index offers House and Senate editions for the 114th and 115th Congresses.
Its latest offered Congress is separate from the latest recoverable rendition
and from unknown newer coverage.

The recovered [original application](https://web.archive.org/web/20210416160812id_/https://ibt.capwiz.com/ibt/scorecard.xc)
explicitly states **115th Congress, Second Session**, and supplies its complete
House grid. Its vote dates are in 2018; archive custody is from 2021. The
reader leaves the edition year unset rather than promoting either date.
`list_scorecards()` lists only this named recovered rendition. It does not
claim a complete publisher archive or recover the offered Senate edition.

Completeness requires the closing HTML, exact selected archive route, native
publisher/chamber/period headings, both complete all-state filters, every
measured native state subtotal and member occurrence, complete scoring cells,
all repeated item links, state headers and spacers, the key-vote descriptions
and the complete action legend. All retained authored facts must agree on
reread. The filters hide rows already present in the original HTML; they are
not pagination. The measured population includes replacements and the
Northern Mariana Islands delegate. It is a bound for this named source,
not an official-roster denominator or publisher-declared total.

Numeric member and item IDs remain unlabeled publisher IDs. Member bio URLs,
printed district prefixes, names, parenthetical party/state/district fields,
cell attributes and literal cell content remain source-located. No GovTrack,
Vote Smart, Bioguide or other official identity is inferred from the numbers.
Repeated replacement districts remain separate native member occurrences.

`Score` retains the native percent and direct decimal spelling. Blank scores
remain null with the literal empty cell retained in notes. Native result
glyphs retain the publisher's legend; `0`, `S` and `NV` do not become inferred
eligibility or official actions. The explicit preferred `No` and `no` words
retain their case and explanation locators. Complete item prose and all
repeated citation occurrences survive. A citation mentioned as a standalone
bill in the explanation is a source occurrence, not an inferred bill for the
scored roll call. No primary metric, scale, item weights or score formula is
invented.

Remaining authored context includes the House and Senate change-note tables
with their blank description cells, filters, legend and publisher attribution.
The Senate change-note table does not establish a Senate rating grid. Member
and item detail links are preserved without acquiring those separate pages.

`capwiz_html` shares only the observed text, located-cell/header and item-link
syntax with DAV. Each publisher owns its source selection, population,
period, grid structure and legend. Teamsters explicitly selects the native
direct-span detail-link form. This is not a universal scorecard scraper.

Direct and Zyte failures for offered current Capwiz routes remain retryable
discovery evidence. The offered 115th Congress Senate rendition remains
unrecovered, and recovered 114th Congress pages remain catalog-only. No
JSON/XML scorecard API is established by these captures. Unsuccessful routes
do not prove retirement or missing editions.

Public evidence defaults to `hash_only`. Original bytes, full source prose,
authority/archive captures and independent whole-family qualification stay
in the private campaign. Public [fixtures and tests](../../tests/test_scorecards_teamsters.py)
use synthetic names and prose. See [scorecard infrastructure](scorecards.md).
