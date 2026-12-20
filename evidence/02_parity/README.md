# R2-01: cross-database macros and a Fabric target

Release 2 makes the same dbt code build a Fabric Warehouse. R2-01 is the code
half: every DuckDB-only construct in the models and tests now goes through a
macro that dispatches on the adapter, and `profiles.yml` has a `fabric` target.
Running it on Fabric is R2-07.

## Acceptance test

| Check | Result | Evidence |
|---|---|---|
| DuckDB output identical to the Release 1 baseline | **passed**: 30 of 30 tables and views have the same columns, types and row counts, and EXCEPT ALL finds no difference both ways with summed doubles rounded to 6 decimal places (see below) | `duckdb_r2_vs_r1_baseline.md` |
| Offline Fabric compile clean | **passed**: 34 models and 152 data tests compile for `--target fabric` with no connection opened, plus the incremental branch of `fct_sales` and `fct_promotions`; the T-SQL lint finds none of the 20 DuckDB-only patterns | `fabric_compile.md` |
| Full DuckDB build and tests still pass | **passed**: `dbt build` PASS=189, NO-OP=2 (exposures), ERROR=0 on the full data and on the CI sample, as at Gate 1 | `dbt_build_full_data.log`, `dbt_build_ci_sample.log` |
| Control totals | **passed**: 23 of 23 match, bridge included (+$64,390.19) | `control_totals.log` |
| Python tests | **passed**: 203 passed, 3 skipped (the opt-in full-data tests), including the 37 new R2-01 tests | `pytest.log` |

## How the DuckDB comparison was run

1. The Release 1 code (commit `ca03bbf`, models unchanged since Gate 1) was
   built into a fresh warehouse from the same landing files:
   `r1_baseline_dbt_run.log`.
2. The ported code was built into a second fresh warehouse:
   `r2_duckdb_dbt_run.log`.
3. `scripts/compare_duckdb_warehouses.py` compared every relation: column
   names and types in order, row counts, and EXCEPT ALL in both directions.

25 relations are identical to the bit. The other 5 (`fct_baskets`,
`fct_campaign_event_weeks`, `fct_campaign_spend_panel`, `mart_promotion_pairs`,
`mart_revenue_bridge`) differ only in the last digits of sums of doubles, and
are identical once DOUBLE columns are rounded to 6 decimal places (a millionth
of a dollar). Every other column is still compared exactly.

That difference is not caused by the port. DuckDB aggregates in parallel, so
the order of additions, and with it the last bit of a sum, can change between
runs. Building the unchanged Release 1 code twice shows it: the same 5 tables
differ, by more rows (for example 2,825 rows in `fct_baskets` against 4 between
Release 1 and the port), and match at 6 decimal places
(`duckdb_r1_vs_r1_rerun.md`). Every published figure is rounded to the cent or
coarser, and the control totals match to the cent.

## What changed

`macros/cross_database.sql` holds the macros. Each one is a dispatcher plus a
`duckdb__` and a `fabric__` version, and no `default__`, so a third engine fails
to compile with a clear error instead of getting DuckDB SQL.

| Area | DuckDB (Release 1) | Fabric T-SQL | Macro or rewrite |
|---|---|---|---|
| Boolean as a value | `x is not null as flag` | `cast(case when ... then 1 when not (...) then 0 end as bit)`, NULL kept | `to_bool` |
| Boolean as a condition | `where is_merch`, `not is_fuel` | `is_merch = 1`, `is_fuel = 0` | `is_true`, `is_false` |
| Boolean literal | `false` | `cast(0 as bit)` | `bool_literal` |
| Any row true | `bool_or(...)` | `max(case ...)` cast to BIT | `any_true` |
| Types | `varchar`, `double`, `timestamp` | `varchar(8000)`, `float`, `datetime2(6)` (a bare `varchar` in a T-SQL CAST is `varchar(30)`) | `string_type`, `double_type`, `timestamp_type` |
| Time zone | `timezone('America/New_York', timezone('UTC', ts))` | `ts at time zone 'UTC' at time zone 'Eastern Standard Time'` | `utc_to_local` |
| Date arithmetic | `d - interval 56 day`, `to_months` | `dateadd(day, -56, d)` | `add_days`, `add_months` |
| Day difference | `datediff('day', a, b)` | `datediff(day, a, b)` | `days_between` |
| Calendar fields | `extract`, `isodow`, `date_trunc('week')`, `strftime` | `datepart`, arithmetic from a known Monday, `datename` | `date_part_of`, `iso_day_of_week`, `week_start_monday`, `month_label`, `day_label` |
| Number series | `range(a, b)`, `generate_series` | cross join of 0-9 digit tables | `integer_series` |
| `any_value` | `any_value(x)` | `min(x)` | `dbt.any_value` (dbt's own) |
| `JOIN ... USING`, `ANTI JOIN`, `GROUP BY ALL`, `LIMIT`, `FILTER (WHERE)`, `\|\|`, `least` | | | rewritten as portable SQL: `ON`, `NOT EXISTS`, explicit columns, `row_number()`, `CASE`, `concat()`, `CASE` |
| Integer overflow | `count * count` is BIGINT | `COUNT(*)` is INT, the product overflows | cast to double before multiplying (`mart_basket_affinity`) |

Also:

- `dbt_project.yml` dispatches `dbt_utils` and `dbt_expectations` tests to the
  T-SQL versions dbt-fabric ships, as dbt-fabric's README asks.
- The boolean `expression_is_true` tests are written as `col = 1` / `col = 0`,
  which both engines accept.
- `profiles.yml` has a `fabric` target. Every connection detail comes from an
  environment variable, and the only secret is read from
  `DBT_ENV_SECRET_FABRIC_CLIENT_SECRET`, which dbt masks in its logs.
  `tests/test_fabric_compile.py` checks that no value is typed in.
- Sources on Fabric are the Lakehouse tables (`<lakehouse>.dbo.<table>`, loaded
  by R2-04).
- The dbt workflow runs the offline compile on every push
  (`requirements-fabric.txt`).

## Limits, stated plainly

- Nothing here has run on Fabric. The compile proves the Jinja renders for the
  fabric adapter and the lint proves none of the known DuckDB constructs remain;
  T-SQL semantics (numeric precision, `datename` language, time zone data) are
  checked by the parity report in R2-07.
- Unit tests stay on DuckDB. dbt reads their input column types from the
  warehouse, and their SQL fixtures are DuckDB SQL; they run on every push in CI.
  The Fabric run uses `dbt build --target fabric --exclude "resource_type:unit_test"`.
- Analyses (`analyses/*.sql`) are DuckDB queries read by `src/retail/insights.py`
  and are not compiled for Fabric.
