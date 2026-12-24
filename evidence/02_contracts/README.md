# R2-02: contracts, a generic limit test, the Semantic Layer, freshness and slim CI

Acceptance from the plan: "Contracts enforced; metrics queryable with MetricFlow".
Both are shown below on the full data (DuckDB). Fabric runs are R2-07.

## 1. Model contracts on the 14 published marts

Every published mart has `contract: {enforced: true}`. All 135 of its columns carry a
`data_type` in the warehouse's column order:

- fct_sales, fct_baskets, fct_promotions, fct_campaign_targets
- dim_product, dim_household, dim_date
- mart_rfm_segments, mart_rfm_migration, mart_coupon_redemptions, mart_basket_affinity
- fct_campaign_spend_panel, mart_campaign_did, mart_revenue_bridge

The type names differ by engine, so each `data_type` reads a project variable,
`var('contract_types')[target.type]` in `dbt_project.yml`. Macros are not available in
YAML, but `var()` and `target` are.

| Contract type | DuckDB | Fabric (T-SQL) |
|---|---|---|
| text | varchar | varchar(8000) |
| double | double | float |
| bigint | bigint | bigint |
| int | integer | int |
| date | date | date |
| boolean | boolean | bit |
| timestamp | timestamp | datetime2(6) |

Both targets render the 14 contracts: 54 text, 29 double, 17 bigint, 9 int, 13 date,
12 boolean and 1 timestamp columns.

**Changes to the models.** Each mart now names its column types, so they are the
same on both engines:

- counts are cast to `bigint`, because COUNT(*) is INT on T-SQL;
- percentages built from `100.0 * x / y` are cast to double, because T-SQL makes them NUMERIC;
- month and day labels are cast to varchar, because DATENAME returns NVARCHAR.

On DuckDB these casts change nothing, as the parity below shows.

| Check | Result | Evidence |
|---|---|---|
| Contract enforced | Changing `households` in `mart_rfm_migration` to varchar stops the build: "This model has an enforced contract that failed … households VARCHAR / BIGINT data type mismatch". The file was then restored. | `contract_negative_test.log` |
| Output unchanged | 30 of 30 relations identical to the Release 1 baseline. 25 match exactly; 5 match with DOUBLE columns rounded to 6 dp. These are the same 5 tables as in R2-01, and an R1-vs-R1 rerun differs in the same way (float summation order). | `duckdb_r2_02_vs_r1_baseline.md` |
| Full build | `dbt build`: PASS=189, WARN=0, ERROR=0, NO-OP=2 (exposures), TOTAL=191, the same as Gate 1 | `dbt_build_full_data.log` |
| CI sample build | `dbt build --target ci`: PASS=189, TOTAL=191 | `dbt_build_ci_sample.log` |
| Control totals | 23 of 23 match | `control_totals.log` |
| Fabric compile | 34 models and 152 data tests compile with no connection, and the T-SQL lint is clean. The incremental pass is also clean. | `fabric_compile.log` |

**Limit.** On Fabric, dbt-fabric checks each contract when it creates the table. It
compares base type names, so it does not compare string lengths. That check needs a
live warehouse, so the T-SQL column types are first confirmed at the first Fabric run (R2-07).

## 2. Generic test `count_within_limit`

`tests/dbt/generic/count_within_limit.sql` replaces six singular tests. Each one
recorded a known source limitation and warned above a ceiling. The new test takes
the model, an optional portable condition (`is_merch = 1 and units = 0`), the
ceiling and an optional `fail_calc`. It always has severity `warn`.

| Check (data quality report) | Ceiling | Rows now | Before |
|---|---:|---:|---:|
| Duplicate promotion listings (merged) | 20,000 | 12,785 | 12,785 |
| Households without demographics | 2,000 | 1,668 | 1,668 |
| Orphan transaction lines (quarantined) | 10,000 | 4,836 | 4,836 |
| Products without a category | 1,000 | 540 | 540 |
| Zero-quantity merchandise lines | 5,000 | 4,062 | 4,062 |
| Zero-value merchandise lines | 20,000 | 6,248 | 6,248 |

The data quality report still has 24 checks, and all 24 pass. Only the test names in
`docs/data_quality.md` changed. There are now 14 singular tests (README updated), and
there are still 152 data tests.

## 3. dbt Semantic Layer, queried with MetricFlow

`models/marts/_semantic_layer.yml` holds 6 semantic models and 16 metrics:

- **Semantic models:** baskets, sales_lines, products, households, rfm_segments, coupon_redemptions.
- **Simple metrics:** merchandise sales, trips, shopping households, units, gross sales, discounts, shelf value, line-level sales, redemptions, scored redemptions, habitual scored redemptions.
- **Ratio and derived metrics:** basket value, sales per household, discount rate, own-brand share, habitual redemption rate.

