# Read CourtListener opinion bodies as Markdown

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
| Dialect | CommonMark + GFM pipe tables + reference-style footnotes (`[^1]` and `[^1]: body`), as marko reads it with `extensions=["footnote", "gfm"]`. |
| Citations | `<span class="citation" data-id="N">` becomes `[text](opinion:N)`; a span without a numeric `data-id` becomes `[text](cite:<path>)` with its `/c/` lookup path, or bare `cite:`. |
| Source order | `html_with_citations`, else `html`, else `plain_text` (escaped as text), else `text_source` `none` with empty Markdown. Whitespace-only counts as empty. |
| Escapes | A backtick is written `&#96;`; a line start CommonMark reads as a list, heading, quote, rule or table marker is backslash-escaped. |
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

`scripts/measure_opinion_markdown.py` reads a seeded sample of an export's head
and writes element survival (lxml count of the source against marko's count of
the Markdown), citation pairs against the HTML `data-id` anchors, the markdown-it
gap, and determinism across processes. It is not part of the gate. On 500 records
of the first 100,000 of the 2026-06-30 export (every `html`, `plain_text` and
no-text record plus a seeded draw of the rest; seed 20261030) the citation pair
sets were equal (2,286 pairs, none only on one side), every heading, blockquote,
table, footnote marker and body and citation anchor survived, 0.28% of italic
characters were lost, and all 500 were byte-identical in process and in spawned
processes; the two images were dropped by design. The deepest record nested 17
elements (58 in all of the first 100,000). The result is
[`docs/research/opinion-markdown-fidelity-2026-10-30.json`](../research/opinion-markdown-fidelity-2026-10-30.json).

A bounded comparison with markdownify 1.2.3 (BeautifulSoup), subclassed for
citation spans and Harvard footnotes, ran about 3.9 times slower (6.1 against
23.7 MB/s on one core over the same 498 records) and kept the citation multiset
in 93 of 498 records against 498 of 498, so the lxml walk stays
([`docs/research/opinion-markdown-markdownify-2026-10-30.json`](../research/opinion-markdown-markdownify-2026-10-30.json)).
