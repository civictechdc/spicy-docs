# GAO product pages

Capture exact HTML for named product IDs, preserving each page's one literal
publisher topic and capture metadata. This release covers those products,
not the GAO catalog or linked report files. It emits no attachment renditions.

## Scope and evidence

- The query contains only sorted, distinct `productIds`, at most 1,000.
  The [CLI](../cli.md#publish) accepts repeated `--product-id` values and requires
  `ZYTE_TOKEN` in the environment.
- Zyte raw HTTP capture is bounded to 8 MiB per HTML body and 1 GiB total HTML.
- A response must identify the requested GAO URL, have an accepted status and
  HTML content type, and contain valid UTF-8.
- HTML must declare exactly the expected canonical URL and one topic anchor
  within `views-field-field-topic`. Navigation links do not count.
- A page with **no** topic field is admitted only where its one publication
  block (`block--post-title-info`) states one readable date
  (`native.publication_date`); its record's `publisherTopic` is then `null`, the
  publisher's own silence, never a guessed topic (schema 1.1, policy 1.2,
  2026-10-03). Otherwise a missing topic is a refusal, not null.
- Duplicate fields, an empty field, nested labels, unsafe slugs, and incomplete
  markup refuse acquisition.
- A product id is GAO's own (`native.PRODUCT_ID_PATTERN`): lowercase letters and
  digits, then those, `-`, `.` and `,`. Older ids carry dots and a comma
  (`aimd-10.1.22`, `89545-o.m.`, `14508,-14803`), which the hyphen-only grammar
  refused until 2026-10-03 (schema 1.2); the product URL percent-encodes the id
  as GAO's own links do (`.../products/14508%2C-14803`). An id runs to 256
  characters (schema 1.3, round 6): a decision's page id is its listed numbers
  lowercased, up to 252 characters on the CIO-SP4 decisions.

Each deterministic ZIP contains canonical `manifest.json` and exact
`product.html`. Replay checks members, ZIP metadata, body size/digest, capture
facts, URL, and extraction, proving each requested product appears once with
no extras. Labels have HTML character references decoded and outer whitespace
trimmed; the original HTML remains inspectable.

## Read a decision page's caption

