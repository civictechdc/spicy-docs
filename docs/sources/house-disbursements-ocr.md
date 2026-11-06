# Read selected scanned House pages

## Reuse reviewed structured observations

`reading.ocr_observations.retained_capture_observation` replays separated retained
OpenAI capture records offline through the maintained request builder and response
parser. After that verification,
`reading.house_disbursements_observations.read_house_ledger_observation` maps an
independently reviewed complete row/cell selection into the existing House fields.
It shares scalar date/text normalization with the native House reader and exact
money parsing with the maintained expenditure schema.

The field-role qualification binds raw and corrected outcomes, original/image
identity, the report period, corrections and source-review evidence. Every table
row and cell must be accounted for in order. Payments, summaries and totals retain
distinct roles. Empty observed cells remain different from absent or spanning
cells; the latter have no independent raw field value.

An independently reviewed predecessor can resolve a printed `DO` through the
native reader's `printed-ditto-payee` operation. A row's optional `payee_witness`
binds its exact source/page/table/row target, predecessor name and original-page
locator. Its proof pins must also appear in the qualification's `review_evidence`
so the host retains and verifies them. The normalized payee gains the witnessed
name and an audit; both observations and the raw field retain `DO`. Blank payees
remain blank. This route requires a predecessor in the same original. A
same-page witness must match the bound explicit payee and pass through only
ditto rows in the same account/program/category. The reader does not carry names
between selected observations.

This reading retains `reviewed_fields_with_unresolved_text_or_context`.
Unreviewed continuity and text remain explicit. Reviewed context removes only
the corresponding missing-context flags; it does not qualify all page text.
The reader creates no native word indices, line numbers or geometry, and does
not apply native page/line-specific date repairs to model rows.

`spicy_docs.reading.house_disbursements_ocr` links retained OCR readings to
measured source rows. It uses the existing extraction API, image crop helper and
PDF grid line grouping. The caller owns original capture, page selection,
orientation, backend configuration, resource limits and evidence retention.

The bounded offline qualification is in
[`tests/fixtures/house_disbursements_ocr/provenance.json`](../../tests/fixtures/house_disbursements_ocr/provenance.json)
and [`tests/test_house_disbursements_ocr.py`](../../tests/test_house_disbursements_ocr.py).
It includes historical details, signed credits, repeated identical payments and
the updated-summary addendum. It does not qualify a whole-corpus OCR run.

## Use the maintained extraction API

Supply a correctly oriented `Raster`, an exact original PDF SHA256 and its
physical page number. A complete Apple Vision observation provides measured
text-run boxes; these are not individual word or character positions.

```python
from spicy_docs.extraction import DocumentExtractor, FullPage
from spicy_docs.extraction.ocr import AppleVision
from spicy_docs.reading.house_disbursements_ocr import (
    HouseOcrView,
    plan_house_disbursements_ocr,
    read_house_disbursements_ocr,
)

(geometry_page,) = DocumentExtractor(
    FullPage(AppleVision(recognition_level="accurate", languages=("en-US",))),
).extract(image.data, media_type=image.media_type)
plan = plan_house_disbursements_ocr(
    image,
    geometry_page.content.observations[0],
    source_sha256=original_sha256,
    source_page=physical_page,
)

# `backend` is an explicitly configured, retained extraction backend. The
# qualified GLM recipe uses DoclingVlmSettings with pinned local model assets.
extractor = DocumentExtractor(FullPage(backend))
views = []
for region in plan.regions:
    (page,) = extractor.extract(region.raster.data, media_type="image/png")
    views.append(HouseOcrView(region, page.content.observations[0]))

result = read_house_disbursements_ocr(plan, tuple(views))
```

The planner derives numeric columns and row bands from actual observations and
retains the header witnesses. It selects the full image when it fits the pixel
bound. Larger pages use complete observed row bands. A crop that would cut a
measured block grows to include it; a growth that exceeds the bound refuses.
Extra context may appear in more than one crop, but selected financial row IDs
remain separate from crop contents.

The default region bound comes from the pinned campaign's measured GLM reads.
Image-scale changes can increase the backend's working image size; callers must
admit the scaled dimensions and measured memory separately. The planner does
not load a model, schedule a run or authorize a broader selection.

## Read observations and unresolved results separately

`result["associations"]` keeps the measured source blocks, literal model line,
model configuration/input/response hashes, source column, candidate witnesses
and source-heading context. GLM text remains unplaced; `model_box` and
`model_geometry` remain `None`. The measured boxes refer to the original
geometry observation, not invented model word positions.

Association requires unique content witnesses inside the actual selected crop.
Model line order and occurrence counts never break a tie. Duplicate accepted
model readings for one source row are refused. The result also retains every
unmatched model financial line, every unmatched source financial row and the
complete raw backend observations. Thus missing readings, ambiguous readings
and extra repeated context remain different outcomes.

Category context is accumulated once in measured page order. A known category
heading with a one-letter recognition error can use an exact model heading only
when both identify a unique heading inside the same measured region. The result
keeps the original observed literal, its box and the unplaced model evidence.
For example, the retained equipment fixture has measured text `EOUIPMENT` and a
model heading `EQUIPMENT`. Missing or ambiguous corroboration closes the prior
category and records `source_category_context_unread`, rather than assigning the
previous category to the following purchases.

For a repeated identical payment, `house_ocr_witness_region(plan, row_id)` makes
a crop tied to that one measured occurrence. It refuses a crop that intersects
a second monetary row. Read the crop through the same extraction API and supply
the resulting `HouseOcrView` beside the earlier views. The original ambiguous
reading remains in the result.

Missing amount headers yield `unqualified_amount`, and missing account headings
yield `source_account_context_unread`. This module does not infer a previous
page's account, column role or century. Office totals have office-level scope;
`nearest_program_heading` preserves visible context without asserting narrower
program membership. Updated addendum summaries remain summaries, not extra
payments.

## Bind manual transcription to its exact source

A narrow field crop can be selected with
`house_ocr_witness_region(plan, row_id, block_index=...)`. If recognition still
fails, an explicitly authorized manual transcription can be supplied through
`manual_transcriptions`. It must bind all of the following:

- Original PDF SHA256, physical page, oriented image SHA256 and measured row box.
- Accepted row and literal field, narrow witness view and exact crop SHA256.
- Exact original model text and its response hash, previous field value and
  corrected text.
- `method="manual_review"` and the SHA256 of an independently reviewed receipt.

The caller verifies and retains that independent receipt; a hash by itself does
not prove review. The reader checks that the binding matches its actual source,
view and previous value. It refuses mismatched or repeated corrections.
`literal_fields` contains the reviewed value; `model.parsed.fields`, raw model
text and `manual_transcriptions` preserve what recognition produced and how it
changed. This is a source-specific manual repair, never a generic punctuation
or `D0`-to-`DO` rule, and it must not count as automatic recognition success.

The retained fixture omits only `raw.upstream_document`, which repeats large
raster bodies. Every complete response remains identified by its campaign pin;
all fields used by this adapter, source images and original geometry survive
in the offline replay.
