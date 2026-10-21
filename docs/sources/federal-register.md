# Federal Register acquisition

Capture exact API responses for inclusive publication dates, then publish the
records from two matching consecutive crawls. The `observed-crawl` claim covers
that observation, not an authoritative publisher-wide snapshot.

## Scope and evidence

- Python requires `publishedFrom` and `publishedThrough`, as canonical
  `YYYY-MM-DD` dates. The [CLI](../cli.md#publish) uses `--since` and `--until`.
  Optional `presidentialDocumentType: "executive_order"` selects the publisher's
  `PRESDOCU` and `executive_order` filters; the CLI flag is
  `--presidential-document-type executive_order`. Without it, all document types
  remain in scope.
- Requests use the fixed HTTPS endpoint, declared fields, and bounded pages.
  Replay reconstructs the initial URL exactly. Cursor checks refuse off-host
  URLs, credentials, fragments, and unsafe shapes.
- Initial windows span at most 90 days. A response reporting at least 10,000
  results becomes retained, excluded probe evidence; acquisition splits the
  window and retries both halves. A capped one-day window refuses the run.
- Included windows must agree on counts, pagination, and observed records.
  At most three traversals are available to find two adjacent matching ones.
- Parsing rejects duplicate JSON keys, floats, unknown response fields, and
  malformed inventory. Each record's date must match its actual request window.
  Exact bytes remain available for excluded probes and discarded observations.
- EO predicates remain bound to every split window and cursor, including empty
  observations. Returned records must literally state `Presidential Document`
  and `Executive Order`; other subtypes become deterministic record failures.
  A consumer claiming complete accepted EO coverage must check those failures.

## Identity, diagnostics, and output

Identity is `(document_number, publication_date)`, encoded as `number@date` in
the wrapper. Original fields remain unchanged. Reused numbers on different dates
remain separate. Repeated observations collapse only when canonical record
digests agree; a substantive tie refuses publication.

| Condition | Result |
| --- | --- |
| Malformed Regulation Identifier Number (RIN) | Field diagnostic; original value retained |
| Classification failure or record outside its request window | Deterministic failure-ledger row; publication may succeed with zero accepted records |
| Invalid page evidence, unsafe cursor, or inconsistent coverage | Release refused |

Renditions list `body-html`, `body-xml`, `html`, and `pdf`. `body-xml` preserves
the publisher's `full_text_xml_url` with media type `application/xml`; it never
substitutes a constructed URL. Missing and explicit null fields remain distinct
in the source record, and both produce a null rendition locator. These rows
describe links, not downloaded bodies. The separate
[body API](federal-register-body-sources.md) prefers publisher XML, with direct
or MODS-resolved GovInfo HTML after XML 404/410. Callers can also require XML or
request HTML explicitly. Plain-text helpers supply locators only.
Stream admitted metadata with `SourceNativeReleaseReader` or export its public
table. See [output choices](../source-workflows.md).

Current policy `1.5` requests the fields in `native.DOCUMENT_FIELDS` and pins the rendition mappings; every
other field the API documents is excluded by name, with its reason, in
`native.EXCLUDED_DOCUMENT_FIELDS`, and a test holds the two lists to the API's
own `DocumentField` list. Source schema `1.3` adds `president` (a closed nullable
object with `identifier` and `name`), `disposition_notes` and
`executive_order_notes` (nullable literal text). Spelling, line breaks, empty
values and later history remain as observed; these notes do not establish
current legal effect. Publication-year selection does not imply signing year.

Admission and replay require these current versions and the canonical URL.
Earlier releases retain their original declarations and reader; the current
reader requires fresh acquisition instead of relabelling old bytes. The public
Parquet schema `1.2` / projection `1.3` keeps the compound identity and earlier
columns, adding `president_json` and the two literal notes. `president_json`
distinguishes a missing field (SQL NULL), JSON null and an empty object. The
notes columns preserve empty text; missing and null both map to SQL NULL while
the raw source record distinguishes them. The XML link remains in source
records and rendition rows. Read the
[identity and field decision](../decisions.md#federal-register-identity-and-fields-version-separately)
before changing either.

The retained [EO fixtures](../../tests/fixtures/federal_register_documents/README.md)
ground the history types, publisher cursor and empty-window shape. They are
bounded observations, not a complete year qualification. Proclamations and
memoranda can appear in unfiltered metadata and the existing `PRESDOCU` body
reader; this explicit filtered scope does not qualify those collections or
acquire their separately excluded numbering fields.

## Change and check

For publisher lists, use the separate [agency/code readers](federal-register-reference.md)
and [topics reader](federal-register-topics.md). They retain source observations;
joining them to documents or reconciling vocabularies stays with the consumer.

Owners: [`native.py`](../../src/spicy_docs/sources/federal_register/native.py)
and [`profile.py`](../../src/spicy_docs/sources/federal_register/profile.py).
Use the first check for URL, pagination, or coverage changes; use the second for
identity changes:

```sh
uv run --frozen pytest -q tests/releases/test_acquisition.py tests/test_federal_register_request_window.py
uv run --frozen pytest -q tests/releases/test_selection.py tests/releases/test_reading.py tests/test_federal_register_public_table.py
uv run --frozen pytest -q tests/test_replay_federal_register_release.py tests/test_acquisition_policy_history.py tests/test_release_schema_bundle_history.py
```

Use small captured or explicitly synthetic responses. Keep replay independent
of the live fetcher.
