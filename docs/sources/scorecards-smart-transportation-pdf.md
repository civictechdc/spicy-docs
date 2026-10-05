# SMART Transportation Division original PDF grids

The explicit `smart_transportation_2013_14` reader preserves the separately
qualified original SMART-TD House and Senate 2013–14 scorecard PDFs. See the
[reader](../../src/spicy_docs/sources/scorecards/smart_transportation_2013_14.py)
and [synthetic tests](../../tests/test_scorecards_smart_transportation_2013_14.py).
The named reader classes accept pinned private observations and a private
retention callback. Source selection and refresh remain downstream.

The selected originals are the publisher's named
[House PDF](https://web.archive.org/web/20150504132237id_/http://utu.org/worksite/washington/PDFs/SMART_Transportation_Scorecard_House_2013-14_(PRINT).pdf)
and
[Senate PDF](https://web.archive.org/web/20150504132238id_/http://utu.org/worksite/washington/PDFs/SMART_Transportation_Scorecard_US_Senate_2013-14_(PRINT).pdf),
retained from the original `utu.org/worksite/washington/PDFs/` locations.
The archive URLs identify the actual acquired rendition; original publisher
URLs remain separate custody metadata. This selects two named originals and
does not establish a complete publisher archive or resolve the historical
United Transportation Union census identity. SMART-TD remains a distinct
attributable publisher. The separate
[committee assessment](scorecards-smart-transportation.md) has its own source
and meaning.

The House original is an image-only grid over 15 physical PDF pages. It reports
435 source contexts, 11 `RCV` result columns, `Cosponsor 3040`, two score columns
and notes. The Senate original has four authored-text grid pages, a page of
item descriptions and a glyph legend, and a visually blank final page. It
reports 100 source contexts and eight `RCV` columns. These observed dimensions
justify the edition-specific completeness guards; they are not completed
congressional rosters. Positional page/row keys preserve the source occurrences.
Both files explicitly label the 113th Congress sessions in 2013 and 2014.
The reader preserves each period heading and the source column grouping. It
sets no single annual edition year from the filename.

The metric names stay `113th Congress Score` and `2011 to Current`. Values stay
literal, including `NEW`, `#`, `*`, zero and observed blank cells; only printed
numeric strings also populate `value_number`. The source states neither a
primary metric nor a value unit or scale, so those fields remain unset.
`2011 to Current` does not become an invented lifetime period. No weights,
score formula, item-to-metric participation or reproduced score are supplied.

Source result glyphs remain `R`, `W`, `nv`, `*`, `CS` or an observed blank,
as each chamber reports them. The Senate legend describes its own `R`, `W`,
`nv`, blank and `new` codes. The House original contains no legend: the reader
does not apply the Senate legend to it. House `VACANT` rows, their literal
parties, blank score/result cells, the Clawson `NEW` scores, Boehner's stars,
and every notes value remain source observations. Eligibility, official
Yea/Nay actions and reasons for unlabelled statuses stay unset.

Each printed roll number retains its explicit session and Congress context.
The Senate item descriptions retain spelling such as `Clouture`,
`Secreatary`, `Tranportation`, `S601`, and the source's repeated `H.R. 5021`
actions. Exact bill and amendment occurrences have separate narrative locators.
`Cosponsor 3040` remains an explicit cosponsorship header with no invented
`H.R.` prefix, roll call or session. Preferred voting actions, member identifiers
and official identity resolution remain downstream.

Qualification uses the shared `DefaultReader` and data-shaped structured Gemini
observations. Independent authored-span enumeration checks every Senate field
and positional blank. The House image grid is independently observed through
shared Docling/OvisOCR2 and the default Apple Vision component; direct original
render checks settle recognition disagreements. Complete model observations,
prompts, source bytes and original-image checks remain private. Source colours
and font distinctions are retained in those originals without invented meaning.
The source-shaped asset is hash pinned and bound to the exact original PDF;
acquisition retains it through the existing qualified-observation callback.

The reader captures the exact selected original twice and requires identical
reviewed bytes, expected final URL, complete PDF framing, complete page and
column coverage, stable source positions and the pinned observations. Failed,
empty, truncated, changed or incomplete inputs refuse the update. Every row's
URL comes from the actual acquired response. Public evidence defaults to
`hash_only`; the qualification does not establish redistribution rights.
