# Alaska Wilderness Action linked public score sheet

`alaska_wilderness_action` reads the original public Google score sheet linked
by Alaska Wilderness Action's archived publisher page. The supported rendition
is `linked-public-score-sheet-<native sheet ID>`, titled `Scorecard : Sheet1`.
The sheet supplies no rating period. Year, Congress, session and metric period
remain NULL. `list_scorecards()` selects this qualified rendition and does not
claim to enumerate current offerings or a complete archive.

## Inputs and source meaning

The [archived original publisher page](https://web.archive.org/web/20170703142529id_/http://alaskawildernessaction.org/scorecard/)
explicitly identifies Alaska Wilderness Action as affiliated with, and separate
from, Alaska Wilderness League. Its original script selects the native sheet ID.
The [archived original renderer](https://web.archive.org/web/20170224093420id_/http://alaskawildernessaction.org/js/spreadsheet.min.js)
outputs every spreadsheet row, including rows with blank `In Congress?` fields.
Its display labels are `Total Score` and `Still In Congress?`; it hides `UID` and
`Congressional District` in the rendered table. The reader retains all native
CSV fields through the publisher-linked
[public score sheet](https://docs.google.com/spreadsheets/d/1lMvylVu5fiQLOgSJnrqJ5eyik2WAMLyN4q8t04c3Yp4/gviz/tq?tqx=out%3Acsv).

The selected source includes `Name`, `Party`, `State`, `SCOREGOESHERE`,
`In Congress?`, `UID`, `Congressional District` and `Phone`, plus empty trailing
columns in this export. Every source cell and its locator survives in member
notes. The single metric keeps the native `SCOREGOESHERE` name and literal
percentage. Signed and above-100% numbers remain unchanged; no range clamp,
score reproduction or primary designation is applied.

`In Congress?` survives as its literal chamber text, including blank strings.
It is neither an active-member filter nor a guessed historical chamber.
`Congressional District` survives literally, including full state names in
some rows. `UID` is an unknown publisher sheet identifier, without an official
crosswalk claim. A blank UID stays blank; its member key uses the exact literal
name, state and district under `native-name-state-district-v1`. The reader requires
that tuple to be unique across all source occurrences, including rows with UIDs,
and refuses ambiguity. Sorting the mutable sheet changes row locators without
changing member keys. No normalized name or official identity is inferred.
No missing identifier, chamber, score or phone is filled in.

The archived page separately advertises the `2016 National Congressional
Scorecard` and a March 8, 2017 statement. That offering remains source-located
context; it does not establish the mutable sheet's period. The linked full
2016 PDF is unrecovered in the bounded qualification campaign. A recovered
2015 PDF describes annual/lifetime scores, credits/demerits, excusals,
partial terms, delegates and a Speaker exception. Those PDF fields and formulas
are not imported into this distinct sheet rendition. The sheet discloses no
item-level action grid or annual/lifetime distinction.

## Completeness and replay

Acquisition reads the archived publisher page, exact reviewed renderer, native
sheet title and complete CSV. It checks the observed row/column/flag counts,
unique nonblank UIDs and exact native identity tuples, all empty trailing columns
and strict CSV parsing through EOF. It retains the full original `#text-5` sheet
wrapper with its source locator, and refuses unknown direct text, elements or
attributes outside the reviewed `.textwidget`. The bounds come from
original-source qualification, rather than a
publisher-declared or official roster. An independent CSV export agrees with
the retained fields. The reader then rereads every named input and requires
exact semantic agreement, including every native cell and selected authored
context. The Google page's changing shell bytes do not replace its stable
native document and worksheet title.

Partial exports, changed source rows, unknown columns, changed original script,
changed publisher identity/selection, failed HTTP, invalid media, truncated
input or different reread facts refuse the whole scope. The caller preserves
prior rows. Acquisition, source captures, literal decimal values and complete
table-family validation reuse existing SpicyDocs infrastructure; the reader
does not execute JavaScript or introduce an OCR system.

Public fixtures contain bounded synthetic prose and cells. Complete originals,
alternate exports, failures and qualification/replay references remain in the
private corpus. Public evidence defaults to `hash_only`; redistribution rights
are unknown. Current/latest publisher offerings and other archive intervals
remain catalog questions. Unavailable legacy feeds or requested archive
renditions do not prove absence or retirement.
