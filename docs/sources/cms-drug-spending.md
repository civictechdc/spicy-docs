# CMS drug spending releases

`sources.cms.resolve_release` follows the current DCAT-US 3
`datasetSeries.last` relationship, or one explicit release date, then selects
the release's single versioned API distribution and dictionary. It refuses
missing or ambiguous selections. It never substitutes the mutable latest API
alias for a selected version. See the [CMS API documentation](https://data.cms.gov/api-docs)
and its [API FAQ 1.7](https://data.cms.gov/sites/default/files/2026-09/e5bb2f9f-313c-4943-8705-69bc21b8ec42/api-faq-1-7.txt).

Capture the catalog, selected dictionary and `/data/stats` with the maintained
`SourceAcquirer`, then call `cms_selection(catalog, dictionary, stats,
series_title=..., release_date=...)`. `CmsReader` adapts CMS's root JSON array
to the existing bounded `PagedJsonReader` offset traversal. It accepts only
the selected versioned endpoint with `size` and `offset`, checks every page
against the selected count, and preserves literal strings, nulls and unknown
fields. The official API limit is 5,000 rows per request. The catalog has a
64 MiB bound because the October 2026 original exceeded the ordinary 16 MiB
page bound; data pages retain that smaller bound. No API key was required by
the official October 2026 documentation or the observed selected requests.

For offline publication use `sources.cms_profile.CMS_PROFILE`,
`cms_scope(selection, controls, pages)` and
`iter_retained_pages(scope, blob_source=...)` with the ordinary
`SourceNativeReleasePublisher`. `controls` is the original catalog,
dictionary and stats captures, in that order; `pages` is the complete ordered
data walk. Keep each exact body in the existing blob store under its content
digest. The profile admits and replays all original controls and data. It
does not create another archive or acquisition path.

Each record is `{raw, selection, source_locator}`. `raw` retains the whole
wide source row, including all reported years. `selection` contains
`series_title`, `series_id`, `dataset_id`, `release_date`, `modified`,
`api_url`, `dictionary_url`, `catalog_sha256`, `dictionary_sha256` and
`total_rows`. The locator contains `request_url`, `response_sha256`,
`observed_at`, the page-local `json_pointer` and the zero-based release
`ordinal`. Source IDs identify these occurrences, not unique drug entities.
The collection's `requestedScope` retains the exact selection and capture
inventory; control bytes are stored once, not embedded in every record.

The first declared Part D selection is the annual 2024 release, not the
separate preliminary quarterly series. The same resolver/page fixture covers
the Medicaid shape, which lacks Part D's beneficiary measures. The original
machine-readable dictionaries omit some fields present in their data, so
dictionary-field equality must not discard raw fields. Downstream applications
must ground the fields they interpret, preserve suppression or unfamiliar
markers, and keep manufacturer rows separate from `Overall` rows.

Part B uses the same retained workflow with the explicit series
`Medicare Part B Spending by Drug`. Its dictionary identity is
`HCPCS_Cd`, `HCPCS_Desc`, `Brnd_Name` and `Gnrc_Name`; its main rows do not
carry Part D/Medicaid manufacturer identity fields. The source acquisition
policy is version 1.1. Raw schema 1.0 and the unfiltered count-matching walk
remain unchanged. Current releases use the current declared policy; retained
older release bytes and their original policy are not relabelled.
For an existing release, select its declared policy explicitly with
`cms_profile_for_policy("1.0")` or `cms_profile_for_policy("1.1")` when
opening the reader. Version 1.0 applies only to Part D and Medicaid; the
reader still checks the release pin, verifier and original policy digest.

The selected version's resources endpoint advertises a separate manufacturer
and drug-use workbook. It is not part of the main API population. Preserve it
separately when selected; do not join it in a way that repeats spending or
interpret name markers as manufacturer allocations.

A complete count-matching walk is an observed crawl, not proof that the
publisher held membership constant during pagination. It establishes neither
historical completeness nor a later refreshed population. Values, spending
units, weighted averages, aggregate meaning and comparisons belong to the
downstream domain; this source profile does not sum or coerce them.