A legal decision's page prints the decision under "View Decision" with a
caption: "Matter of:", "File:" (every B-number the decision decides) and
"Date:" (the day GAO decided it, which the listing does not state).
`decision_pages.read_decision_caption(body, product_id=..., listed=...)` reads
both from the page's HTML (a captured page, or `product.html` from this
release's evidence ZIP), after checking the page's canonical link is the
product's. It reads the caption as GAO typed it -- a list run on to the next
line, hyphens typed as U+2011 or spaces, "July 3,2018", "Sept. 1, 2021" -- and
returns None for a page whose decision text has no caption (a letter, a
report, a decision posted only as a PDF). It refuses a caption that does not
read, and a File list lacking a number the listing named (`listed`), with the
reason on the error. Over the 2026-10-03 capture of every decision page, see
[decisions](../decisions.md#round-6-gao-cut-lists) for what it reads and refuses.

## Read a topic and its evidence

`SourceNativeReleaseReader.iter_records()` exposes `record.publisherTopic`
(`href`, `label`, `slug`), `canonicalUrl`, `requestedUrl`, `resolvedUrl`,
`htmlSha256`, and `htmlByteLength`. Any syntactically valid topic is preserved;
there is no RefSpec membership check or allowed-topic list.

After opening a release with its expected pin and accepted verifier identity:

```python
from spicy_docs.sources.gao.native import parse_gao_product_page_response

evidence = reader.record_evidence("gao-26-107693")
if evidence is not None:
    pack = reader.read_evidence(evidence["evidenceBlobRef"])
    response = parse_gao_product_page_response(pack)
    print(response["results"][0]["publisherTopic"])
```

This reads the selected successful observation's ZIP; the parser validates its
manifest and HTML. See [reader checks and bounds](../source-native-outcomes.md#inspect-record-evidence).

The [synthetic fixtures](../../examples/fixtures/gao/README.md) cover matching,
unexpected, and missing labels. Examples report exact input digests and retained
output references:

```sh
uv run --frozen python examples/offline_release.py --case matching
uv run --frozen python examples/offline_release.py --case unexpected
uv run --frozen python examples/offline_release.py --case missing
```

The first two publish and verify. The missing case reports the expected refusal
and retained target-body reference; unrelated errors still fail the example.
These fixtures do not establish live GAO availability. A literal label alone
establishes no requirement or applicability; any catalog filter or processor
belongs to the optional sibling DocSpec [D51 example](../../../DocSpec/docs/dataset-experiments-todo.md#d51).

## Diagnose a refused response

A failed URL, status, content type, UTF-8, topic, or markup check aborts acquisition.
During publication, `failedAcquisition` points to bounded exact target bytes in
the blob store, with canonical requested URL and failure stage. Inspect them
offline using [CLI recovery](../cli.md#output-and-failures); they form no partial
release or claim of source absence.

The same 8 MiB/page and 1 GiB/acquisition bounds apply to diagnostic retention:

| Condition | Evidence result |
| --- | --- |
| Fully received empty body | Exact zero-byte evidence |
| Oversize body | `response-byte-limit` or `acquisition-byte-limit`, with observed size; no truncated capture |
| No target bytes reached the adapter | `transport-unavailable` |
| Target data reflects a known transport credential | `credential-suppressed` |
| Unsupported fetch result | No captured body |

Diagnostic context contains target bytes, source-generated requested URL, fixed
media type, stage, and capture limit. It excludes Zyte provider JSON, auth headers,
and untrusted response URL/header metadata. Direct `iter_gao_product_pages()`
calls attach `refused_response` to the original exception in memory; the shared
publisher persists it and supplies failed-run references.

## A page that states no topic: GAO's bid protest annual reports

GAO's Bid Protest Annual Reports to Congress for FY2021-FY2025
(`gao-22-900379`, `gao-23-900462`, `gao-24-900538`, `gao-25-900611`,
`gao-26-900695`) answer HTTP 200 through Zyte with their canonical URL, one
heading and one Full Report link each, and no `views-field-field-topic` at all.
Their publication block states the product number and one unlabeled date
(`GAO-22-900379` then `Nov 16, 2021`), where other pages print `Published: Feb
15, 2017.`. Rule 1.1 admits them with a null topic, and
`product_metadata.product_page_metadata` reads the unlabeled date by the same
`publication_date` rule (`PRODUCT_PAGE_METADATA_RULE`,
`gao-qualified-page-heading-publication-block/2`). A page that states neither a
topic nor a date in either form, a date beside other text, another product's
number or a day that is no calendar day still refuses. Replayed over the 47
topic-bearing pages retained on 2026-08-22 and the five annual reports
(receipt `corpora/mcp-chaos-2026-10-02/round5/impl-E/gao/`, `replay.py`): the
47 read exactly as before, and the five read their title, their date
(2021-11-16, 2022-11-01, 2023-10-26, 2024-11-14, 2025-12-12) and their PDF.
On the keyless file host every online-report index and four of the five
product-id PDF paths answer `403`, which never establishes absence there; the
pages link numbered asset paths (`/assets/890/882727.pdf`) instead.

## Change and check

Owners: [`native.py`](../../src/spicy_docs/sources/gao/native.py) for capture/parsing,
[`profile.py`](../../src/spicy_docs/sources/gao/profile.py) for composition,
and [`zyte.py`](../../src/spicy_docs/sources/zyte.py) for transport, with
[`transport/zyte.py`](../../src/spicy_docs/transport/zyte.py) wrapping the same
adapter for any acquirer that takes an injected `httpx` transport.

```sh
uv run --frozen pytest -q tests/test_gao_product_pages_source_native.py tests/test_gao_source_native_cli.py tests/test_gao_refused_responses.py tests/test_zyte_transport.py
uv run --frozen python examples/offline_release.py
```

Keep field-versus-navigation fixtures: an arbitrary topic link does not prove
the publisher's topic field. The offline example reads verified records and
evidence through public APIs.
