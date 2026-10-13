# Replay publisher catalog metadata

`spicy_docs.sources.source_catalog.parse_metadata` reads one retained metadata
response into a `spicy-source-discovery` version 1 document. It preserves
collections, routes, advertised items, scoped observations, period assertions
and errors. Storage, source selection, planned destinations and cross-route
identity decisions belong to the caller.

Select `dcat` for DCAT-US 1.1, DCAT-US 3.0 and the Legislative Branch Data Map.
The reader accepts their shared dataset/distribution fields and retains native
objects, including extensions, object-valued `landingPage`, and `conformsTo`.
This is field reading, not full schema conformance validation. Missing IDs,
invalid entries, repeated identities and missing distribution URLs remain
errors with the original entry and its position.

Other selectors are `govinfo-bulk`, `sitemap`, `courtlistener`, `s3` and
`ecfr-titles`. S3 and CourtListener reuse the maintained listing readers. S3
requires the selected bucket and prefix. GovInfo bulk refresh sends
`Accept: application/json`; an HTML response is a parse failure, not an empty
inventory. No selector follows listed URLs or downloads datasets.

Collection and route IDs depend on the namespace and native identity. A
distribution uses its stated ID or a canonical parsed-field digest; separate
distributions can share a landing page. Exact repeated distributions retain
their original positions as aliases. Access/download roles remain distinct
routes. Each capture has
a separate observation ID based on URL, decoded digest and original capture
time. Item IDs stay stable while `version_id` identifies the metadata capture
version; it does not prove downloaded item content. Series and service
relationships appear in `relationships`, `native_type` and `access_service`.
Exact bytes remain the authority for XML structure and JSON number
spelling; parsed raw fields and XML are retained beside normalized fields.
The caller retains compressed-storage pins separately from decoded-byte pins.

Every observation remains scoped to its selected page or query. A terminal S3
page is not a collection-wide completion assertion. Truncated listings retain
their continuation token and `partial` state. Publisher `temporal` values
remain literal period assertions; absent covered periods remain `unknown`.
eCFR currency dates, sitemap modification dates and CourtListener filename
snapshot dates do not establish covered periods. Delivery method, lifecycle,
custodian and content behavior remain separate fields. No parser prefers a
modern route or declares routes equivalent.

Run an offline replay with the original decoded digest and capture time:

```sh
uv run --frozen python -m spicy_docs.cli.source_catalog replay \
  --kind dcat --namespace fec --url https://www.fec.gov/data.json \
  --capture /path/to/fec.response.gz \
  --sha256 d709101fe6c31d362047a613b5ecb8448b94439cb290101cb13062272da92b10 \
  --observed-at 2026-10-09T23:06:29.209764+00:00 \
  --content-type application/json --output /path/to/discovery.json
```

Before requesting new metadata, inspect the canonical corpus catalog and its
retained capture manifests. Reuse the required version when its decoded hash
matches. The October 9 research bundle under
`../../corpora/spicyregs/metadata/catalog-research/20261009/` supplies original
times, media types and pins in `publisher-probes.json` and `manifest.json`.
These are observations from that date, not current publisher availability.

## Bounded Data.gov v4 search metadata

Use `datagov-v4` to answer which official datasets a selected federal search
advertises and which original distribution and harvest-record links it supplies.
It uses the same DCAT field mapping as agency inventories. The reader visits
`results[].dcat` directly; it does not manufacture a new `data.json` response or
attach the original response hash to synthesized bytes. The observation keeps
the complete parsed API response and its actual byte hash. Collections retain
their DCAT fields, source position and original catalogue record, including
organization and harvest links.

The selected URL must be the HTTPS v4 `/search` route, include
`org_type=Federal Government`, a nonempty `q` or `org_slug`, and explicit
`per_page` from 1 to 100. This pilot range and the 1 MiB response bound are
runaway guards, not publisher API limits. Supported parameters are `q`,
`org_slug`, `org_type`, `per_page`, `sort` and `after`; repeated parameters refuse.
The parser checks result organization scope, response size, sort and cursor.
It retains a continuation as `partial`, and never follows it. A terminal empty
page is `requested-empty`; neither state proves a complete or stable inventory.
Collection IDs include the catalogue namespace, organization ID and native
dataset identifier. The bare identifier is preserved; cross-provider matching
with held agency inventories remains an explicit downstream decision.

