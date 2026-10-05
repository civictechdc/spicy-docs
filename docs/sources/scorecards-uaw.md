# UAW's original Senate voting record

`spicy_docs.sources.scorecards.uaw.UAWReader` reads the named
[2019 Senate source page](https://uaw.org/legislative-scorecards/senate-2019/)
and its explicitly linked [original PDF](https://uaw.org/wp-content/uploads/2023/12/senate-vote-record-2019.pdf).
The [publisher index](https://uaw.org/legislative-scorecards/) establishes
UAW's own source custody. The reader handles this edition explicitly; the
other advertised House and Senate editions require separate qualification.

## Preserve the source's facts

The reviewed six-page PDF contains 100 contexts across 50 printed state
headings, including Georgia's `Vacant` row. It reports 99 bare numeric values
under `Percentage Agreement with UAW Position`, nine numbered items and an
explicit `UAW POSITION` row. These are measurements of the pinned original
PDF, rather than official congressional roster counts. Qualification retains
900 result cells, including the vacancy's nine literal blanks.

The sole numeric column does not explicitly designate a primary metric, so
`is_primary` remains null.

The source defines `+` as a vote for UAW's position, `–` as a vote against,
`X` as absent or not voting, and `I` as not eligible to vote. The reader keeps
those glyphs and blanks separately. It preserves `Lisa Murkowsk` and the
printed state label `NI` for Booker and Menendez. It does not silently repair
publisher spelling. The vacancy remains a source context with a blank score;
it does not acquire a fabricated member identity or numeric rating.

The PDF's short item titles and the website's complete numbered headings and
paragraphs remain separate source observations. This matters for differing
court labels and the PDF's literal `Eastern Districe of Texas`. The target
positions come from the PDF's explicit `NO`/`YES` row. No party, district,
official person ID, roll-call number, Congress, bill identifier, score formula
or item weight is asserted where the selected source does not supply it.

## Acquire and qualify

Supply privately retained `qualified_observations` and a
`retain_observations` callback to `UAWReader`. The shared qualified-observation
helper binds both the original PDF and semantic asset to exact reviewed
hashes and requires a fresh private observation UUID. Complete data-shaped
Gemini page outcomes through the existing extraction API must reconcile with
independently enumerated native source fields before changing those pins.
Original bytes, schemas, prompts, model outcomes and refusal history stay in
the private qualification packet. Public fixtures use bounded synthetic prose.

Acquisition reads the publisher page and PDF twice. It checks the explicit
year, chamber, original PDF link and complete ordered narrative set on both
page reads, and exact reviewed PDF bytes on both file reads. Every qualified
page, source context, score and result column must reconcile. Missing pages,
changed source bytes, failed or empty responses, changed narratives, absent
private retention or incomplete observations refuse the whole scope.

Public evidence defaults to `hash_only`. The reader returns source facts
and locators; it does not republish the original PDF or raw model assets.

## Continue the archive separately

The original index also advertises Senate 2018 and House 2018/2019. The
2018 Senate PDF is a different format with party labels, abbreviated names
and a different result legend; its source qualification remains separate.
The 2018 House attachment route redirects to its original PDF and needs
bounded redirect or Zyte acquisition with the actual final URL preserved.
The recovered 2019 House PDF visibly ends at `WI 02`; complete physical-file
capture does not establish complete national coverage. These findings are
recovery work, not evidence of publisher retirement or zero scorecards.
