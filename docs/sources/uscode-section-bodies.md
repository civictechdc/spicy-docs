# Read retained U.S. Code section content

`scan_annual_section_bodies` and `scan_xml_section_bodies` in
`spicy_docs.sources.uscode.section_bodies` read bounded original member bytes.
They do not fetch inputs or establish archive identity; use the maintained
archive reader first. Callbacks are provisional until the whole read succeeds.
A later refusal invalidates all observations from that read.

Annual XHTML emits literal section itempaths, including ranges and bracketed
stubs. Each observation includes the existing native structure and every named
field with a half-open original byte span, decoded text and nesting depth.
`body_text` joins only top-level `statute` fields. Source credits, repeal
summaries, notes and unfamiliar fields remain separate. An absent statute yields
null; an explicit empty statute yields an empty string. Invalid UTF-8 adds an
issue and uses replacement characters for display; byte spans still select the
original bytes. Unbalanced field comments refuse the read. Fields retain their
native names; no range becomes invented individual sections.

USLM emits every namespace-qualified section occurrence. It preserves literal
section attributes, ancestor attributes and positional XPath, direct-child
fields and their decoded descendant text. `native_text` is decoded character
data in source order. `body_text` joins recognized body children; section
numbers, headings, source credits and notes remain separate fields. The derived
body text also excludes native `note`, `notes`, `quotedContent` and `sourceCredit`
descendants nested inside body children; full child text stays literal. Unknown
children remain readable and produce `unclassified-child` issues rather than
being assigned statutory meaning. Missing body children yield null, distinct
from an explicitly empty content element. Original bytes retain all markup.
XPath counts element children and is not a byte offset.

An occurrence under native `notes`, `note` or `quotedContent` has source context
`notes-or-quoted-content`; other occurrences are `main-body-candidate`. These
are source locations, not a determination that quoted law is current or that a
section applies. Native appendix and range identifiers remain literal. Both
readers bound input and section content and refuse malformed inputs. See
`tests/test_uscode_section_bodies.py` for retained fixture comparisons, refusal
cases and independent XML tree checks.
