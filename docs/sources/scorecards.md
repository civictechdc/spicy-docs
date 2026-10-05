# Congressional scorecard readers

SpicyDocs reads publisher facts and checks the scope of each accepted snapshot.
SpicyRegs selects publishers, schedules refreshes, retains public evidence under
its configured policy, replaces successful edition scopes, and resolves source
identities against its existing congressional datasets.

The source tables implement the frozen `scorecards-v1` definition in
[`scorecard_tables.py`](../../src/spicy_docs/schemas/scorecard_tables.py).
Every field is VARCHAR or NULL. Publisher ratings and result glyphs remain
literal; official actions and reproduced scores are downstream analysis.

## Reader API

```python
from spicy_docs.sources.scorecards import ScorecardContext, get_adapter

adapter = get_adapter("lcv")
context = ScorecardContext(fetch=bounded_fetch, capture=record_evidence, evidence_policy="hash_only")
for edition in adapter.list_scorecards(context):
    acquired = adapter.acquire_scorecard(edition, context)
    # acquired.tables contains every frozen table, with complete source rows.
```

`bounded_fetch(url)` returns the existing `CapturedBodyResponse` after enforcing
streamed byte, time, and redirect limits. `record_evidence(response, stage=...)`
returns an opaque, unique `capture_id`. The reader records refused HTTP responses
and raises `ScorecardSourceError` on incomplete, empty, changed, or unsupported
sources. The caller preserves previous edition rows after a refusal. An accepted
result contains no raw body, temporary path, or caller output directory.
Transport credential refusals retain their abort exception. JSON objects with
duplicate keys are refused, including nested objects; choosing the last value
would silently discard an original source assertion.

`validate_scorecard_bundle(tables)` checks the complete table set, keys,
references, source locators, snapshot selection, capture attribution, numerical
text, JSON occurrences and component cycles. The schema module is a stdlib-only
leaf. HTML and PDF decoding use optional package extras; XLSX decoding reads a
bounded ZIP/XML representation without evaluating formulas.

The default public evidence policy is `hash_only`; a digest does not promise
replay. `metadata_only` uses opaque snapshot/capture IDs and publishes no source
byte hashes. Source bodies for qualification remain outside the repository.

## Implementation checkpoint

The selected readers are implemented for the explicit scopes below. Broader
archives and newly discovered publishers are outside these implementations.
Their presence in the source census does not establish reader support.

The [American Security Council Foundation reader](scorecards-american-security-council-foundation.md)
accepts the separately selected archived House and Senate originals with dated
2010 actions and exact privately reviewed semantic assets. It preserves printed
columns, complete source occurrences, source defects and unresolved wraps without
inferring historical ASC continuity or an edition-year heading.

The [Reproductive Freedom for All reader](scorecards-reproductive-freedom.md)
accepts the reviewed 2024 and 2025 annual originals through the shared PDF
validation and private observation retention. Earlier archive editions remain
separate qualification work.

FreedomWorks has two readers under one publisher. The
[archived print reader](scorecards-freedomworks.md) accepts the reviewed 2005-2020
House and Senate annual print tables; the
[WordPress reader](scorecards-freedomworks-wordpress.md) accepts the complete
archived House and Senate member tables with their score tooltips. Neither page
designates a primary score, so both leave `is_primary` NULL.

The [AFGE reader with member notes](scorecards-afge-noted-pdf.md) accepts the
reviewed 2022 and 2023 originals. It retains grouped actions, member-specific
notes and conflicting source citations through the same shared PDF checks.

The [AFT voting-record reader](scorecards-aft.md) accepts the reviewed original
111th Congress PDF through shared source validation and private observation
retention. Its member results have no reported aggregate score or metric;
the reader preserves that shape without inventing ratings.

The [AGC native HTML reader](scorecards-agc.md) reads complete unfiltered
House/Senate aggregate tables and key-vote indexes through the shared capture,
schema and replay machinery. Profiles and sponsorship grids remain separate
source renditions; source district conflicts and repeated bill actions stay
literal.

The [SMART-TD committee reader](scorecards-smart-transportation.md) preserves
the publisher's complete assessed cohort and explanatory context. Its
[House and Senate PDF readers](scorecards-smart-transportation-pdf.md) preserve
separately qualified original grids and their own disclosed meanings through
shared PDF validation and private observations. Both adapter names keep the
`smart_transportation` publisher identity; the historical UTU census lead
remains a separate identity question.

The [Consumer Federation of America newsletter reader](scorecards-consumer-federation.md)
accepts the complete four-senator voting-record cohort explicitly reported in
the November 2000 article. It retains the entire article context and literal
word-valued ratings. Current offerings and all-member scorecards remain
separate discovery work.

