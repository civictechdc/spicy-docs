# Bread for the World

`BreadWorldReader` reads the original publisher's [Congressional Scorecard PDF](https://www.bread.org/sites/default/files/downloads/congressional-scorecard-booklet-2014-lores.pdf),
headed “How the 113th Congress Voted” and “As of July 2014.” The introduction
limits this edition to January 2013 through July 2014. It is a snapshot within
the Congress, rather than the final Congressional voting record.

The reader needs caller-injected, pinned private observations and a retention
callback. The observations use SpicyDocs' existing full-page extraction reader
and Gemini's structured outcomes, with member facts and numbered item facts as
the output shape. Independent authored PDF text checks each member field and
result cell. Every source paragraph remains in its original character stream;
model-specific line-wrap interpretations never replace it.

The reviewed report has Senate and House score columns, numbered vote
descriptions, and member result grids. Literal name accents, state codes,
two-digit district suffixes and `AL` districts survive. Printed percentage
scores retain `%`; the optional number contains only the explicit numeric
spelling. Printed `NA` normalizes to `N/A` in the result column. The original
glyph remains in each member's raw source line, and its legend remains in the
methodology. The source combines “not a member” and “did not vote” in this
single token, so `reason_text` keeps that combined wording without assigning
eligibility or an official action.

Item identifiers use the source chamber and numbered column. The chart's
literal headings are titles, including “Nutriton Only Farm Bill.” Item-specific
methodology records preserve the full native descriptive paragraphs, their
narrative titles, printed outcomes and raw chart headings. Each metric item
links to that record. Repeated bill citations stay separate in `references_json`;
amendments stated only as `#960` remain `#960`. No roll number, session, action
date, official member identity or score formula is inferred.

Completeness requires the reviewed original PDF hash and final trailer, a
matching fresh source reread, the reviewed observation hash, every member-page
count, every source item ordinal and every result cell. A changed PDF, failed
reread, changed observations, missing page population, repeated identity or
invalid result glyph refuses the update. Both selected PDF captures retain
their roles: the first supplies the fields, and the second corroborates them.

The booklet also advertises a web edition with later 2014 votes. That is a
separate rendition requiring its own qualification. The advertised elections
URL currently resolves to a 2020 article. This redirect does not retire the
publisher or establish absence of other scorecards. Historical discovery and
the newer web rendition remain outside this named reader.

Evidence defaults to `hash_only`. Original PDF bytes and extraction observations
stay in the caller's private corpus; the module contains only reviewed hashes
and source-specific validation. See `tests/test_scorecards_bread_world.py` for
bounded synthetic fixtures and refusal checks.
