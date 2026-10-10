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
