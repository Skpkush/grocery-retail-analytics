# Release 1 failure tests: F01 and F02

Run on 13 Dec 2026 on disposable data (temporary folders made by pytest), never on
`data/`. The "before" run is the same tests against the unfixed code on
`release/1-da`; the "after" run is with the R1-01 and R1-02 fixes.

| ID | Scenario | Input | Expected | Actual before fix | Actual after fix | Test | Log |
|---|---|---|---|---|---|---|---|
| F01 | Empty target, then real data (promotions) | CI sample landed as Parquet; promotions landed as an empty placeholder with `RETAIL_SKIP_TABLES=promotions`, `dbt build`; then real promotions landed, `dbt build` again | `fct_promotions` holds every distinct product × store × week key (23,860 on the sample) with no manual fix | **0 rows, and `dbt build` passed** | 23,860 keys; `sum(source_rows)` equals the source listings | `tests/test_incremental.py::test_f01_promotions_recover_after_an_empty_build` | `f01_f02_before_fix.log`, `f01_f02_after_fix.log` |
| F01 | Empty target, then real data (sales) | Empty transactions file; `dbt build`; `dbt run` to force an empty `fct_sales`; real transactions landed; `dbt build` | Build on empty data fails on a named test; the next build recovers every line through the incremental path, and fact + quarantine = source lines | Build failed only by accident (two relationship tests), with no named empty-source check | `assert_required_sources_not_empty` fails the empty build; recovery run reconciles exactly | `tests/test_incremental.py::test_f01_sales_recover_after_an_empty_target` | same |
| F01 | Empty promotions without a skip flag | Empty promotions file, `RETAIL_SKIP_TABLES` unset, `dbt build` | Build is blocked | **Build passed** (5 of 5) | Blocked by `assert_required_sources_not_empty` | `tests/test_incremental.py::test_f01_empty_promotions_without_a_skip_flag_block_the_build` | same |
| F02 | Stale landing file | Cached raw `.rds`, landed once; then a skipped run writes an empty placeholder (newer mtime than the raw file); then a full run | Full run converts the raw file again; manifest says `real` | **Placeholder kept**: the mtime check treated it as up to date (`land()` returned `{}`) | Reconverted (5 rows); manifest mode `real` | `tests/test_ingest.py::test_f02_*` | same |
| F02 | Placeholder left by an older version (no manifest) | Empty Parquet file, no `data/landing/manifest.json` | Reconverted | **Kept** | Reconverted | `tests/test_ingest.py::test_f02_placeholder_without_manifest_forces_reconversion` | same |

Supporting checks, all passing after the fix: raw file changed → reconverted;
Parquet overwritten behind the manifest → reconverted; unchanged raw file → not
reconverted. Lint clean; full pytest suite 35 passed, 14 skipped (they need the
full-data warehouse); `dbt build --target ci` 133 pass, 0 errors
(`dbt_build_ci_sample.log`).

## Full-data run (13 Dec 2026)

`data/` was downloaded and landed with `python -m retail.ingest` steps from the
pipeline, then built with `dbt build` (133 pass, 0 errors, all 24 quality checks
pass): `full_build.log`.

| Check | Result | Evidence |
|---|---|---|
| F01 acceptance test on the full data: promotions placeholder build (0 keys), then the real 20,940,529 listings through the incremental path | **20,927,744 keys**, the control total; dbt build passed both times | `tests/test_incremental.py::test_f01_full_data_promotions_recover_to_the_control_total` (run with `RETAIL_FULL_DATA_TESTS=1`), `f01_full_data.log`, `f01_full_data_dbt.log` |
| Control totals | **20 of 20 match**, so neither fix moved a published number | `control_totals.md` (`python scripts/control_totals.py`) |
| R1-01 on the full data: second pipeline run | Every table reported `(up to date)`: real data from an unchanged raw file is reused, not reconverted | `full_pipeline.log` |
| Whole pytest suite on the full warehouse | 49 passed, 1 skipped (the opt-in full-data test, run separately above) | run in the session; rerun with `pytest -q` |
| Full pipeline (stats, reports, Power BI export) | Finished in 106 s | `full_pipeline.log` |

### Report drift seen on the rerun (not committed)

Regenerating the reports changed two committed files, neither because of the data:

- `reports/stats_results.json`: p-values differ after the 14th significant digit (floating-point noise).
- `reports/insights.md`, spend by demographics, 35-74K / 1 Adult Kids, `avg_baskets`:
  76.4 became 76.3. The exact value is 3,054 baskets / 40 households = 76.35, a rounding
  tie; DuckDB 2.0.1 (this environment) rounds the stored double down. Not a control
  total. The committed reports were kept; rounding ties are a candidate for a later fix.
