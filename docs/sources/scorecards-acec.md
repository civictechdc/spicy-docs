# ACEC congressional scorecards

`ACECReader` supports the original, source-defined 116th Congress edition: the
House and Senate rating PDFs and their separate vote-description PDFs, linked
from [ACEC's legislative scorecard index](https://www.acec.org/advocacy/legislative-scorecards/).
See `acec.SOURCES` for exact document URLs and SHA-256 pins. The reader requires
privately retained, reviewed semantic observations; changed source or observation
bytes refuse the entire update.

The source publishes a percent with ACEC, member action cells, explicit targets,
and numbered explanations. Actions include roll calls, bill cosponsorship and
funding-letter signatures. The Senate chart uses a different order from its
numbered descriptions; `CHART_ITEMS` records the exact reviewed mapping. No
roll call is fabricated for a letter or cosponsorship. House item 1 obtains its
literal `H.J.RES.31` citation from the chart; its reference locator identifies
that capture separately from the explanation PDF.

The adapter preserves surnames, clipped names, absent districts, state-heading
spellings and blank cells. Source `Pensylvania`, `West Viginia`, `Porto Rico`,
`Blunt Rocheste`, `Krishnamoorth`, lowercase `yea` and `Yean` remain literal.
Continuation headings stay source text. Source `L` is retained as the party.
Scott, Davis and Maloney repeat within the same state; stable keys include the
source page and row occurrence so they remain distinct. Historical resolution
must report ambiguity rather than expand names or infer districts.

All table pages and source-native action cells reconcile against separately
retained original text and images. Gemini's structured outcomes use the existing
SpicyDocs extraction pipeline with `DefaultReader`, `DocumentExtractor`,
`FullPage`, `gemini-3.8-flash` and medium thinking. Original candidates and raw
observations remain private alongside the exact native reference, reviewed
corrections and source-bound observation asset. The reported percent stays the
publisher's value. Overall denominator, item weights and the meaning of blank
cells are undocumented; the reader leaves them unknown.

The index advertises older Congresses. Some links are incorrect: the 115th House
issues link goes to a coalitions page, the 115th Senate score link goes to its
issues document, and several older Senate rating links go to state-site pages.
Those discoveries remain explicit follow-up work; an incorrect link does not
prove an edition was withdrawn. Archive editions require their own original
source capture and qualification before ingestion.

The private campaign's `existing/acec/semantic-qualification.json` records
complete parsed scope, native comparison, ordered capture manifest, observation
asset, reader and table hashes. Public evidence uses `hash_only`; public tables
retain original document URLs and private observation locators. The four sources
advance in one snapshot.
