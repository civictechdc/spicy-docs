# Read CBO projection accuracy history (`US-CBO/eval-projections`)

`spicy_docs.sources.cbo_eval_projections` acquires and validates CBO's public
[`US-CBO/eval-projections`](https://github.com/US-CBO/eval-projections)
replication repository (outlays, revenues, deficits, and debt projection
accuracy from 1984 through FY2025; revenues from 1982).

The upstream repository backs CBO publications
[60664](https://www.cbo.gov/publication/60664) (deficits and debt, 1984–2023),
[58613](https://www.cbo.gov/publication/58613) (outlays, 1984–2021),
[56499](https://www.cbo.gov/publication/56499) (revenues), and
[61916](https://www.cbo.gov/publication/61916) (*The Accuracy of CBO's Budget
Projections for Fiscal Year 2025*, January 2026), updated through version
0.12.0 (2026-02-12, pushed 2026-02-17) at pinned commit
`682559ca5800ee7be57a398085fd023a050c7cb9`.

## License and access boundary

- **Public domain:** Per `LICENSE.md` in `US-CBO/eval-projections`, the data,
  code, and documentation were created by CBO employees in their official
  capacity and are in the public domain in the United States.
- **No bot wall:** Unlike `www.cbo.gov` publication pages and attachments (see
  [CBO cost estimates](cbo.md)), `raw.githubusercontent.com` serves the
  repository files directly without DataDome or authentication.
- **Pinned commits only:** `raw_url(commit, rel_path)` requires a full
  40-character lowercase Git commit SHA and an allowlisted path. Moving branch
  aliases (`main`) are refused. `CboEvalProjectionsAcquirer` sends an explicit
  `User-Agent`, checks `final_url`, enforces `MAX_FILE_BYTES` (16 MiB; the
  largest observed file, `input_data/baseline_changes.csv`, is 2,451,820 bytes),
  and retains exact bytes and `sha256:` receipts.

## Source files and table grains

| Path group | Grain | Notes |
| --- | --- | --- |
| `input_data/actual_GDP.csv` | `fiscal_year` | Nominal fiscal-year GDP in billions of dollars (1982–2025). |
| `input_data/actuals.csv` | `(component, category, subcategory, fiscal_year)` | Historical actuals in billions of dollars; includes `Fannie Freddie` and `Student Loan Foregiveness` (CBO spelling). |
| `input_data/baselines.csv` | `(component, category, subcategory, baseline_date, projected_fiscal_year)` | All baseline vintages (1982-02 through 2026-02), including `Spring_flag`, `Winter_flag`, and `projected_year_number`. |
| `input_data/baseline_changes.csv` | `(component, category, subcategory, changes_baseline_date, change_category, projected_fiscal_year)` | Legislative, Economic, and Technical changes; preserves one known blank cell (`2024-12-01` Net Interest Legislative FY2024) as `None`. |
| `output_data/*_projection_errors.csv` | `(component, category, subcategory, baseline_date, projected_fiscal_year)` | Realized projection errors (horizons 1–11), adjusted for subsequent `Legislative` changes; excludes `Fannie Freddie` and `projected_year_number = 0`. Deficit errors multiply `(adjusted_projection - actual_value)` by `-1`; debt `legislative_deficit_change` is also negated before cumulating into `legislative_debt_change`. |
| `output_data/*_projection_errors_summary_stats.csv` | `(component, category, subcategory, projected_year_number)` | Mean error, mean absolute error, RMSE, and central two-thirds spread (`% of actual` for outlays/revenues; `% of GDP` for deficits/debt; Winter baselines only for revenue stats). |
| `output_data/*_actuals_pct_GDP.csv` | `(component, category, subcategory, fiscal_year)` | Actual values as percent of GDP (`Fannie Freddie` excluded, rounded to 0.1%). |

Downstream normalization, error reconciliation, and Parquet publication live in
SpicyRegs (`cbo-eval-projections`).

## Change and check

Owner: [`cbo_eval_projections.py`](../../src/spicy_docs/sources/cbo_eval_projections.py).
Fixtures and exact upstream SHA-256 receipts:
[`tests/fixtures/cbo_eval_projections/provenance.json`](../../tests/fixtures/cbo_eval_projections/provenance.json).

```sh
uv run --frozen pytest -q tests/test_cbo_eval_projections.py
```
