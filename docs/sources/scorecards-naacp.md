# NAACP

`naacp.NAACPReader` reads the original
[115th Congress Final Report Card](https://naacp.org/sites/default/files/documents/115th-Final-Report-Card.pdf)
as the explicitly named `naacp:115-final-ratings-items` rendition. It includes
every original member table, published percent and letter grade, source tenure
note, dated scoring item and explicit preferred position. The member action
grid remains pending qualification and produces no result rows. Completeness
applies to this named rendition; it does not mean the entire scorecard has been
extracted.

The scanned report has no embedded text. Existing DocSpec/SpicyDocs defaults,
AppleVision and pinned Docling OvisOCR2 provide independent observations.
Gemini structured outcomes describe member, rating and item facts. Separate
identity/percent and grade image strips, narrow row groups, original images
and retained independent OCR reconcile the reported ratings. The measured
page bounds and chamber item mappings live in `PAGE_MEMBERS`, `ROLLS` and
`ITEM_PAGES`. Missing records, changed source/observation pins or an invented
action grid refuse an update.

Full-page action outcomes and narrow groups still disagree on tiny triangle
and vacancy symbols; some responses refuse or exhaust their output limit.
The reader retains every candidate and refusal privately and publishes none
of those unresolved cells. Three corrupted model name escapes were corrected
from original images. The report's `Conner Lamb` spelling and the printed
Joseph D. Morelle tenure date remain source observations, even where official
records may differ.

Percent and letter grade remain separate measurements. `I` and `S` exclusions
remain literal; the reader never calculates a grade from a percentage. Missing
percentage cells and missing replacement-member districts stay null. The
source `VICE PRESIDENT MIKE PENCE` row remains present with no absent ratings
invented. Party typography remains a methodology fact; native party text stays
null. Publisher item ordinals distinguish repeated roll numbers in different
years. Explicit Congress, roll and date fields can resolve downstream;
unprinted session values remain null.

Item narratives retain their original source OCR and page locators alongside
semantic observations. The original page image reconciles Docling's misplaced
Leahy position statement and ambiguous `WI` OCR. Original `H.R. 3345` citations,
source heading spellings and source vote-count wording stay unchanged.
Public evidence defaults to `hash_only`; private receipts retain exact source,
observation, reference and full table output hashes. This edition needs no
publisher API, score reproduction or new congressional-data ingestion.
