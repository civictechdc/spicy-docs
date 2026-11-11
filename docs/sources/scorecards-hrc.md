# HRC congressional scorecard

`scorecards.hrc.HRCReader` reads the independently qualified final 118th Congress
PDF and its exact reviewed structured observations. It makes no model calls.
Both inputs have fixed qualification pins; changed or missing inputs refuse the
whole update. Other editions and newly generated observations need separate
qualification before this reader can accept them.

The caller injects the private observation bytes and a retention callback, then
uses the same `list_scorecards(context)` and `acquire_scorecard(edition, context)`
methods as other readers. The list method checks the original index and returns
only the supported closed edition, with `is_current=False`; it is not an archive
census. Acquisition reads the original PDF through the bounded HTTP context.

```python
from spicy_docs.sources.scorecards.hrc import EDITION, HRCReader

reader = HRCReader(qualified_observations_bytes, retain_observations)
result = reader.acquire_scorecard(EDITION, context)
```

`retain_observations(document, exact_bytes, stage=...)` must retain the complete
asset privately before returning a fresh canonical UUID4 `observation_id`.
The asset contains full source facts, selected-record locators and hashes of
the original model observations. It is not an HTTP response. Do not route it to
the public HTTP capture callback. Public field locators contain the opaque
observation ID, original PDF page and semantic JSON pointer, never private paths
or model response bodies. Public evidence policy still defaults to `hash_only`.

For this pinned edition, original-source readback establishes 100 Senate and
440 House named members, their three published scores and all displayed action
results. These are inspected source counts, not publisher-declared aggregate
totals. `source_declared_counts_json` stays empty. The qualification receipts
and immutable input pins are recorded in the SpicyRegs research path below.

| Source facts | Published representation |
| --- | --- |
| Named members and literal state/district/party | Member rows with source notes; no official identities added |
| Bare scores, `NA`, `N/A`, and `100^` | Standalone `NA` normalizes to `N/A` in native rating columns; both remain nonnumeric. Other values retain their spelling, with no invented percent unit. The source caret routes that historical rating to a House-period metric and retains the caret and legend meaning. |
| Lettered items, exact citations and requested actions | Separate chamber/item keys; explicit source targets and citation occurrences |
| Displayed result glyphs | Member/item results with no inferred weights, participation, official action or reproduced score |
| Legends and delegate scoring statement | Source methodology rows |
| Full item narratives and other source notes | Complete privately retained structured facts and locators |
| New Jersey district 9 vacancy | Explicit retained non-member disposition: source label, footnote 11, three `N/A` scores and 41 blank cells. No member, rating or result rows are fabricated. |

The vacancy is an explicit V1 tabular limitation, not an omitted source row.
The completeness witness accounts for it separately. The introductory letter,
cover and back-cover narrative remain in the original PDF outside the typed
scorecard scope. Source notes describe member-specific scoring exceptions;
this reader does not infer a universal participation or reproduction formula.

