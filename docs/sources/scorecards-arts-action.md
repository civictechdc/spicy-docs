# Arts Action Fund federal report cards

`arts_action.py` reads the complete original 2026 Congressional Arts Report
Card published by Americans for the Arts Action Fund. `ArtsAction2026Reader`
requires an injected private asset of reviewed source facts and a private
observation writer. It checks the original PDF and asset hashes, member and
indicator populations, page coverage, all action cells, published positive
rating totals and an identical original-PDF reread. A changed source requires
new extraction and qualification before publication.

Qualification uses SpicyDocs `DefaultReader` page renders and native source
observations with Gemini structured outcomes. The outcome describes members,
published tiers, numbered indicators and leadership designations. It does not
recreate the visual table. Every member and action cell reconciles independent
original observations. Rendered rating icons establish single and double
thumbs-up tiers; complete corrective row and header crops resolve discrepancies.
The private receipts retain original inputs, schemas, full responses and
disagreements. Production acquisition consumes the reviewed asset without
running a model.

The source's `Arts Grades` measurement uses thumbs-up pictograms. The reader
preserves the publisher's own `single thumbs up` and `double thumbs up` labels,
literal `N/A`, and blank cells as null. It assigns no numeric score. The
numbered cell glyphs retain their printed meanings: pro-arts position, opposing
or no action, not voting, and not in office or abstaining because of a leadership
or Appropriations Committee position. These are publisher observations rather
than official vote records.

House and Senate metrics retain separate methodologies. Indicators include
roll calls, unanimous consent, bill cosponsorship, caucus membership, letter
signatures and leadership credit. The House source also credits the previous
report and grades freshmen on a different scale. Leadership designation lists
and the Senate committee-action designation remain attributed methodology
facts; undisclosed weights and numeric contributions remain null. The source's
older House roll call keeps its explicit 118th Congress identifier. Other
indicators retain dates and bill citations without an invented Congress or roll
number. Notes, party, state, district and Appropriations asterisks stay with the
source member identities.

The original `ReportCard` index links historical editions. Discovery captures
and downloaded original PDFs are additive private inputs, pending their own
complete extraction and comparison. The current reader does not claim that
those editions are supported. Missing assets and transport refusals remain
separate from publisher retirement. Synthetic fixtures exercise source drift,
incomplete populations, unsupported symbols, mixed item identities, tiers,
blank values and private-evidence handling.

Use the existing bounded HTTP transport, with Zyte for blocked publisher
routes, and public `hash_only` evidence. Publisher PDF bytes, extraction
renderings and model responses remain private. Preserve the publisher's rights
notice with qualification rather than treating its publication as permission
to redistribute the PDF.
