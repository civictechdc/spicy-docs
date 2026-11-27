# CBO Open Data baselines (`US-CBO/cbo-data`)

Read commit-pinned budget, economic, trust-fund, and demographic baselines from
[US-CBO/cbo-data](https://github.com/US-CBO/cbo-data), CBO's public DCAT catalog
and tidy CSV repository. Every request pins a full 40-character Git commit SHA
rather than a moving branch, retains exact wire bytes and SHA-256 digests, and
validates every CSV row against its dataset's `schema.json`.

The owner is [`cbo_data.py`](../../src/spicy_docs/sources/cbo_data.py). See
[`cbo.md`](cbo.md) for per-Congress cost-estimate feeds and estimate PDFs on
`cbo.gov`.

## Acquire and replay pinned baselines

Select a full Git commit SHA (default `PINNED_COMMIT`) and acquire `catalog.json`,
per-dataset `schema.json` files, and CSV vintages with an explicit `User-Agent`:

```python
from spicy_docs.sources.cbo_data import CboDataAcquirer, PINNED_COMMIT

with CboDataAcquirer() as acquirer:
    snapshot = acquirer.acquire_all(commit=PINNED_COMMIT)

receipts = snapshot.receipts()
```

Offline parsing replays already retained bytes without network requests:
`parse_catalog`, `parse_dataset_schema`, and `parse_distribution_csv` validate
the exact committed JSON and CSV bytes and raise `CboDataError` on unknown
datasets, unrecognized CSV headers, malformed dates, non-finite numbers, or
variables absent from `schema.json`.

## Preserved datasets and source behavior

All thirteen datasets in `US-CBO/cbo-data` are covered across budget
(`historical_budget`, `ten_year_budget`, `long_term_budget`, `trust_fund`,
`spending_detail`, `revenue_detail`, `tax_parameters`, `automatic_stabilizers`)
and economic/demographic (`historical_economic`, `economic_projections`,
`long_term_economic`, `potential_gdp`, `demographic`) baselines.

Several source nuances are preserved explicitly rather than collapsed:

- **Duplicate `(date, variable)` keys:** Some published CSV vintages (including
  `economic_projections` `2024-06`, `long_term_economic` `rates` `2026-02`,
  `potential_gdp` `annual` `2019-08`, `trust_fund`, `tax_parameters`, and
  `spending_detail`) emit multiple rows sharing `(date, variable)` or
  `(date, tin, disc_or_mand, title)` (for example offsetting receipts vs. other
  spending). Every row keeps its zero-based `source_row_index` and literal
  `raw_json`.
- **Schema variants:** `long_term_economic` pairs `levels_fields` and
  `rates_fields` with `lfp_rates_format` (`year, sex, age_group, lfp_rate`);
  `potential_gdp` separates `annual_fields` and `quarterly_fields`;
  `revenue_detail` carries `estimate_type` and (for `annual_cy_iit`) `section`
  plus `variable_note`; `spending_detail` uses a 12-column budget-account layout;
  `demographic` organizes six domains (`fertility`, `migration`, `mortality`,
  `population_bls`, `population_census`, `ss_area_population`) with domain units
  and normalizes the `2026-01` column renames (`people` -> `number_of_people` in
  `migration`; `marital` -> `marital_status` in `ss_area_population`) while
  retaining the original literal keys in `raw_json`.

## Measured bounds and validation evidence

Measured at commit `284a95665f9f2f74ed1f482feb629b43fce323da` (2026-06-12):
`catalog.json` is 36,934 bytes (`MAX_CATALOG_BYTES = 2 MiB`), the largest
`schema.json` is `ten_year_budget` at 75,840 bytes (`MAX_SCHEMA_BYTES = 2 MiB`),
and the largest CSV is `demographic/migration_2025-09.csv` at 3,853,825 bytes
(`MAX_CSV_BYTES = 32 MiB`). Keyless 401/403 responses raise `CboDataRefused` and
404/410 responses raise `CboDataUnavailable`, both retaining the HTTP capture.

Bounded fixtures from the pinned commit live in
[`tests/fixtures/cbo_data/`](../../tests/fixtures/cbo_data/):

```sh
uv run --frozen pytest -q tests/test_cbo_data.py
```