The time spine is `dim_date`. The filters use `flag = 1`, which DuckDB and T-SQL both accept.

| Check | Result | Evidence |
|---|---|---|
| `mf validate-configs` | 0 errors, 0 warnings: semantics, plus semantic models, dimensions, entities, measures and metrics checked against the warehouse | `mf_validate_configs.log` |
| MetricFlow vs control totals | 22 of 22 match: money to the cent, counts exactly, ratios to 1e-9. Includes Q3 trips 35,825 and sales $1,036,272.11; Q4 35,428 and $1,100,662.30; Q4 − Q3 +$64,390.19; redemptions 2,102 / 2,046 / 1,036. | `metric_checks.md`, `scripts/check_metrics.py` |
| `mf query` by quarter | sales, trips, basket value and households for each quarter of 2017 | `mf_query_by_quarter.log` |

**Limits.**
- MetricFlow has no Fabric engine. On Fabric, the Power BI model's measures serve the same definitions (Release 3).
- On Windows, the `mf` CLI needs `PYTHONUTF8=1`, because its spinner prints emoji the console code page cannot encode.
- MetricFlow reads `target/semantic_manifest.json`, which names the relations of whichever target dbt last parsed. After a `--target ci` run it points at the CI sample, so `scripts/check_metrics.py` runs `dbt parse` for the default target first.
- `dbt-metricflow` (0.16.0) is a local tool and is not in the CI requirements.

## 4. Source freshness on delivery

The data is a fixed 2017 snapshot, so `max(transaction_timestamp)` would always be
years old and would say nothing. Freshness therefore measures **delivery**.
`loaded_at_query` (`macros/landed_at.sql`) reads when each table was last landed:

- on DuckDB, from `data/landing/manifest.json`;
- on Fabric, from `<lakehouse>.dbo.delivery_manifest`, which the R2-04 loader writes. On Fabric, 8 of 8 tables passed on 22 Dec 2026
  (`../02_fabric_run/freshness.log`).

It warns after 8 days and errors after 15. `dbt build` does not run it: the data
pipeline workflow runs `dbt source freshness` after landing.

| Run | Result | Evidence |
|---|---|---|
| Current landing (13 Dec 2026) | 8 of 8 tables PASS | `freshness_current.log` |
| `transactions` landed 10 days ago (a copy of the manifest) | WARN for transactions, exit 0 | `freshness_aged_10_days.log` |
| `transactions` 20 days ago, `products` 10 days ago | ERROR STALE for transactions, WARN for products, exit 1 | `freshness_aged_20_days.log` |

## 5. Slim CI on pull requests

`scripts/slim_ci.sh`, called by `.github/workflows/dbt.yml` on pull requests, works like this:

1. It downloads the `dbt-results` manifest from the base branch's last successful push run. Its retention went from 7 to 30 days.
2. The CI warehouse starts empty, so there is nothing to `--defer` to. It first builds the parent models the change needs, without testing them: `@state:modified` minus `state:modified+`.
3. It then builds and tests `state:modified+` with `--indirect-selection buildable`.
4. With no usable manifest, it does a full build.

Pushes still build everything.

Local test, from an empty warehouse, with a one-line edit to `mart_basket_affinity`:

| Step | Result | Evidence |
|---|---|---|
| Parents | 20 models built, 0 tests | `slim_ci_step1_parents.log` |
| Change | mart_basket_affinity plus its 4 tests: PASS=5, NO-OP=2 (exposures), TOTAL=7 | `slim_ci_step2_change.log` |
| No change | "Nothing to do", exit 0 | `slim_ci_no_change.log` |

The first attempt used a single `dbt build --select @state:modified`. It ran 134 nodes
and 11 errors: eager test selection picks tests that also read models outside the
set, such as `quarantine_transactions`. That is why there are two steps.

**On GitHub** (added 24 Dec 2026), it has run on every pull request since Release 2:

| Pull request | Changed models | Result |
|---|---|---|
| #2, Release 2 | 32 | PASS=189, NO-OP=2, TOTAL=191 |
| #3, Release 3 | 50 | PASS=253, WARN=1 (the sample's expected one), NO-OP=2, TOTAL=256 |
| #4, an app fix | 0 | "Nothing to do", exit 0 |

The two releases changed so much that nearly everything was rebuilt. A pull request that
changes only a few models has not come up yet, so that saving is shown by the local test only.

## Tests

`tests/test_r2_contracts.py` (7 tests) checks:
- the contracts and their typed columns;
- the column order against the warehouse;
- the six limit tests in the manifest;
- the metrics and the time spine;
- the freshness config;
- the slim CI wiring.

Full suite: 210 passed, 3 skipped (`pytest.log`). `ruff check .` is clean.
