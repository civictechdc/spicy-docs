# SACE Action Fund regional scorecards

`SACEPDFReader` reads the Southern Alliance for Clean Energy Action Fund's
original federal PDFs advertised on its
[resource index](https://www.cleanenergyactionfund.org/news-resources/).
It accepts one named edition, pinned reviewed observations and a private
retention callback. Acquisition verifies the original PDF and observation
digests, emits source records, and rereads the original before accepting the
snapshot. See `SPECS` in
[`sace_action.py`](../../src/spicy_docs/sources/scorecards/sace_action.py)
for exact URLs, page bounds, source populations and pins.

The available original renditions are `2007`, `2008`, `2009-2010`, `2011` and
`2012`. The publisher prints the Congress and, where applicable, session.
The two-year edition keeps its literal period and has no invented single year
or session. Storage paths do not establish publication dates.

## Regional source scope

The printed tables cover Florida, Georgia, North Carolina, South Carolina and
Tennessee. Completeness means every printed member, rating and action cell in
that regional rendition, including replacement and tenure rows. It does not
establish a national congressional roster. Chamber-specific metrics retain
their printed key-vote headers. No metric becomes primary without a publisher
designation.

Names, initials, hyphens, party codes, source district labels and footnote
markers remain literal. The reader supplies no official member identifier or
party correction. `NA` uses the user-requested spelling `N/A` in native rating
columns; member notes and private observations retain its original spelling.
Marked percentages such as `75%*` and `100%1` remain text rather than becoming
an invented numeric conversion.

Every printed action cell has a row. A literal blank is NULL. Visible check and
cross glyphs, `no vote`, marked values and tenure dashes remain distinct.
Rendered original pages establish the visible meanings of encoded Wingdings
characters. A glyph receives a meaning only when the edition's legend states
that exact glyph. The two-year edition prints three-character tenure dashes
against a four-character legend; that source difference remains visible.

## Items, grouping and source differences

The two-year House table says five key votes but has four scored columns. Its
`Votes #3 & #4` column refers to one H.R. 2454 roll call, 477. The original
continuation explicitly says it double counts that vote. The reader retains
one scored item, one roll-call reference and one result per member, along with
the publisher's double-counting statement. Numerical weights stay NULL because
the source does not explicitly state a numerical metric-participation weight.

The 2008 Senate narrative groups `Votes #5 & #6`, while the table supplies two
separate columns and the narrative names two different roll calls. Both scored
items and results survive with the shared publisher label and their separate
native action references. The 2011 Senate repeats `Vote #2` in the table and
numbers the corresponding narratives differently. Stable internal occurrence
keys retain every column without repairing the publisher's labels.

All exact bill, amendment and roll-call occurrences remain in
`references_json`, including contextual follow-up actions and conflicting
printed bill numbers. A contextual reference does not become an extra scored
item. Preferred positions retain the source's short literal statements.
Source footnotes preserve cosponsorship credit and replacement explanations;
the reader invents no extra action grid or eligibility rule. Complete narrative
paragraphs remain private extraction evidence. Public item methodology retains
source facts, labels and the weighting statement.

Comparison glyphs remain publisher observations. Official actions, computed
contributions, eligibility, scores and score-reproduction formulas remain
undisclosed. SpicyRegs may resolve the literal identities downstream.

## Qualification and recovery

Campaign originals and receipts live outside the repository under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/sace_action/`.
See `original-comparison-qualification.json`, `original-reread-receipt.json`,
the named retained-scope directories and `frozen-handoff.json`.

The campaign retains complete PDFs, native page and table observations, shared
renderer inputs, data-shaped Gemini 3.8 Flash medium outcomes and narrow
corrective name crops. Failed recognition attempts remain inspectable. Every
member field, rating and cell reconciles against the independent original
table observations. Item references, period and methodology reconcile against
the original paragraphs. Original rereads agree byte-for-byte. Each admitted
scope consumes its ordered capture manifest and reproduces its table reference
through the shared retained replay reader.

A changed original or observation pin, HTTP refusal, incomplete reread,
missing row or cell, duplicate identity, unsupported glyph, uncertain
recognition or failed private retention refuses the update. The caller retains
prior rows. The reader runs no model at ingestion time. Redistribution rights
are unverified: public evidence supports `hash_only` or `metadata_only`, while
`full` refuses. The observed historical index does not establish retirement
or the absence of other undiscovered scorecards.

```sh
uv run --frozen pytest tests/test_scorecards_sace_action.py
uv run --frozen ruff check src/spicy_docs/sources/scorecards/sace_action.py tests/test_scorecards_sace_action.py
```
