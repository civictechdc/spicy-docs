# Retained Census geography lookups

The geocoder reads one bounded official address or coordinate response, keeps the
complete original, and records a supported geography result or an explicit reason
why it cannot establish one. ACS estimate ingestion is independent.

The supported routes are `geographies/onelineaddress` and
`geographies/coordinates`, with exact benchmark `Public_AR_Census2020` and vintage
`Census2020_Census2020`. Supply both explicitly. Moving `Current` aliases, other
version pairs, batch CSV, `addressPR`, ZIP-only inputs and ZIP-centroid assignments
are outside this qualification. The response must echo the selected input and
version names. Each response is bounded to one MiB; there is one HTTP attempt per
operation. A failed attempt requires an explicit caller retry.

The official [API guide](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)
defines coordinates as longitude `x` and latitude `y`. Address points are calculated
along address ranges. Preserving native decimal precision does not establish
surveyed or rooftop accuracy, and a 2020 layer does not establish current districts.

## Capture, retain and replay

Use `GeocoderSelection` and `GeocoderAcquirer` from
`spicy_docs.sources.census_geocoder`. Coordinate inputs must be literal decimal
strings, so they never pass through binary float. The `retain` callback receives
the complete `CapturedBodyResponse`; SpicyRegs supplies `CaptureEvidence.capture`
so originals and acquisition receipts use the central raw archive. Transport and
access failures raise with available refusal evidence; they never become unmatched
records. Credential/access refusals follow the existing retention policy.

```python
from spicy_docs.sources.census_geocoder import GeocoderAcquirer, GeocoderSelection

selected = GeocoderSelection(
    "onelineaddress",
    "Public_AR_Census2020",
    "Census2020_Census2020",
    address="2180 Milvia St, Berkeley, CA 94704",
)
with GeocoderAcquirer() as client:
    outcome, capture = client.acquire(selected, retain=retain_original)
```

`lookup_record(selected, capture)` maps already-retained bytes without network
access. It preserves original input, complete response text, response digest,
observation time, candidate pointers and exact native coordinate strings. Source
codes remain strings. Unknown geography attributes, numeric tokens, nulls, empty
strings and empty arrays/objects survive in the original response. Known
state/county/tract/block components are checked against native GEOIDs. Unsupported
shapes or changed identities refuse assignment.

| Outcome | Meaning |
| --- | --- |
| `matched` | One supported candidate has returned geography rows. |
| `unmatched` | Native empty address match array or empty geography arrays/object. This is an observation, not proof of absence. |
| `ambiguous` | Multiple supported address candidates or multiple state/county/tract/block memberships; every native candidate remains separate and none is chosen. |
| `conversion_failed` | A returned address candidate has a malformed or out-of-range native coordinate. Complete source bytes remain; no assignment is emitted. |
| `refused` | Unsupported/incomplete response, mismatched input/version, changed native code meaning, or a retained non-success response. Read the reason. |

`retained_page` and `geocoder_scope` in `census_geocoder_profile` bind the selection,
response metadata and original body in a bounded deterministic ZIP. Publish that
page through `SourceNativeReleasePublisher(GEOCODER_PROFILE, ...)`, passing
`SourceNativeReleaseBuild(query_scope=geocoder_scope(...), ...)`. The existing
`SourceNativeReleaseReader` independently replays and checks the exact retained
response, scope and hashes. Pin its artifact and verifier implementation explicitly.
The source profile is also exported by `spicy_docs.source_native.profiles`.

Refresh means an explicit new capture of the same selection, followed by a new
release and candidate generation. Replaying a retained release performs no HTTP
requests. Source-record identity follows the complete selected URL; refreshed
responses have separate release pins and observation times. Scheduling, persistent
cache lookup and public selection remain the caller's responsibility.

## Reuse decision and qualification

Inspected `fitnr/censusgeocode` at
[`c252def591108c56b4134deb1f4f2364777ccd31`](https://github.com/fitnr/censusgeocode/tree/c252def591108c56b4134deb1f4f2364777ccd31).
Its [license](https://github.com/fitnr/censusgeocode/blob/c252def591108c56b4134deb1f4f2364777ccd31/LICENSE)
is GPL-3.0. Its client defaults use moving versions, decode JSON through the
requests client, and batch processing converts coordinates and suppresses selected
conversion errors. Those behaviors do not meet this reader's evidence and precision
requirements. No code is copied and no dependency is added. This module maps the
official single-record JSON using maintained `SourceAcquirer`, bounded decimal JSON
reading, refusal handling and the source-native publisher/replayer.

The local 2026-11-13 cohort includes a genuine Berkeley structure address and
nearby coordinate, plus native unmatched address and ocean-coordinate responses.
The originals were visually reviewed completely. Both matches return Alameda
County `06001`, with different tracts/blocks. Synthetic controls separately prove
ambiguity, conversion failure and malformed/refused behavior. See the lane's
`VISUAL-REVIEW.md`, `HANDOFF.md` and exact release pins under
`output/source-completion-20261113/lanes/census-geocoder` in the stack workspace.
This bounded local qualification does not establish national completeness or public
delivery.
