# Retained PDF text controls

These are the complete normalized text strings from four fixed GovInfo PDFs
already retained in `cbo-routes-2026-09-20/`, derived without requests by
`extraction.body_text.rendition_text(..., rendition="pdf", media_type="application/pdf")`.
`sources.json` pins the source PDF, normalized text and located letter digest.
The test pins exact offsets into each text. The build receipt replays the
original PDFs through that same product path and checks these fixtures.

The House headings are single uppercase lines; the Senate heading starts
`VI.`. Contents entries retain dot leaders. The two newer attributions wrap
between `Congressional` and `Budget Office`. The two older signatures preserve
uppercase names. None of these fixtures includes raster extraction or cost
figures recovered from an image. Four fixed texts, 97,113 characters total,
keep the covers, contents and surrounding prose as false-positive controls.

## One excerpt: the 1997 omnibus report

`CRPT-105hrpt149.txt` is an excerpt, not a whole text: the report's
4,699,901-character pipeline text (`rendition_text` over raw object
`0bcbbd65…`, retained with a provisional receipt under
`~/Work/corpora/spicyregs/raw/`) holds 11 CBO letters. The excerpt keeps the
cover through the recital, letters 1, 2 and 7 — one per 1997 close:
`JUNE E. O'NEILL, Director.`, `(For June E. O'Neill, Director).` and
`(for June E. O'Neill).` under the numbered `VII. STATEMENT OF CBO COST
ESTIMATE` — each from its heading through its enclosed estimate's approval
line, and the OMB letter's dateline and `FRANKLIN D. RAINES, Director.` close
as a negative control. It uses the HTM fixtures' format and pins
(`keptRanges`, `fullTextSha256`, `excerptSha256`), checked by
`test_retained_fixture_pins`, and each kept letter was measured identical to
the whole body's (rules, length, signatory, digest) in the ss-uep5 receipt.
Only the PDF is retained; the HTM path is covered by `CRPT-111hrpt385-pt1`.
