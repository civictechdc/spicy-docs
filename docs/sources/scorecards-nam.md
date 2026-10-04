# National Association of Manufacturers Voting Record

`NAMPDFReader` reads reviewed named editions of the National Association of
Manufacturers (NAM) federal Voting Record. See
[`nam.py`](../../src/spicy_docs/sources/scorecards/nam.py) for the admitted edition
and exact original and observation pins.

The admitted `nam:113-2014` rendition is the publisher's **113TH CONGRESS** PDF,
published **October 2014**, recovered from the Internet Archive's capture of
[the original NAM location](https://web.archive.org/web/20141217094550id_/http://www.nam.org:80/Advocacy/Key-Manufacturing-Votes/113th-Congress/NAM-Voting-Record-for-the-113th-Congress/).
Its period remains the printed `113th Congress (2013–2014)`. The publication
date does not establish a final full-Congress record.

## What the reader preserves

The complete original House and Senate grids define the accepted scope. They
print percentage and award columns, numbered Key Manufacturing Votes,
publisher Y/N positions, and literal member result symbols. The two chambers
retain separate metrics, items and legends. Item descriptions also retain
their prose `Yes.` or `No.` positions, vote dates and roll numbers; the grid's
`Y` or `N` is a separate literal participation value. Weights remain NULL.

`scorecard_member_item_results.result_text` retains `+`, `-`, `?`, `x`, `P` and
the House `S` exactly. These symbols express the publisher's judgment; they
are not converted to official congressional votes. The Senate's `**` cells
retain the publisher's Harry Reid procedural explanation: he opposed the
publisher's position while voting no to preserve a procedural right. Those
cells are not translated into agreement or a guessed official action.

Printed `Vacant` seat rows remain attributable source contexts. Their blank
percentage, award and action cells remain NULL. Every printed action cell,
including each blank Vacant cell, has a result row with `result_text=NULL`
and no invented action, eligibility or reason. A blank award cell does not
become an inferred tier; the secondary `Award` metric preserves only the
printed bullet `•` or NULL. A source percentage such as `96%` retains its
literal display and its unambiguous numeric component. Scores are never
reproduced from the item grid.

Each formal bill, amendment and public-law citation occurrence survives in
`references_json`. Public laws are separate `public_law` references, not bill
identifiers. A named amendment without a numeric citation stays in its full
source paragraph; it does not acquire an invented amendment ID. Party, state,
district, name annotations and publisher footnotes remain source fields.
Member and item links belong downstream in SpicyRegs.

## Acquisition, extraction and checks

The caller supplies the pinned private observation asset and a
`retain_observations` callback returning an opaque UUID. The reader validates
the exact archived PDF bytes, observation hash, source identity, complete
chamber and page populations, numbered item membership, target positions,
legends, glyph vocabulary and vacant-seat blanks. An identical original PDF
reread closes the snapshot. An HTTP failure, changed source, missing field,
unknown symbol or partial observation asset refuses the complete scope.

Private qualification uses SpicyDocs' shared `DocumentExtractor(NativeText())`
for an independent original text baseline and `DefaultReader` for unchanged
source images. Gemini 3.8 Flash with medium thinking returns semantic member
and item facts from a data-shaped schema. Dense-page attempts and refused
outputs remain retained. Bounded full-width groups and individual original
row crops resolved shifted symbols; every accepted score and action cell
then agreed with the independent source baseline. Every word in each item
paragraph was checked against original source text. Native source citation
occurrences correct the model's omitted or misclassified public-law labels.

Ordered retained inputs replay through
`spicy_regs.scorecards.replay.RetainedScorecardSequence`; the resulting tables
must match the pinned source reference using `check_reference`. Synthetic
tests in [`test_scorecards_nam.py`](../../tests/test_scorecards_nam.py) exercise
snapshot refusal, stable identifiers, literal blanks and procedural markers,
target spellings, citation types, source drift and private retention failures.

The campaign's raw PDFs, extraction attempts, original comparisons, replay
manifest and frozen handoff remain outside the repository under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/nam/`.
The original-comparison qualification states measured source and parsed
counts. Public evidence defaults to `hash_only`; full source redistribution
is refused because rights have not been established.

## Historical and current discovery boundaries

The separate original 110th Congress PDF was recovered but has not passed
the named-edition qualification. Current `nam.org/votingrecord` acquisition
returned 404. A congressional cross-link exposed the former 115th Congress
House vote-list URL, whose live and exact archive recovery did not provide
a complete member scorecard. These observations remain recovery work, not
retirement evidence and not empty accepted editions. Historical source
captures are additive; the reader does not delete an edition when its former
landing page disappears.