Offline replay requires `--receipt` as well as the original URL, time and hash.
The JSON receipt records `url`, `resolved_url`, `observed_at`, `sha256`, `bytes`,
`content_type`, `status_code`, `method`, `content_encoding`, and `complete`.
The command checks those values against the selected input. A complete failed
HTTP response may be replayed as error evidence, never as advertised datasets.
An incomplete receipt refuses. When adapting an older acquisition receipt,
retain it unchanged and record its digest beside the new field mapping; do not
invent missing HTTP or completeness facts.

```sh
uv run --frozen python -m spicy_docs.cli.source_catalog replay \
  --kind datagov-v4 --namespace datagov \
  --url 'https://api.gsa.gov/technology/datagov/v4/search?org_slug=gsa&org_type=Federal+Government&per_page=10' \
  --capture /path/to/response.json --receipt /path/to/response.json.receipt.json \
  --sha256 ORIGINAL_RESPONSE_SHA256 --observed-at ORIGINAL_CAPTURE_TIME \
  --content-type application/json --output /path/to/discovery.json
```

A requested refresh uses `refresh` and a new capture destination, with
`--api-key-file /path/to/private.env` (default variable `DATA_GOV_API_KEY`,
overridable through `--api-key-name`). The shared bounded HTTP client sends the
key in `X-Api-Key` and allows one attempt. It never retries a refusal or follows
distribution, harvest or continuation links. Keyed failures retain a scrubbed
reason rather than potentially credential-bearing response bodies. Successful
captures receive a complete replay receipt. No live request is needed to replay
held metadata. See the [publisher's API documentation](https://resources.data.gov/catalog-api/).

The library API remains `parse_metadata(..., kind="datagov-v4",
retained_capture=capture, sha256=original_pin)` and
`refresh_metadata(client, url, kind="datagov-v4", namespace=..., api_key=...)`.
The caller retains the capture, which must agree with the supplied body, URL,
capture time and media type. The refresh client must disable refusal-body
retention. Neither API changes source selections, table lineage or publication.

## Explicit refresh

For a caller-selected refresh, use the same command with `refresh` and a new
`--capture` destination. Refresh makes one bounded HTTPS request through
`BoundedHttpCapture`, writes original response bytes and a receipt, then writes
the discovery document. It refuses an existing capture destination. An
acquisition failure writes its reason and retains bounded refusal evidence
through the shared refusal writer. The
library `refresh_metadata` accepts an existing bounded client and returns the
capture alongside parsed facts so the caller can retain it. Neither command
changes the source registry or runs a pipeline. Parsing errors give exit code 1
and remain in the output. Credentials are scrubbed from normalized fields;
exact source captures belong in private evidence storage.

`govinfo_granule_metadata(page, namespace=..., package_id=...)` converts one
retained `JsonPage` from `GovInfoDiscoveryReader.granules` into the same discovery
format without transport or traversal. Use the namespace
`govinfo:package-granules:<package_id>`. The converter checks the selected
package URLs, successful JSON GET capture, exact body/page correspondence,
count, continuation and native identifiers. The caller still pins the retained
capture externally. No new generic parser kind or CLI command is added.

Collection, route, item and capture-version identities follow the retained
GovInfo granule adapter's native identity rules. Unknown fields and literal
advertised links remain metadata; no linked body is fetched. Integral decimal
numbers keep their exact numeric meaning as integers in discovery JSON. The
converter bounds expanded integral digits before conversion using Python's
default integer serialization limit. It explicitly refuses fractional numbers before admitting items because
this output path has no lossless fractional-number encoder. Exact original
bytes remain retained by the caller; no silent rounding or numeric-to-string
conversion occurs.

Even a terminal or empty page remains `observed-page` with
`enumeration_complete`, `inventory_stable` and `removal_eligible` false. A
separately pinned traversal proof supplies any selected-walk evidence. This
converter establishes no annual XML, historical equality, publisher stability,
source absence or baseline retirement. Existing retained snapshots are not
rewritten; selecting new converter output remains a separate caller decision.
