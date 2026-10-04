# Common Cause Democracy Scorecards

`common_cause.CommonCausePDFReader` reads an explicitly selected, reviewed
original report. See `common_cause.SPECS` for supported renditions and their
measured complete-grid bounds. The original and revised 2016 reports remain
distinct; the upload path containing `2018` does not change their printed year.
Historical archive custody also remains separate from the original edition.

## Acquisition and completeness

The caller supplies qualified semantic observations and a private retention
callback. The reader uses the shared bounded `ScorecardContext`, confirms the
original Common Cause page still links the selected original report, and checks
the exact PDF URL, header, trailer and reviewed hash. It validates every scoring
column, named member, literal rating and cell against the reviewed source bounds.
A second source read must have the same reviewed bytes before a snapshot can
finish. HTTP errors, challenge pages, missing links, partial observations,
changed PDFs and invalid private retention refuse the whole rendition.

`list_scorecards()` returns only the configured named rendition. It does not
claim a publisher-wide census. Current publisher links that return `404` remain
unresolved routes. Reviewed historical reports retrieved from an archive retain
the original publisher URL, archive retrieval URL and timestamp in methodological
provenance. The publisher's original 2024 release links the report site and the
historical originals. The currently retained report-site HTML includes a
Wayback Machine Downloader demo footer; the reader does not use that page as a
current application or an API.

## Native data

- The publisher's `OVERALL` and `TOTAL` fractions remain literal values, including
  `10/15*`. No percent, numerator-only rating, numeric weight or primary metric
  designation is inferred.
- Each printed column is one scoring item and one member result. Composite
  alternative bills retain every header citation. Different actions involving
  the same bill remain distinct source columns. Prose-only Senate votes remain
  without an invented bill or roll call.
- Sponsorship criteria, vote headings, original issue groups, criterion notes,
  legends, cutoffs, exclusions and score footnotes remain attributable to Common
  Cause. The 2018 Senate net-neutrality criterion explicitly says that voting
  for its resolution counts the same as cosponsoring; that condition is retained
  without creating an official action.
- Names, party codes and original location strings remain source observations.
  Reader keys use their literal chamber/state/district/name context. Line-wrapped
  names are joined; original embedded spaces, punctuation and unusual source
  spellings remain. The source's territorial row and doubled district separator
  remain in its native context, without inventing a district or official ID.
- Check/cross glyphs, `DNV`, `present` and `N/A` are source results. Their presence
  does not supply official votes, member eligibility or calculated contributions.
  The 2016 unlegended green star remains native text code `T` with an explicit
  rendered observation and unknown meaning. The malformed 2020 symbol-font
  cells remain native `✖/A` with an original-image observation and unknown meaning;
  they are not converted to `N/A` or an official action.

The scorecard describes the complete printed cohort. It does not synthesize
members omitted by the publisher or repair published fractions from item counts.
Grid/header facts and methodological conditions are extracted; narrative
introductions and additional explanatory bill prose remain in the privately
retained original, rather than becoming calculated scores or inferred actions.

## Extraction and evidence

Qualification uses existing SpicyDocs `DefaultReader`/`NativeText` observations
and schema-oriented Gemini page outcomes (`gemini-3.8-flash`, medium thinking).
The outcome lists members and their ordered native criterion cells; it does not
replicate visual layout. Every original grid page is compared against independent
native text records. Disagreements are corrected only after inspection of the
original rendered row, with the unmodified model output retained privately.
Both 2016 renditions also have complete page-render comparison evidence; the
changed rating/action row remains distinct.

The host retains original PDFs, rendered pages, raw model outputs, reviewed
observations, corrections, refusals and ordered capture manifests privately.
Public evidence defaults to `hash_only`; unestablished redistribution rights
refuse `full`. Qualified observation pins are private admission facts and do not
become table identifiers. See `tests/test_scorecards_common_cause.py` for bounded
fictional regressions and the campaign qualification receipt for real-source
comparisons and complete-family replay.
