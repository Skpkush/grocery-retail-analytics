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

## Not yet run

The plan's acceptance test for R1-02 names the full data: "empty build, then real
data, gives 20,927,744 promotion keys". This checkout has no `data/landing/`, so
that run is **pending**; the sample result above is the same scenario on the
committed CI sample. Neither fix changes any value when the target is non-empty,
so the control totals are not expected to move.
