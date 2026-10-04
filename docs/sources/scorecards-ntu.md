# National Taxpayers Union scorecards

`spicy_docs.sources.scorecards.ntu` reads the publisher's qualified **2025,
119th Congress, first-session** edition. It combines three original renditions:

- [Rates Congress](https://www.ntu.org/ratecongress) identifies the edition,
  downloadable files, methodology and chamber roll-call counts.
- The complete paginated `/ratecongress/legislator/SearchResult/` catalog
  provides publisher member slugs, full names, party labels, state abbreviations
  and literal chamber labels. Its mobile text also supplies full state names.
- The original `2025-NTURC.pdf` provides scores, grades, asterisks and the
  Senate/House roster scopes. `NTURC2025rollcalls.xlsx` provides literal roll
  numbers, `y`/`n` targets and decimal weights.

## Acquisition and checked source facts

The reader derives the page size and total from `Items ... of ...`, visits every
range, reconciles every page and reaches the final declared row. Repeated
identical catalog occurrences refuse. Historical rows can share a profile URL;
those rows remain separate discovery observations. The selected current-year
publisher slugs must be unique and match the PDF roster one-to-one.

The PDF's semantic outcomes use the shared `DefaultReader` rendering and Gemini
`gemini-3.8-flash` with medium thinking. Outcomes describe names, state, scores,
grades and row asterisks. Page geometry stays in private extraction evidence.
Every extracted roster row was independently checked against the original
native text and state headings. Refused and inaccurate model attempts remain
private diagnostic evidence. Accepted outcomes have no unresolved readings.

The adapter requires exact reviewed PDF and observation hashes. A changed PDF
requires another qualification; it cannot silently reuse old model results.
`NTUReader(qualified_observations, retain_observations)` requires a private
retention callback returning a fresh UUID4 `observation_id`. The reader runs no
model and publishes no source images, model responses or observation hashes.

The shared `workbooks.literal_sheets` reads the entire original XLSX. The NTU
reader checks its worksheet and headers, refuses formulas, partial triples,
unexpected nonblank columns, repeated roll numbers and gaps, and reconciles both
chamber counts to the source index. It preserves exact weights and target
spellings. Distinct House and Senate votes with the same roll number have
different item keys. Bill citations and member item results remain absent.

Before accepting a snapshot, the reader rereads the complete catalog and both
assets, and verifies unchanged selected values and index methodology. Any
failure preserves the prior edition through the shared publication rules.

## Source disagreements

The qualification receipt measures the catalog population, latest-year
partitions, PDF chamber counts, item counts, unavailable scores and chamber
label disagreements. The full retained catalog contains repeated historical
profile links and several unavailable-score spellings; it is not an archive of
complete annual editions.

Some current catalog records retain old House labels after a member moved to
the Senate. `scorecard_members.chamber_text` preserves that published catalog
value. `notes_text` preserves the PDF name, state and chamber separately. Score
and grade metrics use the PDF chamber scope. The exact source rendition link
uses a unique normalized name suffix, full state and identical literal score;
it does not resolve official congressional identities or use fuzzy matching.

Some linked profiles omit their current year. The reader obtains complete
published grades and scores from the official PDF rather than treating missing
profile history as a zero or absent member. Published `N/A` values stay text,
with a NULL numeric value. No grades, scores, ranks or member votes are calculated.

Default public evidence is `hash_only`. Original HTML, PDF, XLSX and model
responses stay in private retention. Redistribution rights remain unestablished.

## Validation and remaining scope

See `tests/test_scorecards_ntu.py` and its synthetic fixture for completeness,
source drift, missing values, stale context, historical link collisions, stable
keys, exact weights, HTTP failures and private observation requirements.

The retained real-source qualification contains an ordered `captures.json`,
`qualified-2025.json`, exact input hashes and parsed table counts. Replay must
consume every capture and retain the observation asset again privately.
Earlier annual editions need their own complete original renditions and
qualification. The catalog's older latest-year partitions do not establish
complete historical snapshots.