| Adapter | Explicit source layout | Completeness witness and remaining limits |
| --- | --- | --- |
| `lcv` | 2025 HTML and CSV | Both chamber catalogs match between HTML and CSV; every listed item HTML and CSV has identical source member URLs and literal result codes. CSV score strings remain authoritative (`0`, `na`, or blank); HTML `0%` and `N/A` are corroboration. The item CSV's `Year` remains literal in `item_date_text`; its `Congress` label supplies chamber, not Congress number. Annual/lifetime calculation paragraphs retain partial methodology scope. |
| `afl_cio` | 2025 official House/Senate XLSX | ZIP integrity and declared cell rectangles reconcile; every column maps to the terminal source item catalog. Repeated H.R. 4 columns resolve through a discriminating publisher member record, described below. |
| `heritage_action` | Current 119th Congress HTML/public JSON | Terminal vote catalog, below-limit application cosponsorship catalog, and current member list repeat unchanged; every listed detail is acquired and grouped member identities are disjoint. Scope is the observed current catalog. Historical member-list routes are refused because a historical URL returned current members. |
| `humane_world_action` | Final 2025 official PDF, both chambers | Unsupported extraction shape: OvisOCR2 shifts/misses House cells and changes exclusion glyphs; the existing Docling default drops chart columns. The source remains available. Production acquisition refuses these observations. |
| `nea` | 119th Congress, 2025 HTML/PDF | Qualified through pinned OvisOCR2/Docling: every grade-PDF page and vote-list page completed; HTML and PDF member/grade cells match exactly and the disclosed vote list parses completely. Qualitative leadership/access inputs are undisclosed. |
| `c4ip` | Historical First Edition, March 2024, official report PDF | Unsupported extraction fidelity: OvisOCR2 preserves grade-table dimensions but misreads a printed member name. Qualification rejects those observations. The parser represents published grades, dimension headings/relationships and the Annex disclosure; full narrative methodology and activity point definitions are not represented. The separate Data Annex remains unavailable. |
| `afp` | Current federal API edition `3933` | Implemented API-literal reader; live qualification requires complete repeated catalogs and every member detail, including ungraded roster members. Transient detail server errors were observed during the qualification campaign. See the [API reader guide](scorecards-api-readers.md) for source fields and refusal rules; the operational registry remains disabled. |
| `ijm` | Current federal API edition `3995` | Implemented API-literal reader from retained source shapes; fresh homepage acquisition returned HTTP 403. Live qualification remains blocked and the reader stays disabled. |

PDF adapters consume the existing SpicyDocs `Extractor` interface. They do not
import PyMuPDF or run an independent OCR stack. The caller explicitly supplies
Docling's existing default or OvisOCR2 configuration and a private observation
writer; source-specific parsers still own headers, cell meaning and completeness.
OvisOCR2's MLX implementation requires Apple Silicon macOS. A missing model,
unsupported platform, partial generation or extraction failure raises
`ScorecardSourceError`; no alternate engine runs automatically.

```python
from spicy_docs.extraction import (
    DefaultReader,
    Docling,
    DoclingVlmSettings,
    DocumentExtractor,
    FullPage,
)

settings = DoclingVlmSettings(
    model="ovisocr2",
    max_tokens=16384,
    document_timeout=120,
    artifacts_path=private_model_directory,
)
settings.check_platform()
identity = settings.prepare_artifacts(local_files_only=True)
backend = Docling(settings=settings, model_identity=identity)
backend.require_reproducible_identity()
extractor = DocumentExtractor(FullPage(backend), reader=DefaultReader(dpi=300))
context = ScorecardContext(
    fetch=bounded_fetch,
    capture=record_evidence,
    evidence_policy="hash_only",
    pdf_extractor=extractor,
    retain_extraction=save_private_page,
)
```

`save_private_page(source_document, page_result, *, stage)` retains the full
`PageResult`, including raw model output, renderer/model configuration and source
binding, **outside public output/evidence trees**. It returns
`{"extraction_id": str(uuid4())}` only. Reuse DocSpec's retained OCR lifecycle
when hosted there; SpicyDocs does not import its downstream consumer. A default
Docling selection likewise needs verified model-artifact identity before retained
scorecard admission; a flag without an identity is refused.

The common reader checks the exact private source hash/size, complete sequential
page inventory, consistent total page count, successful Docling status and
processing identity. Tables must belong to the same retained observation.
Unknown cells remain `None`; blanks remain empty strings. Public row locators
carry opaque extraction IDs plus page, observation, table and cell coordinates.
They contain neither local paths nor source hashes under `metadata_only`.
Reading every page proves extraction completion, not accurate transcription;
publisher-specific cell reconciliation and layout checks still must pass.

The retained-corpus qualification receipt is
`~/Work/corpora/supply-2026-09-02/receipts/scorecards-2026-10-03-samples/reader-qualification.json`.
It records parser versions, source URLs, hashes, counts and completeness rules.
The external `qualify_readers.py` command reruns the publisher adapters against
those retained captures. Its original direct-layout results are research history,
not qualification of the replacement extraction path. The `pdf-docling/` receipt
subdirectory retains OvisOCR2 page observations, the explicit default-pipeline
comparison, model configuration and subsequent whole-report parser qualification.
NEA passed source-fidelity qualification. Humane and C4IP did not; neither is
qualified for production with these observations. Parser acceptance and complete
page inventory alone cannot establish transcription fidelity.
Synthetic acquisition/error/drift fixtures are in
`tests/test_scorecards*.py`; no original publisher body is committed there.

