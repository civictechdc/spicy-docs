# CBO cost-estimate letter fixtures

Eight bounded excerpts of the normalized text of real GovInfo `CRPT` bodies,
derived from the bytes the
[CBO routes measurement](../../../docs/research/cbo-cost-estimate-routes-2026-09-20.md)
retained keyless on 2026-09-20 (receipt
`~/Work/corpora/supply-2026-09-02/receipts/cbo-routes-2026-09-20/`). Each file
is `extraction.body_text.rendition_text(rendition="htm")`'s own output, cut to
the regions the rule reads and joined by a column-zero line naming the omitted
character range — column zero because a centered line could otherwise be read
as a heading. These are U.S. government documents in the public domain.

`sources.json` pins, per package: the URL, the retained response's SHA-256 and
byte count, the derivation, the **full** extracted text's character count and
SHA-256, the kept ranges, and the excerpt's own digest — so an excerpt can be
checked against a source it does not contain.
`tests/test_cbo_estimates.py::test_retained_fixture_pins` reads it.

`CRPT-119hrpt758.htm` is one complete retained publisher HTML original,
sha256 `bf716d85bc680819ae654c2cd3f0b4e1d2fd309dab1e0bb28f30b63722d052e6`
(14,202 bytes), from the canonical raw archive. Its `<pre>` body starts prose
numbered paragraphs with four spaces after a single newline. The absence-reason
test reads this HTML through the maintained text derivation and checks the
exact cost paragraph against the following numbered paragraph. It preserves
the full original and source offsets; it does not truncate a reason by length.
Four spaces alone remain a possible continuation in other text renditions.
The original's title and body identify House Report 119-758. This is one
retained source-state example, not a current publisher or whole-Congress claim.

| Fixture | Branch it establishes |
| --- | --- |
| `CRPT-118hrpt53.txt` | Recital present, House style; the span ends at the Director's signature block and the cover names the bill. |
| `CRPT-118hrpt780.txt` | Recital present; the attribution is parenthesised, `(For Phillip L. Swagel, Director, …)`. |
| `CRPT-118hrpt951.txt` | Recital present; GPO wrapped the heading across two centered lines, so a line-at-a-time matcher sees neither half. |
| `CRPT-118srpt298.txt` | Recital present and **no attribution at all** — a summary table rather than a letter — so the span ends at the next heading in the same numbering series (`VI.` to `VII.`). |
| `CRPT-118hrpt18.txt` | No recital, a CBO heading, and the publisher's own reason: the estimate was not available. A heading gate would publish this as an estimate. |
| `CRPT-118hrpt111.txt` | No recital; the reason sits under `C. Cost Estimate Prepared by the Congressional Budget Office`, a heading the routes measurement's five patterns missed. |
| `CRPT-118srpt99.txt` | No recital, and two markers that look like a letter outside the gate: a `Washington, DC, March 1, 2023.` dateline on the committee's own transmittal, and `Director, Congressional Budget Office.` in a witness list. |
| `CRPT-111hrpt385-pt1.txt` | Recital present; a 2009 letter with **no heading above it**: it opens on its centered `U.S. Congress,` / `Congressional Budget Office,` letterhead, closes `(For Douglas W. Elmendorf, Director).`, runs through `Enclosure.` to the estimate's `Estimate approved by:` line, and the committee's `Committee Cost Estimate` heading prints after it. Cut from the live `committee_reports` body (raw object `8db877de…`, retained under `~/Work/corpora/spicyregs/raw/`) on 2026-10-30. |

`live_part_headings.json` holds one excerpt per live `committee_reports` row
of generation `sha256:670476640e83…` with `estimate_heading` set and no letter
span (115 rows), cut the same way from the body whose SHA-256 is the row's
`body_version_id` (104 from the retained HTM bodies, 11 re-fetched from
GovInfo on 2026-10-31 and matched by that digest). Each keeps the recital line,
the first heading block and every located letter, and reads to the same
part heading, rule and letter shapes as the whole body. It proves the
part-level `estimate_heading` survives the move of letter facts to
`committee_report_cbo_letters` (ss-uep5).

Each excerpt reproduces the whole body's finding exactly — same heading rule,
same end rule, same span length, same signatory — which is checked against the
full bodies in
[the build measurement](../../../docs/research/cbo-cost-estimates-build-2026-09-20.md),
not here; for `CRPT-111hrpt385-pt1` in the ss-uep5 receipt, whose cutter
reproduces `CRPT-118hrpt53.txt` byte for byte from its full text. Offline tests establish behavior for these shapes; they establish
nothing about coverage or continuing live availability.
