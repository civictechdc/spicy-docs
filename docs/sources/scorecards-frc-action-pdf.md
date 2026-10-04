# FRC Action named PDF scorecards

`frc_action_pdf.FRCNamedEditionReader` reads the original publisher PDFs
listed in `QUALIFIED_EDITIONS`. One reader accepts a caller-selected,
reviewed edition asset and a private observation writer. See the separate
[current interactive reader](scorecards-frc-action.md) for the public Quorum
rendition.

Acquisition validates the exact original PDF, its trailer, and its reviewed
semantic asset. It checks every named member, ordered item cell, chamber item
population, and physical member page before returning source tables. A second
read must reproduce the original bytes. Empty input, changed originals,
unqualified editions, incomplete grids, and failed private retention refuse
updates.

Qualification uses SpicyDocs' shared `DefaultReader` and Gemini
structured outcomes. The outcome describes members, scores, items, methods,
and exclusions. Dense grids may use bounded row groups or focused rereads.
Independent native-text and rendered-page comparison establishes completeness;
model output alone does not. Keep original source bytes, page images, native
blocks, model requests/responses, settings, correction receipts, and ordered
capture manifests privately. This reader never calls an extraction model.

Scores remain literal bare numbers. No percent suffix, grade, unit, weight, or
universal formula is supplied when the source does not state one. Native
`NA` and `N/A` share `N/A` in value columns, with
the original token retained in notes and private observations. Blank action
cells remain blank; they differ from `NV`, `-`, and a
published `N/A` score. Per-member office-change and speaker marks
remain beside the exact chamber-specific definitions.

The second-session 118th Congress House selection includes sponsorship or
cosponsorship of H.Res. 1043. It has no invented roll call. The introductory
letter's description of the selection as votes survives alongside that actual
item shape. Distinct source actions on the same bill remain separate numbered
items. Every explicit citation occurrence survives; informal amendment numbers
remain source citations for downstream resolution. The 2023 source date typo
`12/5/20223` is preserved.

Names, party, full state headings, and annotations come from the PDF. Districts
and official member IDs remain null when absent. Stable member keys use chamber,
source state and source name under the snapshot's versioned identity rule. The
edition key combines cover Congress/session and the letter's stated calendar
year; `publisher_edition_key` remains null because that key is reader
derived.

Historical layout changes need a separately qualified asset and declared source
counts before admission. The publisher's archived originals remain discovery
leads until their own complete grids and methods qualify. Default public
evidence is `hash_only`; source bodies and model responses stay
private. Qualification does not establish redistribution rights.
