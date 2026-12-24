# Release 1 failure tests: F01, F02, F03 and F05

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

## R1-03: replay safety, F03 and F05 (13 Dec 2026)

Same method: disposable data, the "before" run against the R1-02 code, the
"after" run with the `replace_window` incremental strategy
(`macros/replace_window.sql`), now used by `fct_sales` and `fct_promotions`.
Every comparison is EXCEPT ALL in both directions, so duplicates count; (0, 0)
means the same rows, the same number of times.

| ID | Scenario | Input | Expected | Actual before fix | Actual after fix | Test |
|---|---|---|---|---|---|---|
| F03 | Same batch twice, with two identical scans inside | CI sample plus one known-product line from the latest day duplicated; `dbt build` twice on the same delivery | Second run adds 0 rows; both identical scans remain; `fct_sales` and `fct_promotions` unchanged (0, 0) | Passed: delete+insert by day was already rerun-safe | Passed | `tests/test_replay.py::test_f03_same_batch_twice_keeps_identical_scans_and_adds_nothing` |
| F05 | A whole day deleted in a replacement | Build; then a replacement delivery without one trading day inside the 3-day window | That day is cleared; table equals a full rebuild (0, 0) | **The day's 9 lines stayed**; the reconciliation tests caught it and failed the build, so recovery needed a manual full refresh | Cleared; equals the full rebuild | `tests/test_replay.py::test_f05_a_day_withdrawn_from_a_replacement_is_cleared` |
| F05 | A whole promotion week deleted in a replacement | Build `+fct_promotions`; then a replacement without the latest week | That week is cleared; table equals a full rebuild | **395 stale rows stayed and `dbt build` passed** (silent) | Cleared; equals the full rebuild | `tests/test_replay.py::test_f05_a_promotion_week_withdrawn_from_a_replacement_is_cleared` |

Logs: `f03_f05_before_fix.log`, `f03_f05_after_fix.log`.

Why the old strategy missed it: dbt's delete+insert deletes only the key values
(days, weeks) present in the new batch. A withdrawn day is in no batch, so it
was never deleted. `replace_window` deletes every row from the window start
onwards and inserts the batch; the model filter and the delete read the same
window start (`incremental_window_start`), computed before anything is deleted.
The plan's "the manifest clears that date" is met by the window: it is the
record of which dates a run is responsible for, whether or not they still have
rows. A correction older than the window is F04 (Release 2, `../02_backfill/README.md`).

### Acceptance on the full data

`tests/test_replay.py::test_full_and_incremental_builds_match_on_the_full_data`
(run with `RETAIL_FULL_DATA_TESTS=1`): build, rerun the same delivery, then a
replacement without trading day 2017-12-30 and promotion week 53, then compare
with a separate `--full-refresh` build of the same replacement.

| Step | Table | Rows | EXCEPT ALL (incremental only, full only) |
|---|---|---:|---|
| F03 rerun vs first build | fct_sales | 1,464,471 | (0, 0) |
| F03 rerun vs first build | fct_promotions | 20,927,744 | (0, 0) |
| F05 replacement vs full rebuild | fct_sales | 1,459,052 | (0, 0) |
| F05 replacement vs full rebuild | fct_promotions | 20,521,869 | (0, 0) |

Logs: `f03_f05_full_data.log`, `f03_f05_full_data_dbt.log`.

After the change, an incremental `dbt build` of the real warehouse passed (133
pass, 0 errors), the control totals still match 20 of 20 (`control_totals.md`),
and the whole pytest suite passed (52 passed, 2 skipped: the opt-in full-data
tests, run separately above).
