# Boilermakers Reporter scorecards

`BoilermakersPDFReader` reads reviewed federal scorecards in the International
Brotherhood of Boilermakers' original
[Reporter archive](https://boilermakers.org/news/reporter/archives).
The reader accepts a named edition, pinned semantic observations and a private
retention callback. It fetches each required original PDF, checks its digest and
PDF trailer, emits source records, and rereads every required original before
accepting the snapshot.

## Named original renditions

See `SPECS` in
[`boilermakers.py`](../../src/spicy_docs/sources/scorecards/boilermakers.py)
for exact original URLs, measured source populations, page bounds and pins.

| Reader edition | Original issue | Source scoring period | Measurements |
| --- | --- | --- | --- |
| `1997-jan-aug-corrected` | Volume 37, Number 2; correction in Volume 37, Number 3 | `Jan - Aug 1997` | Annual and lifetime |
| `1998-jan-sep` | Volume 37, Number 5 | `Jan. - Sep. 1998` | Annual and lifetime |
| `1999` | Volume 39, Number 2 | `Jan-Dec 1999` | Annual and lifetime |
| `2001` | Volume 41, Number 1 | `Jan-Dec 2001` | Annual only |

The newsletter publication date differs from the scoring period. The 2001 PDF
contains page spreads: physical pages identify the retained input, while the
printed page numbers identify the newsletter. Congress and session remain NULL
because these scorecard sections do not disclose them. Source years do not
become invented Congress identifiers.

The 1997 legend says January through August, while its disclosed key-vote dates
extend through November. Both source statements survive. The reader does not
repair the period or recalculate the score.

## Source population and literal fields

Completeness means every printed source row and cell, including the publisher's
disclosed correction. It does not establish an official congressional roster.
The 1997 main issue omits New York district 4 and North Carolina district 3; the
following issue explicitly supplies their ratings and action cells. The reader
requires both originals and attributes those rows to the correction PDF.
Maryland district 4 and Missouri district 7 remain absent from the observed
printed rendition and correction. Their absence is recorded in the snapshot;
no member row is invented.

The reader preserves surnames, truncated names, malformed district ordinals,
percent signs, actual dashes, and all comparison glyphs. It assigns no official
member identifiers. Stable source member keys use the printed chamber, state,
district and name. Every action cell has a row, including an explicit blank as
NULL. `NA` uses the user-requested spelling `N/A` in rating columns; its literal
source spelling remains in private observations and member notes.

Party decoding follows each edition's own printed font legend. The 1997 main
House table uses regular type for every surname and supplies no House party
code, so its parties remain NULL. The correction's explicit `D` and `R` remain
literal. The 1998 legend uses bold for Republicans, Roman type for Democrats,
and House uppercase for independents. Its uppercase `THOMAS` remains attributable
to that source presentation. The 2001 source uses small caps for independents.
No external party crosswalk corrects the publisher.

The original 1998 encoded text includes final periods on several `Jr` names
that are absent from the rendered glyph layer. Original high-resolution crops
establish the visible spellings. Member notes separately preserve the encoded
name and source font; the two source layers remain inspectable.

## Items and methodology

Each chamber's numbered item remains distinct. Repeated votes on a bill,
amendments, motions to table, cloture and other procedural actions keep their
individual publisher identities. Exact printed bill variants and amendment
numbers survive in `references_json`. Vote numbers appear only in the edition
that prints them. Missing citations stay NULL instead of inheriting a neighboring
item's bill.

Preferred positions retain the publisher's literal phrase or sentence. The
reader does not convert a policy statement into an invented official action.
Comparison glyphs stay in `result_text`; official actions, weights, eligibility,
contributions and score-reproduction formulas remain undisclosed.

The 1998 pages supply no comparison-symbol legend, so their glyph meanings
remain NULL. Other editions disclose their own legends; extra `V`, `S` and `P`
glyphs remain unmapped where their meanings are unstated. House and Senate
lifetime descriptions retain their different source wording. The reader does
not designate a primary metric without a publisher designation.

## Qualification and recovery

Campaign inputs and receipts live outside the repository under
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-expansion-20261004/boilermakers/`.
See `original-comparison-qualification.json`, `original-reread-receipt.json`,
the named retained-scope directories and `frozen-handoff.json`.

The campaign retains complete original PDFs, all native text and font
observations, shared renderer inputs, data-shaped Gemini 3.8 Flash medium
outcomes, narrowly cropped corrective outcomes, failed attempts and independent
original comparisons. Every admitted rating and action cell reconciles the
original input. All named PDFs reread byte-identically. Each named scope then
consumes its full ordered capture manifest and reproduces the retained table
reference through the shared replay reader.

The archive survey retains publisher index pages and every advertised Reporter
PDF, with complete native page streams and source-shape profiles. Native text
discovery does not rule out undiscovered image-only scorecards. The current
Reporter and LEAP page did not expose another own federal scorecard in the
observed inputs. An original watch-list article quotes selected 2005 ratings;
it does not supply the complete original 2005 scorecard. These remain discovery
boundaries, with no publisher retirement claim.

A changed original or observation pin, missing correction, HTTP refusal,
unfinished reread, omitted row or cell, duplicate identity, unsupported glyph,
uncertain extraction, or unavailable private retention refuses the update.
The caller preserves prior rows. The reader does not run a model at ingestion
time or publish private extraction bytes. Redistribution rights are unverified;
public evidence uses `hash_only` or `metadata_only`, and `full` refuses.

Focused checks use synthetic fixtures and exercise these source boundaries:

```sh
uv run --frozen pytest tests/test_scorecards_boilermakers.py
uv run --frozen ruff check src/spicy_docs/sources/scorecards/boilermakers.py tests/test_scorecards_boilermakers.py
```
