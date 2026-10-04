# NFIB named federal PDF editions

`sources.scorecards.nfib_pdf.NFIBPDFReader` reads reviewed semantic facts for an
explicit publisher PDF edition. The
[119th pre-election report](https://www.nfib.com/wp-content/uploads/2026/09/HCV-119-Pre-Election-Digital.pdf)
and
[118th final report](https://www.nfib.com/wp-content/uploads/2025/06/HCV-118-Final-Report-Half-Letter-.pdf)
remain separate scorecards from the live Quorum sheets in `nfib.py`.

The reader accepts a private `qualified_observations` byte asset and a host-owned
`retain_observations` callback. The asset identifies `119-pre-election` or
`118-final`. Its source hash and reviewed asset hash must match the named edition
pins before any rows can publish. The callback retains that exact asset privately
and returns a fresh opaque observation identifier. Production acquisition does
not run a model.

| Named edition | Printed period | Source data |
| --- | --- | --- |
| `119-pre-election` | January 3, 2025, to August 30, 2026 | Current and prior member percentages, House and Senate key-vote descriptions, award and membership formatting; no individual action grid |
| `118-final` | January 3, 2023 to January 3, 2025 | Current and prior member percentages, key-vote descriptions and full individual action glyphs; Senate includes a nomination cloture motion |

The source-defined population includes former and replacement members. Completeness
uses every printed row on each qualified member-grid page. It does not impose an
official current roster size. Each acquisition reads and rereads the original PDF,
requires the same reviewed source hash, checks every page and chamber population,
checks the complete publisher item ordinal sequence, and validates all rating and
available action cells. A changed, missing, incomplete or unqualified source
refuses the update and preserves the previous scope.

Qualification renders original pages through the shared extraction reader and uses
Gemini's structured outcomes for member facts, item descriptions and front matter.
The outcome schema describes source data fields. Independent original text and
non-whitespace font/color spans check every member cell, footnote and formatting
annotation. Continued state headings retain their original preceding-page context.
Discrepant rows require a fresh complete original row crop and page observation.
Original encoded text establishes the dash character and paragraph text; line-wrap
whitespace is normalized. Retained first-pass responses and reconciliation receipts
show these corrections rather than hiding them.

The tables retain these source distinctions:

- Names stay abbreviated as printed. Party, publisher member identifiers and
  external identifiers remain absent when the PDF omits them. No live-sheet identity
  joins occur in SpicyDocs.
- House districts retain `AL` and printed numbers. Senate's printed first-column
  `1` or `2` is an ordinal, retained in member notes; Senate district stays `NULL`.
- Current and prior percentages use separate chamber metrics. Literal values stay
  unadorned as printed: `100`, `N/A`, `-`, or values such as `12#`. Exact decimal
  values receive `value_number`; footnoted and nonnumeric values do not undergo
  invented conversion. The metric supplies the source `%` unit.
- Member footnotes, green-name Guardian award designation and bold-name NFIB
  membership designation remain explicit member notes. Award status comes from
  formatting, not a calculated threshold. Prior-score `#` denotes a prior House
  percentage according to the publisher's legend.
- Final-report `Y`, `N`, `?`, `S` and `I` remain publisher glyphs with their
  chamber-specific legend meanings. Official actions and contribution numbers stay
  `NULL`. The pre-election edition has no invented individual action rows.
- Key-vote numbers are publisher ordinals, including pre-election zero padding.
  They never become congressional roll numbers. Bill and amendment citations stay
  literal references; the nomination retains its source description without an
  invented bill. Repeated actions on one bill remain separate items.
- Methodologies retain both chamber legends, report front matter, item descriptions,
  explicit support/opposition and survey basis. Weights and counts-toward flags stay
  `NULL` where unstated. Dates in the source descriptions can be enactment dates;
  they do not establish an official vote date.

Public evidence defaults to `hash_only`; PDF bytes, rendered pages, model responses
and reviewed assets remain private. Dedicated synthetic fixtures exercise literal
values, historical context, glyph coverage, exact identities, source drift, failures
and admission checks. Original-source qualification and exact retained replay provide
the production evidence.

An older interim PDF route returned a truncated byte body during discovery. That
capture is a refused source read, not an empty edition or a retired publisher. Other
NFIB archives require their own named-edition qualification before publication.
