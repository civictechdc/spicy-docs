# HRC congressional scorecard qualification

HRC's original source is available. Page-specific Gemini outcome schemas and
validation are implemented in `scorecards.hrc_outcomes`; a complete PDF reader
has not qualified. There is no `hrc` reader in the adapter registry. Task
`ss-s50y` tracks implementation and qualification; source discovery and schema
validation alone do not establish accurate transcription or parser support.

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
appears in the Senate section. Later table shaping must retain that historical
chamber context. No percentages or scores are calculated.

The existing Gemini backend retains the schema, prompt, generation settings,
original request and response, rendered image, and validated outcome. The HRC
probe uses that interface and retains all observations privately. Successful
schema validation proves response structure only. Source admission still
requires direct comparison against the rendered PDF, followed by complete
edition and historical-layout checks. Representative live results and transport
receipts are recorded in the SpicyRegs research directory below.

## Earlier Docling diagnostics

The qualification probe used the existing SpicyDocs `DocumentExtractor` path
and compared its output with the original page render. It did not use a
separate PDF text parser or OCR engine.

| Existing extraction choice | Observation on physical page 6 |
| --- | --- |
| Docling with pinned OvisOCR2 | The header has 19 columns: member, three scores, and A–O. Member rows split party into an additional field but still have only 19 cells. They consequently preserve at most 14 of the 15 action cells; some contain an unexpected null. The original visibly contains every A–O action cell. The output also substitutes glyphs. |
| Default Docling, diagnostic configuration | Returns no table observations and omits the entire member grid. Several endnotes are mistranscribed. This run has not established pinned default-model identity and is not eligible for source-table admission. |

Neither output supports complete member-to-action alignment. A full source
snapshot must therefore remain refused; a successful HTTP read or OCR process
does not establish complete transcription. No ratings or action rows were
published from these observations. The older 111th Congress layout is a
separate unqualified historical shape.

The next admission step is reliable extraction of every score/action
cell, legend, and exception through the structured page path.
Only then should an explicit HRC parser check chamber boundaries, item headers,
member identities, endnotes, complete page inventory, and source cell fidelity.
The checked observations cannot be repaired by silently filling missing cells
or substituting official votes.

Hash-only receipts and a reusable probe are in the SpicyRegs research directory
`docs/research/scorecards/work/integration/hrc/`. Full PDF bytes, rendered pages,
model configuration, and extraction observations remain in the private corpus
at `~/Work/corpora/supply-2026-09-02/receipts/scorecards-hrc-2026-10-03/`.
