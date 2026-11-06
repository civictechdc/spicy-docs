# Qualify remote page extraction

Use the maintained `tools.analysis.ocr_qualification remote` command for Gemini
or OpenAI, with `standard`, `flex` or `batch` execution. All modes use the same
[reviewed manifest](pdf-extraction-api.md#retained-ocr-processing-and-qualification),
page renderer, recognizer and qualification scorer. A pass covers the declared
expectations; it does not establish every cell or character is correct.

Install the selected provider alongside PDF support:

```sh
uv sync --frozen --extra pdf --extra pdf-openai
# Or: uv sync --frozen --extra pdf --extra pdf-gemini
```

## Prepare without calling a model

Choose an explicit model. Model access and support for Flex, images, reasoning
settings and JSON Schema depend on that provider/model; provider refusals remain
failed observations. Supply generation settings using the provider's own names:
OpenAI uses `max_output_tokens` and `reasoning`; Gemini uses `maxOutputTokens`
and `thinkingConfig`. The harness does not translate reasoning levels between
providers or change the model on failure.

```sh
uv run --frozen python -m tools.analysis.ocr_qualification remote prepare \
  reviewed-manifest.json receipts/openai-flex \
  --provider openai --model gpt-6.1-terra --execution-mode flex \
  --prompt transcription.txt --schema page-schema.json --generation openai-settings.json
```

Omit `--schema` for literal text. With a schema, supply an explicit prompt and a
provider-supported JSON Schema; the same local validator checks the returned
outcome. OpenAI uses Responses `text.format` with `strict: true` and `store: false`.
Model-generated geometry is never manufactured by this adapter.

`prepare` reads only selected pages and saves the exact requests, source/image
hashes, manifest, model/settings, implementation files and runtime versions. Its
application bounds default to 200 page requests, 8 MiB per batch input, and
256 MiB total prepared inputs or collected results. These are harness resource
bounds, not provider maximums. A single oversized page refuses; choose an
explicit lower `--dpi` or larger `--max-batch-bytes` (at most 16 MiB). The request
images live inside the prepared inputs. Originals remain in their existing
archive and must remain accessible for qualification.

## Standard or Flex

```sh
uv run --frozen python -m tools.analysis.ocr_qualification remote run receipts/openai-flex
```

Use `OPENAI_API_KEY` or `GEMINI_API_KEY` in the environment, or supply `--env-file`
pointing to an existing credential file. Keys never appear in prepared inputs or
receipts. The command defaults to a 900-second request timeout; `--timeout`
changes it. The transport makes one attempt and records capacity errors without
silently changing tiers. Requested tiers and returned tier/usage information
are retained when the provider supplies them.

A resumed run reuses recorded responses and starts only untouched requests.
Every attempt has a durable intent. An interrupted request with no retained
outcome refuses automatic retry because it may already have incurred a charge.
Inspect the evidence before preparing an explicit new run for unsuccessful
pages. Earlier errors remain part of the record.

## Batch

Prepare another new directory with `--execution-mode batch`, then:

```sh
uv run --frozen python -m tools.analysis.ocr_qualification remote submit receipts/openai-batch
uv run --frozen python -m tools.analysis.ocr_qualification remote collect receipts/openai-batch
```

Gemini uses bounded inline batches; OpenAI uploads bounded JSONL inputs for
`/v1/responses`. Each batch has a retained provider ID. `submit` skips confirmed
submissions. `collect` polls once and never submits inference: exit `2` means
pending, `1` means terminal failure or failed expectations, and `0` means a
successful action. Completed reports are reused after verifying retained
results. Run from the frozen checkout/environment that prepared the requests.

Output order is irrelevant: exact request identifiers bind each response to its
page. Missing outputs, item errors, expired/cancelled jobs, refusals and incomplete
responses remain distinct in the retained evidence. A partly successful batch
cannot qualify as a whole successful run. Successful results pass through the
ordinary recognizer and scorer, including schema validation.

If a connection drops after submission, recover a known provider job without
creating another:

```sh
uv run --frozen python -m tools.analysis.ocr_qualification remote attach \
  receipts/openai-batch --index 0 --name batch_EXACT_PROVIDER_ID
```

Attachment checks the original input identity and job metadata. For an interrupted
OpenAI input upload, use `attach-file --index 0 --name file-EXACT_PROVIDER_ID`;
it downloads and compares the exact prepared bytes before allowing submission.
Keep the intent, errors and original upload/job responses together.

## Library API

`spicy_docs.extraction.openai.OpenAI` accepts an injected `OpenAIClient`, explicit
`model`, `mode`, `prompt`, `outcome_schema`, `generation`, image `detail` and
`service_tier`. Wrap it in `FullPage` and `DocumentExtractor`, as with Gemini.
Both recognizers expose `prepare_request(image)` for independent text or
structured page requests. Gemini also supports `service_tier="flex"` across its
existing dependent multi-turn workflow; independent batch requests do not use
that workflow.

The shared bounded HTTP transport uses the existing credential scrubber and
aborts on 401/403. No provider SDK or new runtime dependency is required beyond
HTTPX. The provider adapters implement only the documented request/job formats;
page handling, evidence retention and scoring have one shared implementation.

## Capture a larger explicit page selection

For processing pages that have no reviewed answer key, use
`python -m tools.analysis.ocr_capture prepare manifest.json output
--configuration configuration.json`, then `python -m tools.analysis.ocr_capture
run output --env-file /path/to/existing.env`. Capture uses the same recognizers,
credential scrubber and paid-request journal as remote qualification. It records
`observed_unqualified`; neither successful JSON nor complete page delivery claims
financial accuracy.

The manifest has `version: 1`, a nonempty `scope`, and `sources`. Each source
declares a unique filename-safe `id`, an `original` pin (`path`, bare-hex `sha256`,
`bytes`), `physical_pages`, and explicit increasing `pages`. The configuration
uses the remote recognizer fields: `provider`, `model`, `mode`, `prompt`, `schema`,
`generation`, `detail` and `service_tier`. Select `flex` explicitly. Prepare checks
the original bytes without rendering or inference; run opens a needed original
once per chunk and streams selected pages. Defaults bound the chunk, original,
raster, request and free-disk reserve. Callers schedule bounded chunks and own
the complete corpus inventory.

Use `prepare --max-request-bytes <bytes>` when a measured rendered request needs
a different bound. The limit applies to the uncompressed request JSON, including
its encoded image, and is frozen in the plan. An oversized page refuses before
submission; select a new output when changing the bound and retain the original
attempt. Raising this local limit does not change the provider's input limits.

Each exact request is retained once as gzip JSON. Complete provider responses
retain their separate journals; compact observations reference those originals
instead of copying encoded images. Resume validates page/request/response
identity and reuses closed pages without opening the original. Uncertain paid
requests still refuse automatic retry. Known failures stop that chunk and retain
unattempted pages as incomplete. A caller can select failed and unattempted pages
in a new explicit attempt; earlier attempts remain evidence.

Optional `--orientation orientation.json` names pinned `binary` and `osd_data`
files for Tesseract orientation detection. The original render hash, command,
output, suggested rotation, confidence, script and exact rotated input are
retained. A successful detector result is an automatic suggestion;
`orientation_resolved` remains false because the detector can choose an
upside-down image. A missing suggestion keeps the publisher render. Source
review must judge orientation independently. No model-generated word
coordinates are added. Remote retention or retirement of local staging belongs
to the caller; preserve exact request/response bytes and a verified restore path.

Official API references: [OpenAI Flex](https://developers.openai.com/api/docs/guides/flex-processing),
[OpenAI Batch](https://developers.openai.com/api/docs/guides/batch),
[OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[Gemini inference tiers](https://ai.google.dev/gemini-api/docs/optimization?hl=en),
[Gemini GenerateContent](https://ai.google.dev/api/generate-content?hl=en),
and [Gemini Batch](https://ai.google.dev/api/batch-api?hl=en).
