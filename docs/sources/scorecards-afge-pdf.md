# AFGE annual congressional voting records

`AFGEPDFReader` reads explicitly qualified annual editions from AFGE's
[original voting-record archive](https://www.afge.org/take-action/afge-on-capitol-hill/issue-papers--voting-records/).
See `QUALIFIED_EDITIONS` in `afge_pdf.py` for the supported original URLs,
source hashes, periods and complete source populations. Other available annual
PDFs and legacy HTML renditions retain separate qualification actions in the
private campaign inventory.

Each named edition requires its exact reviewed observation bytes and an injected
private retention callback. Shared `ScorecardContext` acquisition captures the
original PDF, verifies its complete reviewed hash, retains the semantic facts and
rereads the original before accepting an update. A changed body, missing row or
cell, altered period or legend, incomplete page count, or failed retention refuses
the whole edition. Public evidence defaults to `hash_only`.

## Literal source fields

Annual scores remain the bare integer strings printed in the grid. The printed
`AFGE Score (%)` header supplies the metric unit; the reader does not append a
percentage sign or reproduce a numerical score formula. The annual source legend
provides the meanings of `R`, `W`, `?` and `I`. These are publisher alignment and
status observations; the reader leaves official member actions, eligibility,
numeric weights and contribution fields unassigned.

The source-defined member population includes any printed former members and
replacements. Member keys include chamber, physical page and row context, then
the literal state, district and name. Printed `AL` and leading-zero districts
survive. End-note annotations retain their source definitions without inferring
the number of excluded votes or a score adjustment.

The source introduction supplies the edition year, Congress and session. The
full literal period remains in edition observations. Roll-call references use
the numeric Congress and session extracted from the explicitly stated ordinal
Congress and session, never from an item date. Numbered source items remain
distinct even when they cite the same bill.

All native bill and amendment citation occurrences survive with source locators.
Conflicting citations are not silently repaired. In the qualified 2015 original,
the retirement item cites both `H.R. 2146` and `H.R. 4126`; another item cites both
`H.R. 3762` and `H.R. 3742`; the Senate source prints `S.Con.Res.665` alongside
`S.Con.Res. 11`. The reader preserves the source text and declines to select a
single bill when its literal observations disagree. Descriptive amendment names
do not gain invented official amendment IDs.

## Qualification

Private receipts live under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/afge/`.
See `2015-qualification/qualification.json`, `source-reconciliation.json` and
`shared-replay.json` for measured counts, exact input pins and replay results.
Every member row, published score and ordered action cell is independently
compared with the original native PDF content; all numbered item descriptions
are similarly enumerated from the original pages.

Shared `DefaultReader` retains native content and original page renderings.
Data-shaped Gemini `3.8-flash` medium outcomes retain member, item and edition
observations. Shared Docling defaults and OvisOCR2 supply separate candidate
observations from representative chamber grids. Original model responses,
initial refusal receipts, schemas, prompts and settings remain unchanged.
Geometry-backed reviews record corrected model cells beside their original
candidates. Native source citation spacing and the model's differing candidate
spacing remain visible in the private facts.

Run the focused checks with
`uv run --frozen pytest tests/test_scorecards_afge_pdf.py`.
