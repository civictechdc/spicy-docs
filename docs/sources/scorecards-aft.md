# AFT's original congressional voting record

`spicy_docs.sources.scorecards.aft.AFTReader` reads the complete original
American Federation of Teachers `Voting Record` for the 111th Congress.
The original publisher URL was `http://www.aft.org/votes`; the selected
[archived original](https://web.archive.org/web/20120616151817id_/http://www.aft.org/votes)
returns the PDF bytes directly. Acquisition locators retain that actual
archive response URL. The original publisher URL remains custody metadata,
with the publisher's name and preparation statement retained from the PDF.
The current route's 404 does not establish retirement or source absence.

## Preserve the native judgments

The pinned original contains seven printed pages. Its cover explicitly names
the 111th Congress, the span `2009-10`, and preparation in `august 2010`.
That preparation statement does not become a publication date or a single
annual period. The reader leaves the year, session and publication date null.

Independent enumeration of this original establishes 448 House member
contexts, ten House items, 107 Senate contexts and nine Senate items. These
are counts of the source's printed occurrences, including changed officeholders
and delegates; they are not official roster counts. Qualification reconciles
all 5,443 source result cells against native authored spans and structured
page outcomes. The source reports no aggregate member score. The reader
returns a metric-free item grid and creates no ratings, metrics, weights or
score reproductions.

`R` and `W` state agreement or disagreement with AFT's position. `X` states
that the member did not cast a yea or nay vote; `I` states ineligibility.
The House legend also defines `P` for present and `S` for the Speaker's
discretion not to vote. Original glyphs and the separate legends survive.
They do not become inferred official actions or eligibility fields.
The publisher's explicit `Y` and `N` position rows remain attributed to AFT.

Names, party letters and state headings retain native authored text. The
original font displays some authored text as small capitals; qualification
keeps that distinction in its source notes rather than applying an official
state crosswalk. Positional source keys distinguish repeated names without
inventing official or internal publisher IDs. No district or roll-call
number is inferred.

Short chart titles and full numbered explanatory headings remain separate.
Every original narrative fragment survives, including cross-page and
cross-column continuations. Repeated bill citations retain separate
occurrence IDs and original character locators; multiple actions on one
bill remain separate items. Publisher citations, including the Senate
vouchers narrative's `H.R. 1486`, are retained as reported.

## Acquire and qualify

Supply the pinned private `qualified_observations` asset and a private
`retain_observations` callback. The shared qualified-observation helper
checks the original and asset digests and requires a fresh observation UUID.
The reader captures the exact selected archived PDF twice, refusing changed
URLs, bytes, truncated files, failed responses or incomplete semantic data.

Data-shaped Gemini outcomes use the existing document-extraction API and
rendered originals. Independent authored spans establish source members,
glyphs and citations; model output must reconcile with them before a new
pin is admitted. PDF line grouping can combine a name and its first result,
so qualification enumerates authored name-span prefixes rather than assuming
one member per extracted line. Earlier refused verifier outcomes remain in
the private packet.

Original bytes, extraction schemas, prompts, raw model outcomes, native
references, mutation refusals and exact replay receipts remain private.
Public evidence defaults to `hash_only`; committed tests use bounded
synthetic prose. The selected original is a complete named rendition.
Other historical editions and current AFT routes require separate recovery
and qualification.
