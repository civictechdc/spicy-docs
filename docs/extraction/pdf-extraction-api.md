# Extract PDF and image content through injected components

SpicyDocs exposes one page-streaming Python API for retained PDF and image bytes.
With no strategy, `DocumentExtractor()` uses Docling with **Apple Vision accurate
English OCR, Egret Large layout and TableFormer V1 accurate**, with normal cell
matching and full-page OCR. The default PDF reader renders at 300 DPI. Callers can
supply another strategy, document reader or recognition backend.
SpicyDocs owns these optional, reusable extraction adapters; DocSpec
continues to own document lifecycle, retained stages, retries and dataset execution.
This is a Python library API; it does not start an HTTP service.

For pypdf's exact embedded page strings, use the smaller
[page-text reader](../pdf-page-text.md). Its optional dependency and output stay
separate from the rendering and recognition backends below.

Dependency injection means passing these objects into constructors. There is no
global registry: a source-specific caller constructs the extractor it needs.

```mermaid
flowchart LR
    A[Retained PDF or image bytes] --> B[Injected reader]
    B --> C[Page strategy]
    C --> D[Native text]
    C --> E[Injected OCR or vision backend]
    D --> F[Page result]
    E --> F
    F --> G[Metadata]
    F --> H[Body blocks and raw observations]
```

```python
from spicy_docs.extraction import DocumentExtractor, FullPage, NativeText, NativeWithRegions, Box
from spicy_docs.extraction import DefaultReader, NativeOrOcr
from spicy_docs.extraction.ocr import RapidOCR, AppleVision, Tesseract, MLX, Docling, DoclingSettings
from spicy_docs.extraction.gemini import Gemini, GeminiClient

default = DocumentExtractor()  # Apple Vision + Egret Large + TableFormer V1; macOS.
native = DocumentExtractor(NativeText())
local_ocr = DocumentExtractor(FullPage(RapidOCR()))
apple_ocr = DocumentExtractor(FullPage(AppleVision()))
# Tesseract fast from Homebrew's tessdata, reading raw pixels without a PNG.
portable_ocr = DocumentExtractor(
    FullPage(Tesseract(tessdata_dir="/opt/homebrew/share/tessdata")), reader=DefaultReader(raw_rgb=True)
)
# Native text where sane, else Vision without language correction or a PNG.
body = DocumentExtractor(NativeOrOcr(AppleVision(language_correction=False)), reader=DefaultReader(raw_rgb=True))
local_vision = DocumentExtractor(FullPage(MLX.lighton()))
tables = DocumentExtractor(FullPage(MLX.glm(task="table")))
structured = DocumentExtractor(FullPage(Docling(settings=DoclingSettings(table_mode="accurate"))))

with GeminiClient(api_key=key) as client:
    regional = DocumentExtractor(
        NativeWithRegions(
            Gemini(client),
            regions={1: [Box(0, 0, 1, 0.15)]},
        )
    )
    thorough = DocumentExtractor(FullPage(Gemini(client, mode="multiturn")))
    for result in thorough.extract(pdf_bytes, media_type="application/pdf", pages=[1]):
        print(result.text)
        # Metadata, observations, rendered inputs and raw responses remain separate.
```

The same `extract` call accepts an image media type. A native-only strategy refuses
image input because an empty native layer would not establish an empty image.

## Install and configure

Install `[pdf]` for the default PDF/image reader and add the provider you use:
`[pdf,pdf-rapidocr]`, `[pdf,pdf-apple]`, `[pdf,pdf-mlx]`, `[pdf,pdf-docling]`, or `[pdf,pdf-gemini]`;
Tesseract needs `[pdf]` and the system libtesseract. See [installation](../installation.md). Apple Vision requires macOS; MLX requires
Apple Silicon. The MLX backend downloads the selected pinned model on first use.
Core imports and injected readers/backends require no rendering or model packages.

### Default and alternatives

