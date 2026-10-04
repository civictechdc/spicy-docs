# NIAC Action congressional scorecards

The readers preserve two original publisher renditions. `niac_action.py` reads
the current application's native score CSVs. `niac_action_historical.py` reads
the published spreadsheet selected by the publisher's
[117th Congressional Scorecard](https://niacouncil.org/congressional-scorecard-117th-congress/).
Their periods, member context and scoring forms remain separate.

## Current native CSV rendition

The [publisher's scorecard link](https://niacouncil.org/homepage_carousel/niac-action-congressional-scorecard/)
establishes custody of [the application](https://scorecard.niacaction.org/).
Its original Next.js loader selects `scores_wide.csv`,
`scores_columns_meta.csv` and `manual_scoring_meta.csv` under `/data/`, with
the loader's literal revision query parameter. The reader captures that
selection before and after the data read. A changed loader shape refuses an
update until it is reviewed.

Every reported `Total`, `Max_Possible`, `Percent` and `Grade` column remains a
separate measurement, including the source's topic measurements. Exact decimal
spellings survive. Grades receive no numeric conversion. The edition is named
`current-csv`; the reader assigns no calendar year or Congress to the whole
snapshot. Native official bill URLs remain citation occurrences on items,
without deriving a roll call from a bill link.

Item metadata retains the native column key, display title, action types,
category, preferred position, point allocation, tracker flag, narrative,
citations and source dates. Every native member item point cell and its supplied cosponsor,
absence, present and not-in-office flags remain publisher observations.
`action_text` stays empty: these flags and point values do not reconstruct the
official voting record. Blank item points remain literal empty strings; explicit zero flags survive alongside them. Neither becomes an inferred action. Member context
preserves the source's reported `in_office` value, including former members.
Manual amendment scoring descriptions remain literal methodology records.

The CSV rendition excludes the application's separate PAC finance CSV,
geocoding service and map assets. `/api/find-lawmakers` is an application JSON
lookup route, not a score-rating API. Source acquisition uses the complete CSV
exports and does not reacquire congressional or finance data.

## Historical published spreadsheet

The original page links the Google Sheets publication. The publication title
states `updated 4.13.2022`; the reader follows its exact House and Senate tab
URLs. Its measured source grid bounds are `441` House row contexts and `100`
Senate row contexts, including rows labeled `Vacant`. These bounds come from
the complete original grids, rather than an assumed official membership count.
The complete source coordinates and header forms must reconcile before an
update is accepted. See the retained qualification input and grid reference.

Reported grades, `Incomplete`, vacancies, `(+)`, `(-)` and blank cells remain
separate observations. All item cells survive. Blank cells have no invented
action. The House's first header cell literally says `Lieu, Ted`; it remains a
source header and does not create another member record. `JCPOA 2015` items and
the December 2020 letter remain inside this publisher's edition, with no
invented 117th Congress context on those actions.

The reader pairs the sheet columns with the page's narrative items through an
explicit reviewed mapping and exact ordered stem checks. Differences such as
the sheet's `Diversity Visa Relief Vote` and the narrative's House
Appropriations committee description remain visible. Sheet target flags and
the page legend support preferred positions; unmarked sheet items retain an
absent sheet target even where the narrative displays another or mixed target.
The narrative, topic heading, source links and member-specific committee
restriction remain in retained methodology and citations. No topic sub-score,
item weight or grade formula is invented.

## Qualification and refusal

Both readers require their explicit named scope, complete bounded inputs,
valid unique source identities, reviewed fields and headers, stable rereads,
and strict ordered replay through EOF. Every output row uses its capture's
actual resolved URL. An HTTP refusal, empty body, malformed CSV, missing row,
unknown glyph or changed source selection preserves the prior scope.

The campaign qualification retains source bytes, ordered capture manifests,
an independent native CSV or lxml table reference, the complete table family,
parser pins and refusal history outside the repository. Google Sheets declares
UTF-8; the independent lxml reference honors that HTTP encoding. The first
reference attempt's legacy-encoding mismatch remains retained beside its
raw-byte reconciliation. Standalone native `NA` is normalized to `N/A` in
rating columns, with the original retained in evidence and rating notes.

Run the focused source checks with:

```sh
uv run --frozen pytest tests/test_scorecards_niac_action.py tests/test_scorecards_niac_action_historical.py
```

Public evidence defaults to `hash_only`. Redistribution rights remain
unreviewed; private source retention does not establish redistribution rights.
