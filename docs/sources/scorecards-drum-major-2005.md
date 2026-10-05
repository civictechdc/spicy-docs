# Drum Major Institute's original 2005 scorecard

`DrumMajor2005Reader` reads the complete visible member scorecard in the archived
publisher PDF, preserving separate SCORE and GRADE values, comparison glyphs,
preferred positions, literal citations and complete native explanatory context.
It accepts one named rendition, `drum_major:2005-original-pdf`.

The original is [Congress at the Midterm: Their 2005 Middle-Class Record](https://web.archive.org/web/20060822204435id_/http://www.drummajorinstitute.org:80/pdfs/DMI%202005%20Scorecard.pdf).
Publisher attribution appears in its native “WHO IS THE DRUM MAJOR INSTITUTE FOR
PUBLIC POLICY?” material. The archive response is acquisition custody; the
historical publisher URL remains separate metadata. A separate publisher index
HTML link chain has not been recovered.

## Read the visible source

The first Senate grid contains an earlier text layer covered by later opaque PDF
paint. Its hidden names and cells are not additional visible member rows. The
qualification compares original paint order and covering strokes with rendered
page pixels, complete Gemini structured outcomes and a separate Docling/OvisOCR2
observation. Both authored layers and all refused extraction attempts remain
private evidence. The reader does not apply last-name substitutions or roster
completion.

Source completeness uses every printed grid page: Senate pages 17–19 and House
pages 20–32, within the full 21-physical-page PDF. The visible grids contain eight
item columns per chamber; the independently reconciled source population is
100 Senate and 435 House occurrences. These are measured source rows, not
counts imported from official congressional data.

## Preserve the publisher's distinctions

- SCORE and GRADE are separate chamber metrics. Neither units nor primary status
  are declared, so those fields remain null. Numeric SCORE values retain their
  exact decimal spelling; `INC.` in SCORE and `INC` in GRADE remain distinct
  literal observations. Blank cells remain blank; no grade is filled from SCORE.
- `✓` and `✗` express agreement or disagreement with the publisher's middle-class
  position; `—` means no vote was cast under its legend. Native glyph-font
  encoding and display decoding remain in retained observations. These values
  do not become official Yea/Nay actions or inferred eligibility.
- Members use printed-page/row occurrence keys. Surnames, native party and state
  remain literal; district, official identifiers and publisher numeric IDs are
  not invented.
- Items use chamber/column keys. Repeated grid citations, overview citations,
  native narrative spellings and source title differences survive as located
  occurrences. The Senate grid omits “Prevention” in one bankruptcy header while
  other native occurrences include it; the reader preserves both.
- Introduction, final-action and signed-law dates stay in complete located item
  context. The deficit-reduction explanation explicitly includes a House action
  in 2006 in the 2005 report. Congress, session, roll number and a single vote date
  remain unset where not stated.
  The minimum-wage explanation on printed page 13 labels its assessment HOUSE
  while its paragraph, counts and introductory action say Senate. Both source
  labels survive; the native Senate grid still determines item membership.
- Complete explanations, expert quotations, injusticeindex facts, executive
  context and forward-looking continuations remain source methodology fields,
  with original native spans and coordinates. Chamber/party grades, percentages
  and distributions remain structured source context. No chamber or party is
  fabricated as a member, and no publisher score is reproduced.

## Inject qualified observations

The caller supplies pinned private source observations and a private retention
callback to `DrumMajor2005Reader`. Acquisition verifies the exact archived URL,
PDF framing and source digest, obtains a stable original reread, validates the
reviewed data shape, and retains the observations through the shared helper.
There is no runtime model fallback. A changed PDF, changed observation asset,
missing page/member/cell/context, unresolved extraction uncertainty, failed
reread or failed retention refuses the complete update.

The default public evidence policy remains `hash_only`. The source guide and
synthetic fixtures contain no complete source PDF or model output. See the
[extraction API](../extraction/pdf-extraction-api.md) and
[scorecard source workflow](scorecards.md) for shared evidence boundaries.

## Other editions

The original 2007 PDF has separately profiled methods, a different glyph grid and
font encoding, and is outside this reader's qualified scope. The 2008 route is
unresolved after retained failed requests. Neither result proves absence or
retirement. Image-only cover artwork remains private original evidence; the
visible title/year and all native textual context are retained.
