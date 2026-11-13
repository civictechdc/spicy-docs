# Read CourtListener opinion bodies as Markdown

Converter 003 preserves exact emphasis spans using inline `<em>` or `<strong>`
when Markdown delimiter flanking cannot represent them, such as
`<em>“</em>word`. It neither widens the emphasized text nor adds visible
characters. These tags are supported by [GFM raw HTML](https://github.github.com/gfm/#raw-html).
Consumers must interpret them as formatting; the fidelity checker measures
rendered emphasis, including both Markdown and inline HTML forms. Retained
converter-002 results keep their original identity.

Converter 002 replaces an unresolved citation's empty `cite:` destination with
an explicit CourtListener text-search URL when the native citation supplies
neither an opinion ID nor a `/c/` lookup path. The citation text and occurrence
remain; the search link does not claim a resolved opinion. Retained converter-001
outputs keep their original identity and measurements.

Search consumers must parse the declared GFM-plus-footnotes dialect, then fold
line-break whitespace for phrase matching. Searching the raw Markdown can miss
phrases split by hard breaks or inline formatting. The SpicyRegs `query_sql`
consumer provides `court_opinion_search_text(markdown)` for this purpose without
changing the stored Markdown or constructing another full-corpus index. See
the [consumer example](../../../spicy-regs/docs/court-opinion-text-search.md).

`spicy_docs.sources.courtlistener.opinion_markdown` turns one opinion record of a
retained CourtListener `opinions` export into Markdown with its citations as
inline links. It needs the `courtlistener-local` extra (lxml).

```python
from spicy_docs.sources.courtlistener.opinion_markdown import converter_identity, select_source

text = select_source(row)  # row: the record's html_with_citations, html and plain_text
text.markdown, text.text_source, text.cites
converter_identity()  # version, code digest, lxml and libxml2 versions: keep them with the text
```

## What a reader gets

| Property | Rule |
| --- | --- |
| Dialect | GFM plus footnotes (owner, 2026-10-31): CommonMark, GFM pipe tables (the one GFM extension written) and reference-style footnotes (`[^1]` and `[^1]: body`), as marko reads it with `extensions=["footnote", "gfm"]`. |
| Citations | `<span class="citation" data-id="N">` becomes `[text](opinion:N)`; a span without a numeric `data-id` becomes `[text](cite:<path>)` with its `/c/` lookup path, or an explicit CourtListener text-search URL when no path exists. The search URL asserts no matched opinion. |
| Source order | `html_with_citations`, else `html`, else `plain_text` (escaped as text), else `text_source` `none` with empty Markdown. Whitespace-only counts as empty. |
| Escapes | A backtick is written `&#96;`; a line start CommonMark reads as a list, heading, quote, rule or table marker is backslash-escaped. |
| Layout | Preformatted text (a `<pre>` body, a fifth of the export, or the `plain_text` fallback) keeps its lines and indentation: each line ends in a hard break (`\`), its first indenting space is written `&#32;` so a reader keeps the rest, and page feeds are dropped. It is not fenced, so its citation links stay links. Flowing HTML text joins its lines. |
| Emphasis | Standard spans use `*`/`**`. When CommonMark flanking cannot encode an exact span (`<em>A.</em>2d`, punctuation against a letter or digit), GFM inline `<em>`/`<strong>` preserves it without widening the span or adding visible characters. Citation labels keep the same visible text. |
| Footnotes | A body some marker points at (`href="#x"`, `anchoridref`, a Harvard `<footnotemark>` label) becomes `[^label]: body` at the end. A body nothing points at (an editor's note, a `Notes:` caption, a note marked by a bare `*`) stays in place as text, since a GFM reader drops a definition nothing references; a mark whose target the rendering lacks stays as its text. |
| Dropped | Images, scripts, styles and the document head. |
| Refusals | `OpinionMarkdownError` for a rendering lxml cannot parse or one nested too deep for the walk; never empty text. |
| Determinism | Same input bytes, version and lxml/libxml2 build give the same bytes, in any process. |

## Read the result correctly

- **Declare the dialect.** A plain CommonMark reader takes a footnote definition
  for a link reference definition and loses citation links inside it: on the
  2026-10-30 measurement markdown-it's CommonMark preset found 360,840 citation
  pairs where marko found 362,517.
- **`cites` offsets** point at the first character of each link's text (the one
  after `[`), in document order, with the cited opinion id or None.
- **The fallback rows are rare.** In the full 2026-06-30 export, 9,355 records
  fall back to `html`, 7,976 to `plain_text`, and 554 have no text; in its first
  100,000 records, 37, 175 and 7.
- **`OPINION_MARKDOWN_VERSION`** moves when the Markdown an opinion converts to
  can change; `tests/test_opinion_markdown.py` pins it with the module's code
  digest.

## Measured

`scripts/measure_opinion_markdown.py` reads a seeded sample of an export's head,
stratified by the rendering each text was made from, and writes element survival
(lxml count of the source against marko's count of the Markdown), citation
occurrences per opinion as (cited id, text) multisets against the HTML citation
spans with every unequal opinion listed, distinct pairs, the markdown-it gap, line
and indentation survival of preformatted text, and determinism across processes.
It checks the owner's 2026-10-31 thresholds and exits 1 when one fails: no anchor,
heading, blockquote or paragraph lost; footnote markers, referenced footnote
bodies, the text of unreferenced footnote bodies and italics at or under 0.5%;
tables at or under 1%; images dropped and declared. It reads the retained export,
so it is not part of the gate. On 500 records of the first 100,000 of the 2026-06-30
export (seed 20261030: every `html`, `plain_text` and no-text record, then an equal
draw per origin, 45 to 222 each):

- citations: 5,539 of 5,539 occurrences read back with the source's id and text,
  in 318 of 318 opinions; 2,311 distinct pairs, none on one side only; markdown-it
  missed 5;
- no heading, blockquote, paragraph, table or citation anchor lost; footnote
  markers 404 of 404 and referenced bodies 394 of 394 kept, and the text of all 6
  unreferenced bodies kept in place; 0.28% of italic characters and 0.43% of italic
  runs lost. The first count, by footnote markup alone, read 2 of 406 markers and 6
  of 400 bodies as lost: the 6 were 4 Columbia `[EDITOR'S NOTE: …]` bodies and 2
  `div.footnote` blocks (a `Notes:` caption, a `*`-marked note) that no marker
  points at, and the 2 markers point at bodies the rendering lacks;
- preformatted text: the 175 `plain_text` fallbacks kept 113,912 of 113,912 lines
  and all their indentation, the 49 `<pre>` bodies 15,086 of 15,313 lines and
  62,532 of 62,657 indenting characters (a line break inside a citation span,
  which sits outside the `<pre>`, becomes a space);
- 500 of 500 byte-identical in process and in spawned processes, with the same
  Markdown digest as the 2026-10-30 run; 26.6 MB/s on one core (29.9 on
  2026-10-30, same output: host load); the deepest record nested 17 elements (58 in
  all of the first 100,000).

Before the layout and emphasis rules, a 907-record sample of the same head kept
24,118 of 47,972 `<pre>` lines and none of their indentation, and 5 opinions'
citation texts gained literal asterisks; Markdown bytes grew 2.6%. The result is
[`docs/research/opinion-markdown-fidelity-2026-10-30.json`](../research/opinion-markdown-fidelity-2026-10-30.json).

A bounded comparison with markdownify 1.2.3 (BeautifulSoup), subclassed for
citation spans and Harvard footnotes, ran about 3.9 times slower (6.1 against
23.7 MB/s on one core over the same 498 records) and kept the citation multiset
in 93 of 498 records against 498 of 498, so the lxml walk stays
([`docs/research/opinion-markdown-markdownify-2026-10-30.json`](../research/opinion-markdown-markdownify-2026-10-30.json)).
