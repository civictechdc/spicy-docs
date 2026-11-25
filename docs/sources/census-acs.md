# Retained ACS county observations

The Census American Community Survey (ACS) reader captures selected five-year
estimates, margins of error and their annotations for one vintage and either one
state (`"10"`) or nationwide (`"*"`) across counties (`geography="county"`) or
congressional districts (`geography="congressional district"`). It preserves
source strings and JSON nulls before any numeric interpretation. Downstream
applications own units, suppression meanings and comparisons.

The first intended comparison is the 2024 ACS five-year release for Delaware,
using `B01003_001E/M/EA/MA` (population) and `B19013_001E/M/EA/MA` (median household
income). The [2024 release page][release] identifies the 2020–2024 period; the
[2025 schedule][schedule] still lists the next five-year release as pending at
the October 2026 qualification. Variable metadata, annotation guidance and the
[independent Delaware county roster][counties] were checked. Real estimate
capture and comparison remain unqualified until a configured Census API key is
available; the local workflow checks use explicitly synthetic values.

## Existing workflow

Use `AcsSelection(2024, "10")` and `AcsAcquirer(api_key=...)`. The caller obtains
the key from `CENSUS_API_KEY` or the existing `read_api_key` helper, never a
literal command argument or evidence field. Census [requires a key for data
queries][keys]. The adapter attaches it only at dispatch to the official HTTPS
API. Captures retain the public request URL. Credential refusal stops the
operation; an echoed credential is excluded from success and failure evidence.

```python
from spicy_docs.sources.census_acs import AcsAcquirer, AcsSelection
from spicy_docs.sources.census_acs_profile import ACS5_COUNTY_PROFILE, acs_scope, retained_page

selection = AcsSelection(2024, "10")
with AcsAcquirer(api_key=api_key) as client:
    captures = client.acquire(selection, retain=retain_capture)

page = retained_page(selection, captures)
query_scope = acs_scope(selection, captures)
# Pass [page] and query_scope to SourceNativeReleasePublisher.publish with
# ACS5_COUNTY_PROFILE, the caller's real Producer, destination and blob store.
# Read with SourceNativeReleaseReader and the returned exact artifact pin.
```

`retain_capture` persists each completed response and its descriptor before the
next request. A later refusal leaves useful captures but produces no partial
county release. For offline replay, supply the exact retained
`CapturedBodyResponse` objects to `retained_page`; no credential or network is
needed. The maintained release publisher and verifier check a bounded evidence
ZIP containing every metadata/data response. The release reader returns records
and their evidence references through the ordinary source-workflow API.

Each record carries `dataset`, `vintage`, `geography`, literal `state`, `county`
(or `congressional_district`), `name` and `geo_id`; `values` contains the
requested raw cells. `variables` keeps each selected variable's complete native
metadata. `value_sources` binds each cell to its public request URL, exact
response SHA-256, observation time and zero-based column/one-based data-row
indices. `metadata_sources` binds the corresponding variable object and JSON
pointer. The source identifier is `{vintage}:{state}:{county}` (profile scope
`census-acs5-counties`, `ACS5_COUNTY_PROFILE`) or
`{vintage}:{state}:{congressional_district}` (profile scope
`census-acs5-congressional-districts`, `ACS5_CONGRESSIONAL_DISTRICT_PROFILE`).

Congressional district `GEO_ID` values follow Census summary level `500` with the
two-digit Congress session suffix (`5001800US...` for the 118th Congress in
2022–2023 ACS5, `5001900US...` for the 119th Congress in 2024 ACS5), and
district codes include `"00"` (at-large), `"01"`–`"53"`, `"98"` (DC/PR
delegate/resident commissioner), and `"ZZ"` (undefined districts). Response
payloads are capped at `MAX_BYTES = 5 MiB` to cover nationwide 48-variable
county tables while preserving explicit upper bounds.

## Meaning and limits

The reader joins split requests by state/county keys and checks identical
membership and geography labels. It refuses missing metadata, duplicate or
changed geography, short rows, nonliteral cell types and changed retained
bytes. Every partition repeats `NAME` and `GEO_ID`; measure partitions leave
room for both within the API's [50-field request limit][guide]. Operation and
response bounds are explicit in `census_acs.py`; this is a small selected query,
not a national backfill.

The API supplies no total count. A header-only response is requested-empty,
not proof of absent counties. A release records an observed crawl; a complete
state comparison must additionally check the independently selected county
roster. Separate requests do not establish a frozen publisher snapshot.

Preserve negative sentinel literals and their separate annotations. The
[current annotation notes][annotations] distinguish standalone missing-value
symbols from numeric median thresholds with a trailing `+` or `-`; `(X)` can
mean not applicable or not available. Do not infer a suppression category or
bound from a negative numeric sign alone. A margin of error is not a confidence
interval endpoint. No geocoding, district conversion or time-series acquisition
is included.

## Reuse decision

The small header decoder and variable partitioning adapt
[`datamade/census` at `3da5a1068164c27f6e83815f5d28ec300e184fdf`][upstream],
under BSD-3-Clause; the upstream notice is retained beside the module in
`census_acs.LICENSE`. Its numeric casting loses literal cells, and its positional
merge can pair unequal geographic memberships. This adapter keeps those
decisions at the source boundary and uses the existing `SourceAcquirer`,
HTTPX transport, release publisher, evidence store and independent verifier.
No second HTTP client or new package dependency is installed.

[release]: https://www.census.gov/programs-surveys/acs/news/data-releases/2024/release.html
[schedule]: https://www.census.gov/programs-surveys/acs/news/data-releases/2025/release-schedule.html
[counties]: https://www2.census.gov/geo/docs/reference/codes/files/st10_de_cou.txt
[keys]: https://www.census.gov/library/video/2026/adrm/requesting-a-census-data-api-key.html
[guide]: https://www.census.gov/data/developers/guidance/api-user-guide/query-components.html
[annotations]: https://www.census.gov/data/developers/data-sets/acs-1year/notes-on-acs-estimate-and-annotation-values.html
[upstream]: https://github.com/datamade/census/blob/3da5a1068164c27f6e83815f5d28ec300e184fdf/census/core.py
