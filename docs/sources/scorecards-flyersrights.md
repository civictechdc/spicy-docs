# FlyersRights 2016 congressional report cards

`FlyersRightsReader` reads three separately named original renditions: the
2016 HTML report card, House workbook and Senate workbook. The exact archived
URLs and source hashes are in
[`flyersrights.py`](../../src/spicy_docs/sources/scorecards/flyersrights.py).
The original announcement, application links, workbook titles and methodology
identify FlyersRights as the publisher.

The source describes activity **over the past eight years**. Its 2016 label
does not establish a single-congress scoring period. The reader leaves
Congress and session unset and preserves the retrospective wording.

## Source fields and completeness

The reviewed HTML has 535 member occurrences, including the source's House
cohort and Senate cohort. The separately published workbooks have 435 House
and 100 Senate occurrences. These are measured bounds of these originals,
supported by the announcement, complete table and workbook member ranges;
they are not reconstructed official rosters.

Each printed component, total and grade is a distinct metric. Literal headings,
committee labels, names, party, state/district and values survive. The native
HTML spelling `n/a` becomes `N/A` in rating columns, with its original spelling
retained in source notes. Blank committee cells remain empty strings.

Workbooks preserve cached lexical values, formula text, formula-node presence
and every formula attribute, including empty shared-formula followers. The
shared `workbooks` reader acquires syntax only; it does not evaluate formulas.
Mapped member cells appear in rating columns once. Auxiliary title, header,
summary and unmapped cells remain separate source context.

The published renditions disagree on some totals and a literal member-name
spelling. The methodology also conflicts with a published grade and some
component values. Each rendition keeps its own values; the reader does not
choose a corrected score, reproduce the formula or infer underlying bills,
roll calls, staff meetings or sponsorship evidence.

## Acquisition and retained observations

Construct `FlyersRightsReader(qualified_methodology=..., retain_observations=...)`
with the pinned private methodology asset and existing retention callback. The
asset contains all four original PDF pages, independently checked against
native text and rendered pages. It is a qualified input, not a model call
during ingestion.

The reader uses existing bounded acquisition, source capture, reviewed-PDF
guards and complete-bundle validation. It verifies the named original hashes,
publisher links, complete member ranges and terminal source structure, then
rereads the selected rendition. Missing inputs, changed layouts, failures and
incomplete sources refuse the entire update. Evidence defaults to `hash_only`;
original bytes and private observations are not automatically republished.

Other editions and underlying scoring evidence remain unknown. Source-reader
qualification, package adoption and data publication are separate steps.
