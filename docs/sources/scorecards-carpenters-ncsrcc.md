# North Central States Regional Council of Carpenters

`carpenters_ncsrcc.CarpentersNcsrccReader` reads the named **2024 Carpenter
Economics Congressional Scorecard** under its regional publisher identity,
`carpenters_ncsrcc`. It does not attribute the magazine to the national United
Brotherhood of Carpenters census entry.

The original PDF is an explicitly selected archived publisher rendition:

```text
https://web.archive.org/web/20251121232831id_/https://northcountrycarpenter.org/sites/default/files/documents/2024%20Carpenter%20Economics%20_0.pdf
```

The magazine states its publisher on physical page 2. Its full Congressional
Scorecard occupies physical page 12, printed pages 22–23; the next article
starts on physical page 13. This establishes completeness for the named grid,
not the publisher's archive or latest offering. The source says 2024; no
Congress, session, roll number or rating period is inferred from it.

## Data and source meaning

The reviewed original has 36 member occurrences, five issue descriptions and
168 printed cells, including 15 literal blanks. The last group prints only
four columns. Missing fifth-column cells are not observations and are not
filled with N/A. The reader emits no metrics, ratings or metric participation.

`result_text` uses `green_check` and `red_cross` to describe the original
graphical mark, and the empty string for an original blank. These are display
decodings, not Yea/Nay, favorable/unfavorable official actions, percentages or
eligibility. The source does not define a blank meaning, so the reader supplies
no action or reason for a blank.

Exact source `(state, label)` pairs determine member keys, with duplicate
refusal; positional page/grid/row/cell locators remain separate. Printed titles
are retained, including **Rep. Mike Rounds**. No official identifiers, party or
district are supplied. Reviewed group context is explicitly labelled as such in
member notes; it does not become a source-stated chamber heading.

Selected methodology rows preserve the imprint, grid introduction, all five
issue paragraphs, colored headers and group-column metadata in JSON text.
The complete private magazine text is not republished as methodology. The
ACCESS heading and paragraph have distinct literal `H.R. 7887` / `H.R.7887`
reference occurrences; no Congress or roll is attached. Issue prose remains
source context rather than an inferred preferred Yea/Nay action or formula.

## Acquisition, replay and retention

Construct the reader with `qualified_observations` and a private
`retain_observations` callback. Existing `ScorecardContext`, PDF guards and
`retain_qualified` bind the exact original, URL and reviewed asset. Listing
checks the same complete original; acquisition independently captures and
rereads it before producing an accepted `Bundle`. Transport, source, asset,
retention and completeness failures refuse the entire update.

The retained facts were independently reviewed against original native text
and rendered graphic cells using the existing extraction workflow. The reader
does not choose another OCR engine or run a model. Shared Docling/OvisOCR2 and
schema-oriented Gemini observations stay private upstream qualification inputs.
Public evidence defaults to `hash_only`; redistribution rights are not
established by this reader. Public tests contain bounded synthetic prose and
grid data; production references and raw captures remain outside the repository.

The module is explicit and can be selected by the downstream qualified-reader
injection seam. Registration, package gates and publication remain separate
integration steps.