Install `[pdf,pdf-docling]` for the default stack and the Docling RapidOCR
alternative. This pins the Docling version used in the comparison and installs its
OCR dependencies. Apple Vision requires macOS; selecting it elsewhere raises a
clear error. Choose RapidOCR explicitly on another platform. Add `[pdf-mlx]` for
the MLX alternatives on Apple Silicon.

```python
from spicy_docs.extraction import (
    DefaultReader,
    Docling,
    DoclingSettings,
    DoclingVlmSettings,
    DocumentExtractor,
    FullPage,
)

default = DocumentExtractor()
rapid = Docling(settings=DoclingSettings(ocr_engine="rapidocr"))
glm = Docling(settings=DoclingVlmSettings(model="glm-ocr"))
lighton = Docling(settings=DoclingVlmSettings(model="lightonocr"))
qwen = Docling(settings=DoclingVlmSettings(model="qwen2.5-vl-3b"))
ovis = Docling(settings=DoclingVlmSettings(model="ovisocr2"))
nu_content = Docling(settings=DoclingVlmSettings(model="nuextract3"))

# Select an alternative for the document, or use it in a per-page override.
alternative = DocumentExtractor(FullPage(glm), reader=DefaultReader(dpi=300))
```

RapidOCR keeps Egret Large and TableFormer V1. GLM-OCR, LightOnOCR-2-1B,
Qwen2.5-VL-3B, OvisOCR2 and NuExtract3 use Docling's full-page VLM pipeline
through MLX. NuExtract3 here uses its content-transcription prompt; the
structured JSON template experiment is a separate native-MLX route. The VLM pipeline
replaces separate OCR, layout and table recognition; its output does not claim to
have run Egret or TableFormer. Model prompts come from Docling's presets; the
OvisOCR2 and NuExtract3 prompts match the retained content-transcription runs.
The selected MLX weights and Egret revision are pinned to the retained comparison.
Each call retains its pipeline, effective options, model identity and raw output.
`DoclingVlmSettings.image_scale` defaults to `300/72` and sets both Docling's
VLM crop scale and pipeline image scale; each selected model uses temperature zero.
Retained runs require `model_identity`. Prepare and verify a pinned model before
building the extractor:

```python
settings = DoclingVlmSettings(model="ovisocr2", artifacts_path="/retained/docling-models")
identity = settings.prepare_artifacts(local_files_only=True)  # Omit the flag to download the pinned revision.
backend = Docling(settings=settings, model_identity=identity)
```

Preparation downloads only bounded model/config file types from the pinned
revision, copies configuration files into Docling's repo-named artifact directory,
and links weight files to the Hugging Face cache. For OvisOCR2 and NuExtract3,
it changes the nested `processor_config.json` image processor from
`Qwen3VLImageProcessor` to the tested `Qwen2VLImageProcessor` in the prepared
copy; it does not alter cached source files. An existing prepared directory must
match every expected file hash and file name or preparation refuses it. The
returned identity includes those hashes. Keep the cache available while using
linked weights. `local_files_only=True` requires the pinned snapshot to be cached.

The alternatives are explicit selections, with no automatic fallback chain.
Picture descriptions, chart extraction and code/formula enrichment remain off.
When supplying a strategy, the existing reader default remains 200 DPI; pass a
reader as above to compare at 300 DPI. Rendered PDF PNGs retain their DPI metadata.
For image input without DPI metadata, Docling assumes 72 DPI when applying its
OCR scale; that is distinct from a PDF rendered at a known resolution.

