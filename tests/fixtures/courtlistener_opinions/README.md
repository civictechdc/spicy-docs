# CourtListener opinion fixtures

The additional `punctuation_emphasis-7090690.json` is a bounded native cut from
the retained **2026-09-30** export, data record 20 (zero-based after the header).
Original SHA-256: `5e7b9e9b0ced0ab9c80c3c6d4d1fbe05c5d62a77759120061e2e460c069073d8`;
`html_with_citations` SHA-256:
`e836dcc2232fbc6ed12c1239750bee2e92287850fe2d3af611d35b42629c10f6`.
It retains `<em>“</em>as plaintiffs then`, whose exact emphasis span must survive
GFM readback without widening or added visible characters. Its raw source lives
under `~/Work/corpora/spicyregs/raw/objects/sha256/5e/5e7b9e9b…`.

The earlier fixture selection below uses the June export.

Whole opinions cut from the head of the retained CourtListener export
`opinions-2026-06-30.csv.bz2`, raw object
`sha256:65db4902a4ae42c48ef9958f52600dedca5401c194d3611d0b2672cfc6dd4d9c`
(`~/Work/corpora/spicyregs/raw/objects/sha256/65/65db4902…`, 54,561,543,156 bytes;
the raw archive marks its receipt provisional). Read with `CourtListenerLocalDump`
(columns `id`, `cluster_id`, `html_with_citations`, `html`, `plain_text`); each file
holds those five values of one record as the reader returned them.

Record numbers are 0-based data records after the header line. The source column is
the one `select_source` reads; the construct is why the record was chosen (smallest
record of the first 100,000 between 1,500 and 12,000 characters that carries it,
by id on ties).

| File | Record | Source column | Construct |
| --- | ---: | --- | --- |
| `xml_harvard-4871385.json` | 51790 | html_with_citations | Harvard `xml_harvard` origin, citation links |
| `html_anon_2020-4625227.json` | 42690 | html_with_citations | `html_anon_2020` origin |
| `html_lawbox-2082210.json` | 64090 | html_with_citations | Lawbox origin, headings, bold |
| `html_columbia-3778104.json` | 91750 | html_with_citations | Columbia origin, blockquote |
| `html-750333.json` | 73818 | html_with_citations | plain `html` origin |
| `fallback_html-11208654.json` | 47413 | html | no `html_with_citations`: `html` fallback, table |
| `fallback_plain_text-11312620.json` | 96915 | plain_text | no HTML: `plain_text` fallback |
| `table-4149045.json` | 75374 | html_with_citations | table |
| `blockquote-7886560.json` | 5199 | html_with_citations | blockquote with a citation |
| `footnotemark-8604252.json` | 75403 | html_with_citations | Harvard `<footnotemark>`/`<footnote>`, citation without `data-id` |
| `footnote_href-2074016.json` | 34477 | html_with_citations | `href="#fn…"` footnotes |
| `nested_emphasis-9918123.json` | 61154 | html_with_citations | nested emphasis |
| `backtick-6509750.json` | 98450 | html_with_citations | literal backtick, line starting with an ordinal |
| `line_ordinal-7882499.json` | 47339 | html_with_citations | paragraph starting `N.` |
| `line_hash-4471174.json` | 12135 | html_with_citations | `#` in text, footnotes, blockquote |
| `no_text-11209756.json` | 70273 | none | no rendering at all |
| `pre_layout-4110679.json` | 40840 | html_with_citations | `plain_text` origin (`<pre>` body): indentation, page feed, citation links |

The 2026-10-30 measurement's excerpt ids (3315310, 7505908) are not in the first
100,000 records, so the head records above stand in for them.