The [CWA native HTML reader](scorecards-communication-workers.md) accepts the
named 2025 descending member lists and separately complete key-vote grids.
It preserves filtered-source score anomalies, sparse action populations and
source identity differences; historical filters remain separate qualification.

## Source-specific decisions

AFL-CIO publishes two 2025 House H.R. 4 actions. Its workbook has repeated
headers without hyperlink relationships. The publisher's
[Mark Amodei record](https://aflcio.org/scorecard/legislators/mark-amodei)
reports `Right` for the
[June 12 action](https://aflcio.org/scorecard/votes/2025/house/hr-4-rescissions-act-2025)
and `Wrong` for the
[July 18 action](https://aflcio.org/scorecard/votes/2025/house/hr-4-rescissions-act-2025-0).
The source workbook M272/P272 glyphs are `✓`/`ｘ`, respectively. This uniquely
identifies those columns; a future ambiguous witness refuses the edition.
Letter actions retain their source method, including the publisher's warning
that a `no` vote can mean the member signed the letter. A blank result is kept
as a blank, not interpreted as a Nay.

Humane's reviewed PDF visibly prints `✓`, `★`, `•`, `100+`, `••`, `NV*`,
`#`, `##`, and `###`. The structured parser requires the displayed glyphs and
refuses raw font tokens such as `ü`/`ê`, missing cells, unknown markers and changed
page member boundaries. It never guesses that `..` or `...` means a source bullet
marker. Private comparisons on the final report's House page 12 found dropped or
shifted cells with both existing extraction choices. This is an extraction
limitation, not a claim that the publisher stopped publishing. NEA's source state
`NES` and wrapped amendment/roll references likewise remain literal; all source
grade cells must reconcile with the independently acquired HTML.

C4IP's [official archive](https://c4ip.org/resources/congressional-innovation-scorecard/)
labels the [First Edition PDF](https://c4ip.org/wp-content/uploads/2024/03/2024-Congressional-Innovation-Scorecard.pdf)
itself as the downloadable scorecard. The
[original release](https://c4ip.org/council-for-innovation-promotion-releases-inaugural-congressional-innovation-scorecard/)
links that report for member rankings. Page 20 footnote 17 separately names a
standalone Data Annex without providing a link. The accepted implementation
scope, reconciled with the frozen gate on 2026-10-03, is that complete official
report. The parser represents grades and dimension headings/relationships, declares the missing
companion in both methodology disclosure and snapshot completeness text, and
never claims an empty underlying action ledger. No member component values,
weights, or reproduced scores are invented. Changing this replacement scope
requires a new reader version and qualification.

The report's full narrative dimension descriptions and Table 2 activity point
definitions remain an unsupported methodology shape in this reader. The pinned
OvisOCR2 comparison found a name transcription error on page 40 despite matching
the source row counts and grades. A rendered-cell readback confirmed the error;
qualification failed without editing the OCR output or adding a named-person
exception to the parser. An earlier native text observation also misread a name
on page 36, so neither extraction path is treated as unquestioned ground truth.

Original-site searches and the linked release/archive did not locate the
Annex. Public media-search requests returned 403 and were not bypassed. This
establishes an acquisition limitation, not proof that the Annex never existed.

The [CQ Roll Call reader](scorecards-congressional-quarterly.md) retains separate
2025 presidential-support and participation native-table renditions, with
chamber definitions, source blanks and exact full rereads.

The [Alaska Wilderness Action reader](scorecards-alaska-wilderness-action.md)
retains the complete publisher-linked public score sheet, including native
blanks and signed percentages, with its unknown period kept separate from
the archived 2016 offering.

The [regional Carpenters reader](scorecards-carpenters-ncsrcc.md) retains the
North Central States Regional Council's complete named 2024 federal issue grid,
including graphical marks and literal blanks, without inventing aggregate scores.

The [FlyersRights reader](scorecards-flyersrights.md) retains the distinct 2016
HTML and workbook composite scores, including literal formulas and source
disagreements. The [NOW reader](scorecards-now.md) retains named archived
combined-session action grids without inventing aggregate ratings. The
[TCU/RCPL reader](scorecards-railway-clerks.md) retains the complete named 2001
Senate grid and captions under the historical census identity.

The [NAIFA Frontline reader](scorecards-life-underwriters.md) retains one complete
publisher-selected Senate action under its own series, without aggregate ratings
or invented official identifiers. The [BIPAC profile reader](scorecards-bipac.md)
retains separately selected single-profile ratings and their adjoining tenant
context; neither scope implies a complete annual roster.

The [UTU retrospective reader](scorecards-united-transportation.md) retains one
named original lifetime Senate assessment, with its original publication context
and separate newsletter corroboration. It does not assign an annual rating or
source-time Senate term.