| Component | Caller controls |
| --- | --- |
| `DefaultReader` | `dpi`, `max_pixels`, `table_strategy` (`lines`, `lines_strict`, or `text`), `raw_rgb`, `native_zero_area`, `native_inhibit_spaces` |
| `DocumentExtractor` | strategy, reader, `max_input_bytes`, `tables`, selected pages, per-page overrides |
| `NativeOrOcr` | recognition backend, `min_chars`, `require_images`, injected `garble` rule, `normalize`, `native_geometry_fallback` |
| `RapidOCR` | injected engine or ONNX engine keyword options, including thread counts |
| `AppleVision` | accurate/fast recognition, languages, `language_correction`, `bands`, injected engine |
| `Tesseract` | pinned `model` (`fast` default, `best`), `language`, `tessdata_dir`, `page_segmentation_mode`, injected engine |
| `MLX` | Standalone model, revision, prompt, token limit, temperature, seed; `lighton()` and `glm(task=...)` supply saved defaults |
| `Docling` | `DoclingSettings` for standard OCR/tables, or `DoclingVlmSettings` for the MLX alternatives; image scale, timeout, export, injected converter identity and prepared model artifact identity |
| `Gemini` | injected generation client, model, single/multi-turn/structured mode, generation settings, prompts, structured outcome schema, covering strips |
| `GeminiClient` | credential, injected HTTP client, timeout, response byte limit |

`GeminiClient` closes only an HTTP client it created. `MLX.close()` releases its
references to the loaded model. Share a local engine across pages in one serial
worker; create separate instances for concurrent workers. Callers own injected
components and their cleanup. Iterate page results to exhaustion or explicitly
close the generator when stopping early.

`AppleVision` calls Vision through PyObjC, reusing one `VNRecognizeTextRequest` per
instance. It reads PNG bytes directly or, from `DefaultReader(raw_rgb=True)`, raw RGB
samples, which skip the PNG encode (52 ms a 200 DPI page) but leave 3 bytes a pixel in
a retained observation; Tesseract reads them too, other backends need PNG. The default
`language_correction=True` reproduces the earlier ocrmac text byte for byte; off is
about twice as fast at the same agreement with the native layer. Whole-page Vision
drops lines of tightly set type (a third of a dense GPO hearing page); `bands=3` reads
three horizontal strips, each reaching 2% of the page past a boundary, and keeps one
copy of a line both read, for 1.5 to 2 times the time. Strips can change a table's or
column's reading order. The merge prefers a strip's core detections, then detections
away from an internal edge. A possibly clipped edge detection is retained only when
no other strip has already supplied an overlapping line; proximity to an edge
alone does not prove a duplicate. This preserves recognized text, including possible
fragments, but cannot recover text Vision never emits. The configuration records
these settings, the macOS version and build and the request revision;
`require_reproducible_identity()` returns it,
refusing an injected engine or a host without Vision. Measurements: congressional-tech
`.cache/archive-release/investigations/pdf-text-{vision-path,native-or-ocr,census}-20261108`.

