# Read a Senate historical veto summary

`spicy_docs.sources.historical_vetoes.read_veto_table` reads the Senate's
[Summary of Bills Vetoed](https://www.senate.gov/legislative/vetoes/vetoCounts.htm)
from exact retained HTML bytes, a source URL and a capture timestamp with timezone.
It uses the maintained `HtmlIndexReader` and needs no additional parsing package.
The existing reuse assessment found no suitable dedicated source parser.

The result keeps every administration row, the total row, literal cell text,
original HTML, attributes, source byte coordinates, merged headers, footnote
references and footnote definitions. Locators start at the explicitly selected
`table`, `h1` and `special_note` elements; byte offsets address the full original.
Unknown header categories, merged body cells, missing footnotes, empty tables and
incomplete markup refuse explicitly. Blank cells remain blank.

Use `BoundedAcquirer` with the selected URL and `MAX_BYTES` for acquisition.
SpicyRegs' `pipelines.historical_vetoes` retains that response through
`CaptureEvidence` and the central raw archive before parsing. The source reader
has no network call or publication side effect. It retains source facts;
SpicyRegs interprets integers, reconciles categories and publishes an ordinary
table generation. No dedicated source-native release profile is asserted here.

The publisher groups administration spans, sometimes covering several terms.
The reader does not split those counts across electoral terms or derive totals
from modern bill status. Linked per-president HTML/PDF documents are links,
not acquired evidence. Regular plus pocket makes Total; Overridden is a subset
of regular vetoes. The retained footnotes qualify disputed pocket vetoes and
the difference from numbered vetoes. The current administration's displayed
future ending year is a source label, not a completed coverage period.

Refresh by capturing the URL to a new dated selection, retaining its digest and
observation time. Replay that exact selection offline; never call a later page
the same snapshot because its URL is unchanged. The bounded fixture and its
`provenance.json` identify the qualified original. U.S. Senate source attribution
is retained; no third-party parser code or dependency was copied.
