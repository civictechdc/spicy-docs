# CPAC 2023 congressional PDF

`spicy_docs.sources.scorecards.cpac_pdf_2023.CPAC2023Reader` reads the complete
[original 2023 Ratings of Congress PDF](https://dea0d469-c1d7-4068-bddd-0a3895cc096b.usrfiles.com/ugd/dea0d4_244fd8b57e104873853aac1e36a44cd4.pdf).
Its title declares the 118th Congress, first session and 53rd edition. This
historical edition uses the same `cpac` publisher and `cpac:2023` edition identity
as the current and legacy readers' publication family. See `cpac.py` and
`cpac_current.py` for their separately qualified source editions.

## Inputs and checks

The reader needs the exact reviewed private `qualified-pdf-2023.json` asset and
an explicit `retain_observations(document, exact_bytes, stage=...)` callback.
The callback retains the asset privately and returns a fresh canonical UUID4
`observation_id`. Public captures retain metadata and hashes under `hash_only`.
Publisher redistribution rights remain unestablished.

The host must explicitly configure both transport and `ScorecardContext` to
admit the complete source. A 50 MiB byte bound admits this PDF; the module never
raises an acquisition limit itself. It refuses missing observations, a changed
asset, a changed original PDF, incomplete data, HTTP errors and an unstable
full-source reread. These refusals preserve the previously published scope.

Qualification evidence lives privately at:

`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/cpac/`

See `pdf-2023-semantic-qualification.json` for measured source totals and checks,
`pdf-2023-source-review.json` for explicit source findings, and
`pdf-2023-qualified/{captures.json,build-qualification.json,replay-qualification.json}`
for exact reader replay and table validation. The source and reviewed asset
hashes are pinned in the module. Fixtures contain synthetic data only.

## PDF extraction and retained refusals

The native PDF text layer contains invisible earlier material, incorrect
continuation rows and unrelated Senate text. It cannot establish the visible
source facts. The qualification uses shared `extraction.DefaultReader` rendering
and `extraction.gemini.Gemini` with `gemini-3.8-flash`, medium thinking and semantic
outcome schemas. Original renders, page crops, schema inputs, raw responses,
semantic outcomes and failed candidates remain private.

Member identity and ratings use separate whole-page and rating-column outcomes.
Every printed rating agrees between those passes. Direct original-image review
resolves the recorded accented-name disagreements. Result-only outcomes copy
literal roll-number keys and glyphs from bounded original member-row strips;
geometry stays outside the outcome. Every selected glyph agrees an independent
check of the original rendered cell. Failed wider requests and two incorrect
result candidates remain retained; complete corrective member-row halves replace
the affected candidates without editing raw model output.

The production reader runs neither Gemini nor the private glyph checker. It
admits only the exact reviewed asset paired with the exact original source.

## Published meaning

- The three metrics preserve `2023%`, `2022%` and `Life time%`. Prior-year and
  lifetime values are observations published in this edition; the reader does
  not create another edition or invent their item participation.
- Member keys use printed chamber, state and full name. No publisher member ID,
  district or external congressional identifier is invented. The PDF's printed
  population includes members who changed during the year; it is not constrained
  to the membership present on one date.
- Annual roll-call items preserve their printed titles, dates, bill/amendment
  references and attributed CPAC supported/opposed statements. Multiple actions
  on one bill stay separate. Printed references determine the source identity.
- `+`, `-` and `x` remain publisher alignment/absence results. The footer meanings
  are retained; the reader does not translate them into official Yea/Nay votes,
  numerical contributions or member-specific counting rules.
- `N/A` stays in native rating values with a null numerical value. The printed
  eligibility note is retained separately. Weights and a score formula remain
  undisclosed by the qualified source fields; no score reproduction is performed.

The PDF prints `H. R. 734 (Roy Amd.)` for House roll 192 while its prose describes
the underlying bill. House roll 720 prints `H.R. 918` while its prose calls the
action a resolution. Both printed citations remain unchanged, and snapshot
qualification metadata records the conflicts. Senate roll 283 follows this
PDF's own header and description; the current Wix rendition's different roll
identifier is not substituted. Two descriptions omit an action date and retain
null dates. See the private source-review receipt for the checked locations.

The known 2024 PDF contains awards and narrative rather than a complete member
score grid. It does not establish a supported 2024 edition. This reader's scope
is the qualified 2023 PDF; other available editions need their own complete
source qualification.
