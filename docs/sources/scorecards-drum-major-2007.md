# Drum Major Institute: original 2007 scorecard

`DrumMajor2007Reader` reads the named original **TheMiddleClass.org 2007
Congressional Scorecard**. The original publisher document is retained through
[its archived original PDF](https://web.archive.org/web/20110726005753id_/http://www.drummajorinstitute.org/pdfs/2007_scorecard_layout_final%20(2).pdf).
The PDF identifies Drum Major Institute for Public Policy. Archive custody and
the original publisher URL remain separate evidence; this reader does not claim
an exhaustive publisher archive or a recovered original landing-page chain.

The caller injects exact private qualified observations and their retention
callback. Acquisition verifies the original URL, PDF boundaries and full source
digest, then checks a separately acquired complete reread. The shared
`require_reviewed_pdf` and `retain_qualified` primitives handle those checks.
Unreviewed source bytes, a changed asset, incomplete shapes, transport failures
and invalid retention identities refuse the whole update.

The source has ten item columns in each chamber, percentage `SCORE` cells and
separate `GRADE` cells. The perfect-score grade `A+`, incomplete status `INC`,
zero percentages and all other literal score/grade strings remain distinct.
`value_number` preserves the explicit numeric spelling of a percentage; it does
not turn a grade into a score. No metric receives an inferred primary flag.
Missed votes, source thresholds and the source's incomplete rule remain original
methodology, without reproducing any member's score.

The printed thumbs-up and thumbs-down symbols compare a member with the
publisher's middle-class position. They remain `👍` and `👎`; the original en
dash remains `–`. The encoded Wingdings `C`/`D`, glyph identifiers and source
coordinates survive beside those displayed symbols. These are publisher
judgments, with no inferred official Yea/Nay, eligibility or contribution.
An extraction backend's failure to return a thumb is not a blank source cell.

Members use stable printed-page/row occurrence keys. Full printed names, parties
and states survive, including the source's independent-party letter. No
Bioguide, district or other official identity is added. Only the explicit source
year is supplied; Congress and session remain unset.

Items keep the original grid order, literal bill/amendment citations, preferred
positions and issue-area labels. Grid, overview and narrative occurrences have
separate source locators; the overview uses a different item order. Repeated
titles, encoded preferred-position case and wrapping survive as source context.
The reader links those original citation occurrences exactly and does not
invent a roll number or a single date from introduction, procedural action and
subsequent disposition prose.

All native source explanations, expert quotations, continuations, event lines,
chamber assessments and other textual context survive in located methodology
records. Source chamber/party aggregate values and grade distributions remain
structured methodology; they are not fabricated member rows. Image-only artwork
stays in the private original evidence. Original malformed text-layer controls
are resolved only by exact paint origin, font, glyph and width evidence; the
unaltered encoded text remains beside its display representation.

Qualification uses shared `DefaultReader`, Gemini structured data outcomes and
a separate Docling/OvisOCR2 observation. Complete raw character enumeration,
original font identity and paint-order visibility establish every member cell.
Enlarged original crops resolve model/native disagreements. Original model
outputs, omissions, failed attempts and review receipts remain private. The
complete named source and fresh-identity production-reader replays must agree
with an independently reconciled source reference before adoption.

Public fixtures contain synthetic paragraphs and member cells. Original source
and model bytes remain under the private campaign receipt boundary; use
`hash_only` evidence unless redistribution rights are separately established.
The original 2005 scorecard has a separate reader and methodology. Other
historical routes, including unsuccessful recovery attempts, remain outstanding
discovery work rather than evidence of publisher retirement.

See [the reader](../../src/spicy_docs/sources/scorecards/drum_major_2007.py),
[focused tests](../../tests/test_scorecards_drum_major_2007.py), and
[source workflows](../source-workflows.md).