`Tesseract` runs libtesseract 5 in process through its C API (no Python package; the host
installs Homebrew `tesseract` or Debian/Ubuntu `libtesseract5`), one engine per instance,
LSTM only, reading PNG or raw RGB samples. It loads a pinned model:
`<tessdata_dir>/<language>.traineddata`, `tessdata_dir` defaulting to `$TESSDATA_PREFIX`,
read once, hashed and handed to the engine as those bytes. The default is `fast`
(tessdata_fast, which Homebrew installs); `model="best"` selects tessdata_best, which no
package installs. A missing or different file is refused with the file's path and its
upstream repository; one variant never stands in for the other. The `best` pin comes from
local copies and still needs checking against upstream. The identity records the settings,
the libtesseract and Leptonica versions, the host architecture and the model's SHA-256 and
size. It is per host, not portable: libtesseract does not report the SIMD kernel it chose,
so compare a sample before treating two hosts' readings as one version. A libtesseract
built with OpenMP (Debian's usually is) needs `OMP_THREAD_LIMIT=1` with one instance per
thread or process; Linux is unmeasured. It reads dense pages whole, so it has no bands. On
30 archive pages with `fast`, under load, it took 0.9 to 1.3 s a page against Vision's 0.4,
read 0.978 (median token agreement) of the native layer against whole-page Vision's 0.743,
and the census's typed references at 0.994 against Vision's 0.982; on a colour vote-board
screenshot it found 6% of the words to Vision's 94%. `best` took 2.2 times as long for no
measured gain. On forms, PSM 3 lost decimals and checkboxes in an earlier qualification
(`ocr-tesseract` in [PDF extraction choices](pdf-extraction-choices.md)). Measurements:
congressional-tech `.cache/archive-release/investigations/tesseract-backend-20261111`.

An ordinary extractor remains the document default; override only selected pages:

```python
extractor = DocumentExtractor(NativeText())
for page in extractor.extract(
    pdf_bytes,
    media_type="application/pdf",
    overrides={3: FullPage(MLX.lighton())},
):
    retain(page)  # Application-owned storage.
```

The [offline example](../../examples/pdf_extraction.py) demonstrates the same pattern
with an injected test backend and a known native document.

## Gemini page outcomes

Use `mode="structured"` when a source reader needs specific fields from a page.
Supply the desired JSON Schema and a prompt that defines literal values, blanks,
unknowns and page boundaries. The shared backend validates the returned shape;
the source reader still checks fidelity, row counts and cross-page relationships.

```python
schema = {
    "type": "object",
    "properties": {
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "member_text": {"type": "string"},
                    "score_text": {"type": ["string", "null"]},
                },
                "required": ["member_text", "score_text"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["rows"],
    "additionalProperties": False,
}
with GeminiClient(api_key=key) as client:
    backend = Gemini(
        client,
        mode="structured",
        outcome_schema=schema,
        prompt=(
            "Copy every visible member row on this page. Preserve score text "
            "exactly, including punctuation. Use an empty string for a visibly "
            "blank score and null for an unreadable score. Do not infer values."
        ),
        generation={"temperature": 0},
    )
    extractor = DocumentExtractor(FullPage(backend))
    for page in extractor.extract(pdf_bytes, media_type="application/pdf"):
        observation = page.content.observations[0]
        outcome = observation.raw["outcome"]
        retain(page)  # Caller-owned private storage, subject to source rights.
```

Structured mode requires an explicit prompt and a self-contained Draft 2020-12
schema. Local references are checked before a provider call; external references
are refused. The request includes `responseMimeType="application/json"` and
`responseJsonSchema`. The backend requires one candidate ending with `STOP`, then
strictly parses JSON and validates it locally. Duplicate keys, malformed or fenced
JSON, non-finite numbers, truncation and schema mismatches raise `ExtractionError`.
They never become successful empty pages.

The observation retains the parsed outcome under `raw["outcome"]`, the original
JSON text, complete request and provider response under `raw["calls"]`, effective
model/settings/prompt/schema, and the supplied raster in `images`. Failure details
retain the request, response where available, and configuration. Credentials are
scrubbed before remote diagnostics are retained. A schema does not establish
measured cell geometry: this mode emits no inferred `TableObservation` records.
The caller must finish every selected page and validate the source-defined scope
before treating an edition as complete; matching a schema does not prove that the
model copied every visible value correctly.

Structured recognition also accepts related detail images:

```python
observation = backend.recognize(identity_image, additional_images=(continuation_image,))
```

The optional keyword accepts at most seven additional `Raster` images. Other
modes refuse it before calling the provider. The caller explains the source
relationship in the prompt; the output schema still describes the desired data.
All supplied images remain in `observation.images`, in request order. The exact
request retains their bytes, and configuration retains each image's hash, size,
media type and original `Box`, including when provider output is refused. This
does not automatically align records or establish complete source coverage.

### Replay separated capture evidence offline

For structured OpenAI captures written by `tools/analysis/ocr_capture.py`, use
`spicy_docs.reading.ocr_observations.retained_capture_observation`. Supply the
exact retained bytes, the complete input `Raster`, and a caller-selected binding:

```python
from spicy_docs.reading.ocr_observations import retained_capture_observation

outcome, configuration = retained_capture_observation(
    observation_bytes,
    image,
    page_bytes=page_metadata_bytes,
    request_gzip=compressed_request_bytes,
    response_bytes=provider_response_bytes,
    plan_bytes=capture_plan_bytes,
    binding=selected_binding,
)
```

The binding contains `source_id`, `source_sha256`, `source_byte_size`, the
one-based physical `page`, and `plan` and `observation` pins with `sha256` and
`bytes`. Select those pins from retained evidence before replay; computing a new
pin for an edited observation does not establish its authority. The helper checks
the source/page membership and configuration in the pinned plan, linked file
identities, the compressed and decoded request, and actual PNG dimensions. It
then uses `OpenAI.prepare_request` and `OpenAI.recognize` with an offline replay
client to verify the exact request and parse the original response. The request
read is bounded by both the plan and the caller's `max_request_bytes`.

Receipt paths are recorded locators; the helper never opens them or makes a
network call. Restored request bytes can therefore be replayed without editing
the original receipts. Explicit provider failures, refusals, incomplete responses
and inconsistent observations fail. A replayed observation remains
`observed_unqualified`, with uncertainties and unreadable cells preserved and no
model geometry. Source-image fidelity, orientation, field meaning and page
coverage require separate review. Apply approved exact-field corrections through
`apply_reviewed_observation_fields` to a copy after replay. The existing
`retained_structured_observation` API continues to read nested Gemini evidence.

## Small interfaces, explicit choices

- `DocumentReader.open(bytes, media_type)` returns an owned document supporting
  page count and page access. The default uses PyMuPDF for PDFs and Pillow for images.
- A `Page` provides native blocks, a rendered image on demand and the number of
  images it draws. Native extraction does not render the page. Full-page and
  regional strategies render once per page.
- A `PageStrategy.extract(page)` produces blocks and separately retained observations.
  `NativeText`, `FullPage`, `NativeWithRegions` and `NativeOrOcr` implement it. An
  injected strategy can implement source-specific routing; built-ins never guess the
  best model.
- An `ImageBackend.recognize(image)` returns text, optional boxes, effective
  configuration and raw outputs. RapidOCR, Apple Vision, Tesseract, MLX, Docling and Gemini implement it.
  Gemini accepts an injected client; OCR backends retain their loaded engine across pages.

These interfaces are structural Python `Protocol`s. A new backend only implements
`recognize`; it need not inherit a base class or change the extractor:

```python
from spicy_docs.extraction import Raster, Recognition


class MyOCR:
    def __init__(self, client):
        self.client = client

    def recognize(self, image: Raster) -> Recognition:
        raw = self.client.read_image(image.data)
        return Recognition(raw["text"], {"backend": "my-ocr"}, raw)
```

When supplying blocks, their joined text must preserve the complete recognition
text. Backend boxes describe the supplied image; SpicyDocs maps them back to the
page. A model's region reference describes the image it inspected, not exact glyph
coordinates or proof that its transcription is correct.

`TextBlock.box` is a measured text location when a provider supplies one.
`inspected_region` states only which image region was examined. Whole-page model
output without measured geometry keeps `box=None`; Gemini strip references use
`inspected_region`. Observations also retain their `text_format`, processing
`issues`, and provider-stated tables. Reconstruction can consume these shared
blocks without a PyMuPDF dictionary; font/style data stays unknown where the
provider does not state it. Native PyMuPDF observations retain their style reader.

For a reviewed native layer whose ordinary words fragment into separate letters,
use `DefaultReader(native_inhibit_spaces=True)`. It applies PyMuPDF's
`TEXT_INHIBIT_SPACES` to the dictionary and, when selected, plain-text endpoint.
Explicit source spaces remain; spaces inferred from glyph positions are suppressed.
The native observation retains the resulting raw spans and records
`inhibit_spaces=True` in its configuration. Include that configuration in candidate
and checkpoint identity. The default preserves existing text and configuration.
Compare source pages and actual output before opting in: some PDFs depend on
inferred spaces to separate real words. This option does not repair explicit
letter spacing or incorrect source characters.

For inspection of a native layer with degenerate line coordinates, explicitly use
`DefaultReader(native_zero_area="plain_text")` with `NativeText()`. When a finite,
ordered zero-area line lies wholly inside the rotated displayed crop, the reader
selects PyMuPDF's separate plain-text endpoint. The dictionary endpoint can omit
text that the plain endpoint retains. Their strings remain separate: the selected
text is one `TextBlock` with `box=None`, in an observation whose id stays `native`.
No line coordinates are transferred to the plain text and no recognition runs.

The selected observation's `raw.native_lines` retains the line reading as ordinary
JSON-compatible values: its text, blocks, issues and original dictionary spans,
including visibility flags and coordinates. Its `native-zero-area-unlocated`
issues name the affected output and raw block/line indexes. `raw.plain_text` keeps
the independent plain endpoint's text; `raw.geometry` and `PageResult.metadata`
retain page rotation and crop geometry. `raw.strict_geometry_refusal` records
the first geometry error that strict extraction would raise. The selected observation
carries a `native-zero-area-plain-text` issue requiring comparison of those representations.

Every opted-in native observation records
`native_geometry={"zero_area": "plain_text", "version": 1}` in its configuration.
`representation="text"` identifies a selected plain reading; `"lines"` means no
degenerate line required that choice. Include the configuration in candidate and
checkpoint identity. Default `native_zero_area="refuse"` preserves strict behavior
and configuration. Off-page, inverted and nonfinite geometry remain refused.
Regional composition still refuses nonempty unlocated blocks before a provider call.

Preserved native text is not proof of visible or complete page content. Invisible
overlays, damaged fonts, missing source bytes, and content omitted by the native
reader need separate review. Compare the retained original's rendered page, raw
native observations and candidate text before accepting a candidate downstream.

Native text maps GPO's symbol-font glyphs by font (`extraction.font_glyphs`): `BGsddV01`
names a printed minus `¥`, its black brackets `ø`/`¿`, and more; two sibling fonts misname a
fraction, the euro sign and `æ`. The table is keyed on the subset-stripped span font, so a `¥`
from any other font passes through. GPO set its underscore with the same glyph as its minus,
smaller and below the baseline; that drawing, not the surrounding text, decides `_`. The raw
PyMuPDF spans keep the literal glyph; each page
records a `font-glyph-mapped` issue per rule and count, and `font-glyph-unresolved` for the
glyphs left as extracted (`Ø`, `◊`). `rendition_text(rendition="pdf")` carries the same counts,
per page, in `GpoCleanupRecord.font_glyphs`. A character whose code its simple font draws but
whose ToUnicode map omits (MuPDF then emits the code itself, as `#` for a Calibri "ti"
ligature) is an `unmapped-glyph-code` issue naming the line's index in `blocks`. Type0/CID
fonts are not checked, and a font whose `/Encoding` resolves the code is not flagged. Each
font's map is parsed once per document. Fixtures and the evidence behind every table entry:
`tests/fixtures/gpo_symbol_font/README.md`.

`NativeOrOcr(backend)` keeps the native text unless the page has no text layer, the
`garble` rule names a reason, or under `min_chars` (50) non-space characters remain on
a page that draws an image (any page, with `require_images=False`). Such a page is
rendered once for the backend; the rejected native observation stays first. The
observation supplying the text carries a `native-text-kept` or `native-text-replaced`
issue with the reason. The default rule, `control_characters`, flags control
characters other than tabs and line breaks, and U+FFFD; any function of the native
observation, such as a dictionary-word share, can replace it. `normalize` maps the
native text before the rule and the count; for GPO prints pass GPO normalization
(`normalize_gpo_pages`), because a page whose body is an inserted scan keeps a footer
of 50 or more characters. The page text itself stays native. The unmapped-glyph check
misses a Caesar-shifted layer: archive form 15943874 sets it in a CID font, which the
check skips, whose map omits lowercase and punctuation codes that MuPDF then emits as
characters. Passing the rule does not prove a native layer complete or correct.

Regional replacement preserves native provider order and inserts a region at its
first replaced native line. A region without a native anchor is appended in the
caller's selection order with a processing issue; geometric sorting does not
establish a multi-column reading order.

`DocumentExtractor` validates input size, media type and page selection before
recognition. It yields one page result at a time. Explicit per-page strategy
overrides support mixed PDFs without a registry, service container or second
processing framework. Optional dependencies are imported only when used.

The API holds the source bytes and one page result at a time unless the caller
collects results. Rendering and remote responses have explicit size bounds.
Multi-turn extraction retains each complete request and response; history storage
and transmitted image bytes grow quadratically with strip count, bounded to eight
strips. Native extraction makes no model calls; regional extraction makes one
backend invocation per selected region. Regional overlap checks are quadratic in
region count, capped at 64 per page; native-to-region checks are linear in native
blocks times region count. No automatic retries multiply that work.

Every result identifies original source bytes and page/frame number. Boxes use
normalized displayed-page coordinates with a top-left origin. Renderer metadata
records PDF rotation/crop geometry or image orientation; raw provider coordinates
remain available. Regional extraction keeps native text outside reviewed regions,
retains replaced native observations, and refuses overlapping regions or clipped
nonblank native lines. It does not vote competing amounts into source facts.

Multi-turn Gemini keeps the full conversation and raw continuation signatures:
full page, covering strips, then final JSON. References must name supplied images.
A malformed, truncated, refused or blocked response raises an extraction error
with retained diagnostic data; it is never converted to an empty successful page.
If a later region fails, the error retains the earlier regional observations and
the failed image. Credential scrubbing applies before retaining remote responses.
Credential refusals remain `CredentialRefusedError`. Input selection/configuration
errors raise `ValueError`; renderer and local SDK errors can propagate directly.
A yielded page is complete for its requested strategy. Earlier yielded pages do
not establish completion when a later page fails or the caller stops early.
Docling accepts only explicit `SUCCESS`. Partial, missing and unknown statuses
raise an extraction error with the available document, partial text and provider
diagnostics. Those observations remain useful failure evidence.
For the MLX alternatives, missing predictions, explicit incomplete stop reasons,
and a stream-event count above the requested token limit are refused with raw
evidence intact. The latter is a suspected token cap: Docling's MLX engine reports
an unspecified finish reason and counts a final stream event alongside tokens.
Conversion completion still does not establish transcription accuracy.
For the built-in full-page VLM alternatives, SpicyDocs converts the retained
Markdown through Marko's GitHub Flavored Markdown renderer and Docling's HTML
backend. This preserves HTML tables nested in lists. Pipe-delimited fragments
without a valid Markdown separator remain text, with `unstructured_pipe_rows`
in `raw.markdown_conversion.warnings`; they are not recovered table records.
Spans crossing HTML row groups and Markdown rows that would truncate or invent
cells raise an extraction error. Uneven HTML form rows remain observations, with
`ragged_table_rows` under `raw.markdown_conversion.table_warnings`; missing slots
remain unknown. Explicit empty headers and valid merged cells remain supported.

The conversion identity and package versions accompany each result. The exact
model response remains in `raw.pages`; `raw.upstream_document` and
`raw.upstream_text` retain Docling's original conversion, and `raw.document` and
`raw.text` contain the corrected conversion. Generated Markdown has no measured
cell geometry. Table adaptation errors retain the full provider response and
configuration, with the offending table under `table_error`.
Raw generated HTML, including `input` value attributes, remains intact. Generated
image filenames are text, not proof that an asset exists.

Source bytes remain caller-owned. SpicyDocs does not publish an extraction as a
source-native release, choose a source's default processor or establish financial
correctness. The [saved choices](pdf-extraction-choices.md) record the evidence
and quality limitations behind each backend.

## Retained OCR processing and qualification

The [remote qualification workflow](remote-qualification.md) adds Gemini and
OpenAI standard, Flex and Batch execution to the same reviewed-page harness.

Docling records effective pipeline and export options plus installed provider and
platform versions. Its default layout models can name mutable upstream revisions;
configuration recording alone does not pin those model bytes. Retained callers
must supply an explicit model-artifact identity, or an injected converter identity,
before using `require_reproducible_identity()`. The caller must verify that the
declared identity describes the artifacts actually supplied to the converter.

DocSpec's [OCR adapter](../../../DocSpec/docs/scanned-documents.md) connects these
observations to its existing retention, page segmentation and reuse facilities.
The adapter retains OCR evidence before generating searchable text; model calls
are not required to verify retained page mappings.

Use the [qualification command](../../tools/analysis/ocr_qualification.py) against
a pinned manifest before adopting an extraction choice. The
[included inputs](../../tests/fixtures/ocr_qualification/README.md) cover exposed
correspondence and a synthetic scan control. The command checks selected page
completion, exact text or declared phrases, reading order, and exact table cells.
It retains raw observations and timing separately, rejects changed input digests
and split leakage, and returns failure when any declared check fails. A passing
result covers the declared expectations only.

## Table geometry

Providers can also return tables directly in `Recognition.tables`, which travel
through their observation to `PageResult.tables` independently of `tables=True`.
Docling table cells retain stated headers and merged spans in `cell_details`;
their native provenance stays in `raw`. Geometry that has not been mapped and
qualified in displayed-page coordinates remains `None`. The `cells` matrix keeps
unknown/missing values as `None`, observed empty values as `""`, and merged-cell
text at its anchor. Consumers must inspect spans when expanding merged cells.
`tables=True` adds native PyMuPDF observations; it does not reconcile provider
tables or vote differing values into a source fact.

`DocumentExtractor(strategy, tables=True)` runs PyMuPDF's `page.find_tables()`
on each retained PDF page and attaches the result to `PageResult.tables`, a
tuple of frozen `TableObservation` records (`page`, `bbox`, `row_count`,
`column_count`, `cells` as a tuple of rows of cell text (`None` where PyMuPDF
finds no cell region at that position, not just an empty ruled cell),
per-cell `cell_boxes` in the same normalized displayed-page coordinates as
`TextBlock.box` (`None` at the same positions as `cells`), and `confidence`,
always `None` for PyMuPDF's table finder, which states none).
It is independent of `strategy` and never merged into `PageResult.text` or
`content.blocks`: B5 of `docs/research/closing-the-gaps-2026-09-19.md`
measured PyMuPDF's line-by-line native text destroying real appropriations
account rows (every label, then every amount, in column order), so a table
observation is the row PyMuPDF's own ruling found, or nothing -- never a
text-side guess folded back into the line-by-line output. `tables` defaults
to `False`; no existing caller's output or per-page cost changes.

```python
extractor = DocumentExtractor(NativeText(), tables=True)
for page in extractor.extract(pdf_bytes, media_type="application/pdf"):
    for table in page.tables:
        print(table.row_count, table.column_count, table.cells[0])
```

PyMuPDF finds a table only where the PDF carries a ruled grid, and reports
one row per ruled band, not one row per printed line: a committee report
often rules only a table's header, its whole account block and its total, so
one `TableObservation` row can hold many newline-joined account lines in one
cell rather than one account per row (see the pinned real-page test in
`tests/extraction/test_api.py` and its fixture's README). [The measured
row-recovery rate on two real committee reports](../sources/govinfo-bodies.md#table-geometry-recovered-from-the-pdf),
and the verdict on when reaching for it is worth the cost, are in the GovInfo
bodies doc. Native table detection adds no tables for image input or a PDF page
with no detected ruled table; provider-stated tables remain available separately.

The adapter checks cover known text/geometry, blank controls, raw output retention,
invalid responses, credential scrubbing and optional-import boundaries. Small live
and local smoke checks use retained FEC pages; their receipts are under
`~/Work/corpora/supply-2026-09-02/receipts/spicydocs-extraction-api-2026-09-14/`.
They check integration, not a new quality ranking or production throughput.
