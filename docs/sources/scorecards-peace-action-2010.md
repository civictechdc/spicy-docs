# Peace Action joint 2010 voting record

`spicy_docs.sources.scorecards.peace_action_2010.PeaceAction2010Reader` reads the
original publisher-hosted [2010 Congressional Voting Record](https://www.peaceaction.org/wp-content/uploads/2017/05/2010vr.pdf).
The PDF identifies the 111th Congress and joint Peace Action / Peace Action West
publication. Its edition is `peace_action:2010-joint-pdf`, separate from the
current WordPress API renditions and other historical reports.

The reader requires the reviewed source hash, privately retained semantic
observations, and a fresh private observation receipt. Complete original PDF
rereads must match. It checks every qualified page's member count, unique native
identity, chamber-specific item ordinals and roll numbers, full result grid and
methodology sections. An incomplete grid, changed source, changed private asset,
missing retention, or unreviewed result token refuses the edition.

The source supplies chamber-specific `TOTAL` percentages, explicitly numbered
roll-call descriptions, narratives and outcomes, publisher preferred symbols,
and member result symbols. `globe` and `radiation` name the original printed
symbols for votes with and against the joint publishers; member notes retain the
literal embedded `Q`/`j` font encodings. `NV`, `P`, `*`, and `S` stay distinct.
The original legends explain missed votes, present votes, members not serving
at the time, and the Speaker. The reader retains those exclusions without
converting symbols to official actions or recalculating percentages.

Congress and roll digits come from explicit source statements. The complete
original `RC #` or `Roll call #` citation survives beside the digit token.
A named act remains source prose rather than an invented bill number. No session
or item date is inferred from the report year. Printed district punctuation,
such as `10.`, remains literal. Names and narrative line breaks receive only
whitespace normalization; original member labels and item headers remain
available beside those fields.

The retained semantic extraction used the shared SpicyDocs document extractor,
PDF defaults and Gemini's structured outcome with medium thinking. Every
member/name/percent and result glyph was independently enumerated from original
text/font spans; item paragraphs and outcomes were compared to the original
text, and candidate glyph differences were checked on original page images.
An early candidate omitted the Speaker `S` token from its schema and documented
substitution to `NV`; that candidate remains retained and the affected page was
extracted again with the source token admitted. Qualification follows the
original symbols, with all candidate differences and corrections retained.

The private campaign corpus `scorecards-expansion-20261004/peace_action/` contains
source/reread captures, extraction observations and receipts, independent native
references, reconciliation and ordered production-reader replay. Public evidence
defaults to `hash_only`; redistribution rights remain unreviewed. Older
publisher links with retained transport failures remain pending rather than
being treated as missing scorecards or a retired publisher.

```sh
uv run --frozen pytest tests/test_scorecards_peace_action_2010.py
uv run --frozen ruff check src/spicy_docs/sources/scorecards/peace_action_2010.py tests/test_scorecards_peace_action_2010.py
```