The [original publisher index](https://www.hrc.org/resources/congressional-scorecard)
checked on 2026-10-03 advertises the
[118th Congress final PDF](https://hrc-prod-requests.s3-us-west-2.amazonaws.com/files/documents/118th-Congressional-Scorecard-HRC-2024-Final.pdf)
and links the 108th–117th Congress archive. The index and current PDF both
returned complete HTTP 200 responses through existing bounded direct transport.
No API, CSV export, usable online-table embed, or 119th edition was found in
that checked index. This is a bounded observation, not proof that none exists.
Zyte was unnecessary because neither request was blocked.

The current PDF has 27 physical pages. It includes both chambers, published
current and prior Congress scores, action grids, source legends, and endnotes.
Physical page 6, printed pages 10–11, exposes an important distinction:
HRC's credited action can differ from the official recorded vote. The source
endnotes describe leadership exemptions and procedural changes of vote.
A reader must preserve HRC's results and reasons; official comparisons remain
downstream analysis.

## Structured page outcomes

The caller selects Gemini through the existing extraction API and supplies the
schema and prompt for the selected physical page:

```python
from spicy_docs.extraction import DefaultReader, DocumentExtractor, FullPage
from spicy_docs.extraction.gemini import Gemini
from spicy_docs.sources.scorecards.hrc_outcomes import (
    outcome_prompt,
    outcome_schema,
    validate_outcome,
)

number = 6
backend = Gemini(
    client,
    mode="structured",
    outcome_schema=outcome_schema(number),
    prompt=outcome_prompt(number),
)
extractor = DocumentExtractor(FullPage(backend), reader=DefaultReader(dpi=200))
for page in extractor.extract(source_pdf_bytes, media_type="application/pdf", pages=[number]):
    # Retain this full PageResult privately before evaluating source admission.
    outcome = page.content.observations[0].raw["outcome"]
    validate_outcome(number, outcome)
```

The schemas describe source records. Each member has literal identity fields,
ratings keyed by their source period labels, and results keyed by the publisher's
scored-item letters. Separate records retain scored items, requested actions,
source notes and result definitions. The output contains no panel labels,
coordinates, visual headers or anonymous arrays of cells. Reordering records
does not change their meaning.

Schema version `hrc-118-source-facts/3` adds a separate `vacant_seats` collection.
The original physical page 19 identifies New Jersey district 9 as `Vacant`, with
footnote 11, three printed `N/A` scores, and blank action cells. It is not a
member. Its source label, district, markers, ratings and keyed blank results stay
together without a fabricated person or party. Vacancy result cells use null;
they cannot become `N/A` or an action. Ordinary member party and result validation
remain strict. Earlier version-2 observations retain their original schemas and
provenance; they are not silently rewritten as version 3.

After generation, the validator checks unique source keys and required period
and item coverage. It also refuses unreadable results, unknown glyphs, discarded
party punctuation, model uncertainty, duplicate members and incomplete inspected
member scopes. An unlabelled state on a continuation remains null; the model
must not supply outside context. Source references stay literal; no official
member identifier or legislative identifier is invented.

Crops are an input technique. Their original source binding and `Raster`/`Box`
coordinates remain in private evidence, outside the outcome. A crop containing
only member data can call `validate_outcome(number, outcome,
member_grid_only=True)`; that scope does not qualify notes outside the image or
prove complete page or edition coverage. House source identity/result association
still needs qualification across its wide spread; generated geometry is not a
substitute for that evidence.
The structured backend's `additional_images` keyword can supply corresponding
identity and continuation crops together. The caller must retain their common
source-page binding and directly verify the resulting member/item associations.

Glyph output is an explicit transcription of the visible symbol: `●`, `○`,
`⊗`, `P`, or the printed `N/A`. It is not an inferred official action. The
source `^` legend identifies a House score even when the member's current row
appears in the Senate section. Table shaping preserves that historical chamber
context. The printed `NA` rating on physical page 20 remains unchanged in the
retained observation and becomes `N/A` in the native rating column. Parser
version `hrc-118-qualified-gemini/2` records this normalization. No percentages
or scores are calculated.

The existing Gemini backend retains the schema, prompt, generation settings,
original request and response, rendered image, and validated outcome. The HRC
probe uses that interface and retains all observations privately. Successful
schema validation proves response structure only. Source admission still
requires direct comparison against the rendered PDF, followed by complete
edition and historical-layout checks. Representative live results and transport
receipts were recorded in the SpicyRegs research directory named below.

## Earlier Docling diagnostics

The qualification probe used the existing SpicyDocs `DocumentExtractor` path
and compared its output with the original page render. It did not use a
separate PDF text parser or OCR engine.

| Existing extraction choice | Observation on physical page 6 |
| --- | --- |
| Docling with pinned OvisOCR2 | The header has 19 columns: member, three scores, and A–O. Member rows split party into an additional field but still have only 19 cells. They consequently preserve at most 14 of the 15 action cells; some contain an unexpected null. The original visibly contains every A–O action cell. The output also substitutes glyphs. |
| Default Docling, diagnostic configuration | Returns no table observations and omits the entire member grid. Several endnotes are mistranscribed. This run has not established pinned default-model identity and is not eligible for source-table admission. |

Neither earlier output supports complete member-to-action alignment. Those
observations remain refused; the reader selects only later observations whose
individual source facts passed complete direct readback. A successful HTTP
read, OCR process or repeated model answer does not establish transcription
fidelity. Missing cells are never filled from official votes. The older 111th
Congress layout remains a separate unqualified historical shape.

Hash-only receipts and a reusable probe were in the SpicyRegs research directory
`docs/research/scorecards/work/integration/hrc/`, deleted on 2026-11-11 and kept in
SpicyRegs' git history. Full PDF bytes, rendered pages,
model configuration, and extraction observations remain in the private corpus
at `~/Work/corpora/supply-2026-09-02/receipts/scorecards-hrc-2026-10-03/`.
