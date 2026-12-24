# R2-05: release gating, staged build and one-transaction promotion

Plan acceptance: "F09: a failed test leaves the last good release live". Evidence
named in the plan: `docs/recovery.md`.

**Result: passed on DuckDB**, both on the CI sample (the F09 sequence) and on the full
data (a real release). On Fabric, the promotion batch compiles and passes the T-SQL lint.
Running it there is R2-07, and rehearsing a failure there is R2-08.

## What was built

| Piece | File |
|---|---|
| Staging schema switch, promotion in one transaction, release log | `macros/release.sql` |
| Release runner: staged build, gate, promote, log | `src/retail/release.py` (`python -m retail.release [--target fabric] [--stage-only] [--rehearse-fault-after N]`) |
| Runbook | `docs/recovery.md` |
| F09 tests | `tests/test_release.py` |
| Fabric compile of the promotion batch | `scripts/fabric_compile_offline.py`, fourth pass (`fabric_compile.md`; the rendered T-SQL is `fabric_release_promotion.sql`) |
| Parity script ignores the operational `release_log` table | `scripts/compare_duckdb_warehouses.py` |

**How it works.**
- With `--vars '{release_stage: true}'`, `generate_schema_name` sends every model, seed and snapshot to `<schema>_staging`, and every test runs there.
- Any error, failed test or skipped node blocks the release.
- A clean build is promoted with `dbt run-operation promote_release`. Inside one transaction, it replaces the 22 live tables with their staged copies and writes the release to `<schema>.release_log`.
  - On DuckDB this is dbt's own transaction, and DuckDB DDL is transactional.
  - On Fabric it is a single T-SQL batch: `begin try`, `begin transaction`, ..., `commit`, and a `catch` that rolls back and raises the error again. (Until R2-07 the batch used `set xact_abort on`, as `fabric_release_promotion.sql` here still shows. Fabric rejected it; the current text is `../02_fabric_run/fabric_release_promotion.sql`.)

## F09 on the CI sample: `tests/test_release.py::test_f09_release_gating_end_to_end`

Four releases in a row on one disposable warehouse, as the schedule would run them:

| # | Delivery | Release outcome | Live schema afterwards |
|---|---|---|---|
| 1 | CI sample | **promoted** (22 tables) | Equals the staged tables (EXCEPT ALL 0) |
| 2 | Products listed twice, one copy moved to department `BAD DELIVERY` | **blocked**: `unique_stg_completejourney__products_product_id` failed; dbt skipped the 135 downstream nodes | **Unchanged**: 5 checked tables (`fct_sales`, `dim_product`, `mart_revenue_bridge`, `mart_rfm_segments`, `fct_promotions`) are EXCEPT ALL 0 / 0 against a snapshot taken after release 1. `BAD DELIVERY` reached only the staged view. |
| 3 | Corrected products with one product moved to `MOVED` (passes every test); promotion stopped on purpose after 5 of 22 tables | **failed**, then rolled back | **Unchanged**: 0 / 0 against the same snapshot. `MOVED` is in staging (1 row) but not live (0 rows), although 5 tables had been replaced inside the transaction. |
| 4 | Same as 3, rerun with the same command | **promoted** | `MOVED` is live (1 row); `fct_sales` has the same row count; all 5 checked tables equal a clean build from scratch on the same data (DOUBLE columns at 6 dp, as in the R2-01 parity check) |

The release log reads `promoted, blocked, failed, promoted`. Full dbt output:
`f09_end_to_end_dbt_output.log`. A second test checks that a plain `dbt build` still
builds into the live schema and creates no staging schema, so gating is off unless asked for.

## A real release on the full data (DuckDB dev warehouse)

| Check | Result | Evidence |
|---|---|---|
| Staged build | PASS=189, WARN=0, ERROR=0, NO-OP=2 of 191 in `main_staging`, both releases | `release_full_data.log`, `release_full_data_2.log` |
| Promotion | 22 tables promoted from `main_staging` to `main`. Release 1 took 74 s, with the promotion 23 s of that; release 2 took 68 s. | same, `release_log_full_data.md` |
| Control totals on the promoted `main` | **23 of 23 match** (after release 2) | `control_totals_after_release.md` |
| Promoted `main` (release 1) vs a copy taken before it | **identical**: 33 of 33 relations, exact values | `parity_before_vs_after_release.md` |
| Storage | The warehouse file was 233 MB before, 562 MB after release 1 and 383 MB after release 2: a staged copy of every table, plus free blocks that DuckDB reclaims later | `docs/recovery.md`, costs |
| Found and fixed here | Release 1 logged `logged_at` in local time, because DuckDB casts `now()` to the session time zone. It now logs UTC on both engines (`utc_now` in `macros/release.sql`, `sysutcdatetime()` on Fabric). | `release_log_full_data.md` |
| Also fixed | Three queries listed tables by name in any schema, so they would also have read `main_staging`: the contract column-order test, the app SQL assistant's schema description and the pipeline's table counts. All three now read `main` only. | `tests/test_r2_contracts.py`, `src/retail/sql_guard.py`, `src/retail/transform.py` |

Full suite: 230 passed, 3 skipped (`pytest.log`); `ruff check .` is clean. The plain CI
build is unchanged (189 passed, 2 no-op, straight into `main`).

## Fabric

The fourth pass of the offline compile renders every statement a release runs on
Fabric through dbt-fabric, without a connection:
- the schema and `release_log` DDL;
- the log insert (quotes escaped);
- the promotion batch, which replaces 22 tables in one transaction, with the rehearsal fault.

The T-SQL lint is clean (`fabric_compile.md`). Fabric documents DDL as allowed inside
explicit transactions. Whether this batch commits, and rolls back on the fault, has to
be shown on Fabric: that is R2-07 and R2-08.
