# Recovery: releases, failed runs and how to get back to a good state

This is the runbook for the warehouse that Power BI and the app read. It covers how
a release goes live, what happens when one fails, and what to do about it.
Release gating is R2-05. It was rehearsed on Fabric on 22 Dec 2026 (R2-08,
`evidence/02_recovery/README.md`).

## How a release goes live

```
landing files ──► dbt build in <schema>_staging ──► every test passed? ──► promote ──► <schema>
                  (models, seeds, snapshots,           │ no                 one transaction
                   every data and unit test)           ▼                   (all tables or none)
                                                     blocked: nothing
                                                     promoted, logged
```

| Step | Command | What it touches |
|---|---|---|
| 1. Staged build | `python -m retail.release` runs `dbt build --vars '{release_stage: true}'` | Only `<schema>_staging`: `main_staging` on DuckDB, `retail_staging` on Fabric (`generate_schema_name` in `macros/release.sql`) |
| 2. Gate | the runner reads the staged build's `run_results.json` | Any error, failed test or skipped node blocks the release. Warnings do not; they are reported. |
| 3. Promote | `dbt run-operation promote_release` | Inside **one transaction**, every published table (38 tables: models materialized as tables or incremental, seeds, snapshots) is replaced by its staged copy, and the release is written to `<schema>.release_log`. |

- **Run a release:** `python -m retail.release`, or `python -m retail.release --target fabric`.
- **How much is reread:** on Fabric, a release rebuilds all history by default, so it always picks up old corrections. On DuckDB it rereads only the latest days; add `--full-refresh` when the source corrected old data. `--incremental` turns the Fabric default off (see F04 below).
- **Build and test only:** add `--stage-only`; nothing is promoted.
- **Outcome:** the runner writes `target/release.json` and exits with 0 when the release is promoted, 1 when it is blocked or fails.
- **Development builds:** a plain `dbt build` still builds straight into the live schema, as in Release 1. Use the release runner for anything people read.
- **What readers see:** Power BI, the app and the app's SQL assistant read the live schema. The assistant's schema description lists only `main`, and unqualified table names resolve to `main`.
- **Views:** the `stg_*` views read the sources directly. They exist only in the staging schema, as build-time objects, and nothing outside dbt reads them.

## The release log

`<schema>.release_log` holds one row per release attempt:

| Column | Meaning |
|---|---|
| `release_id` | UTC time plus git commit, e.g. `20261221T093654Z-657b592` |
| `status` | `promoted`, `blocked` (a test failed; nothing changed) or `failed` (the promotion failed and was rolled back; nothing changed) |
| `tables_promoted` | 38 for a promotion (22 before Release 3), 0 otherwise |
| `detail` | The failed nodes, or the promotion error |
| `logged_at` | When the row was written |

**The live schema always holds the newest `promoted` release in this log.** A
`blocked` or `failed` row never changes the live tables.

```sql
select * from main.release_log order by logged_at desc;      -- DuckDB
select * from retail.release_log order by logged_at desc;    -- Fabric
```

## Failure scenarios

### F09: a test fails, or the run fails after staging

| What happens | What the reader sees | What to do |
|---|---|---|
| A delivery breaks a test (for example duplicate product keys) | The last good release, unchanged. The staging schema holds the half-built, blocked state; dbt skips everything downstream of the failed test. | Read `detail` in `release_log` and `target/run_results.json`. Fix the cause (usually ask for a corrected delivery), then rerun `python -m retail.release`. |
| The promotion fails part-way (lost connection, capacity paused, a lock) | The last good release, unchanged: the transaction rolls back every table it had already replaced. | Rerun `python -m retail.release`. Nothing needs cleaning up first. |
| The staged build itself crashes or is cancelled | The last good release, unchanged: nothing is promoted. There may be no `release_log` row, because the runner did not get that far. | Rerun `python -m retail.release`. |

**Why a retry is safe:**
- The staged build is idempotent. Incremental models replace their window rather than appending (R1-03, F03 and F05).
- Promotion replaces whole tables. So the same command can run any number of times, and it never doubles a row.

**Tested** in `tests/test_release.py` on the CI sample, with four releases in a row on one warehouse:
1. A good release is promoted, and the live tables equal the staged ones.
2. A bad products delivery is blocked by `unique_stg_completejourney__products_product_id`. 135 nodes are skipped, and all 5 checked live tables are unchanged (EXCEPT ALL 0 / 0 against a snapshot).
3. A corrected delivery passes, but the promotion is stopped on purpose after 5 of 22 tables (`--rehearse-fault-after 5`). It is rolled back, so the live tables are again unchanged.
4. The retry is promoted. It has the same `fct_sales` row count, and the live tables equal a clean build from scratch on the same data.

The release log reads `promoted, blocked, failed, promoted`.

### F04: the source corrects something older than the reload window

An incremental release rereads only the last 3 days of `fct_sales` and the latest week of `fct_promotions`. It never looks at older rows again, so an old correction stays out until somebody runs a full refresh:

```powershell
python -m retail.release --target fabric     # Fabric: a full refresh is the default
python -m retail.release --full-refresh      # DuckDB: ask for it
```

It reads every row again, behind the same tests and the same single-transaction promotion. On Fabric it took 217 and 254 seconds to build, test and publish, about the same as incremental releases that day (235 and 243). That is why it is the default there: it costs no noticeable extra time at this data size, and it closes the gap below. If the data grows and releases become slow, `--incremental` for daily runs plus a regular full refresh is the alternative.

| Old correction | What an incremental release does |
|---|---|
| Changes a row count or a sales total | **Blocked** by a reconciliation test (`assert_transaction_rows_reconcile`, `assert_sales_value_reconciles_to_the_cent`) |
| Keeps the totals: a sale moved to another product, a changed promotion week | **Published with the old rows, and every test passes** |

- **The second row is the dangerous one: nothing warns you.** On DuckDB, or with `--incremental`, run a full refresh if a supplier says that history changed or you are not sure.
- **Undoing an old correction is an old correction too.** After putting the previous files back, do a full refresh again.

**Tested** in `tests/test_backfill.py` (CI sample and full data) and on Fabric (`scripts/backfill_rehearsal.py`): afterwards the tables equal a clean rebuild. Evidence: `evidence/02_backfill/README.md`.

### F06: bad sales rows in a delivery

| Bad row | What happens | What to do |
|---|---|---|
| Unknown product (`product_id` not in the product master) | The line goes to `quarantine_transactions` with a reason. The release continues, and the totals still reconcile. A warning appears above 10,000 such lines. | Ask for the missing products. Once they are in the product master, the next full refresh moves the lines to `fct_sales`. |
| Missing or blank required field (any of the 11 columns) | **Blocked** by `assert_required_transaction_fields_present` | Run the test's SQL (`target/compiled/.../assert_required_transaction_fields_present.sql`): it lists each line and the field that is missing. Ask for a corrected delivery. |
| Negative quantity, sale or discount | **Blocked** by `assert_no_negative_transaction_amounts` | Same, with that test. If the supplier starts sending returns as negative lines, that is a new business rule, not a bad row: decide how to report returns before relaxing the test. |

Both tests read every delivered line, including quarantined and older ones. Evidence: `evidence/02_bad_rows/README.md`.

### Earlier scenarios (Release 1)

| Scenario | Protection | Evidence |
|---|---|---|
| F01: empty target, then real data | An empty required source blocks the build; incremental models recover on the next run | `evidence/01_baseline/failure_tests.md` |
| F02: stale or placeholder landing file | The landing manifest; placeholders are never loaded as data (also in the Lakehouse loader, R2-04) | same |
| F03 / F05: replayed or replaced batch | Incremental models replace a 3-day window; reruns equal a full rebuild | same |
| Repeated Lakehouse delivery | Unchanged tables are not rewritten; 0 rows added (R2-04) | `evidence/02_lakehouse/README.md` |

## Getting back to a known good state

| Situation | Action |
|---|---|
| A release was blocked or failed | Nothing to undo. Fix the cause and rerun. |
| A promoted release turns out to be wrong (bad data that passed every test) | Land the corrected delivery and run a new release (on DuckDB with `--full-refresh`, if it changes anything older than 3 days). Also add a test that would have caught it, so it cannot pass again. |
| Need the previous numbers back now (DuckDB) | Restore the warehouse file from the copy taken before the release, or rebuild that release's commit: `git checkout <commit>` and then `python -m retail.release`. |
| Need the previous numbers back now (Fabric) | See "A wrong release is live on Fabric" below. Table-level time travel cannot help here: the promotion drops and recreates each table, so the new table has no earlier history. |
| The staging schema is in a bad state | Drop it (`drop schema main_staging cascade` on DuckDB). The next release rebuilds it from scratch; incremental models then do a full build. |

### A wrong release is live on Fabric

1. **Copy the release log:** `select * from retail.release_log`. A restore removes the rows written after the restore point.
2. **Restore the Warehouse in place** to a restore point from before the wrong release: Warehouse settings → Restore points, or the REST call in `scripts/recovery_rehearsal.py`. Only a workspace admin can restore. It replaces the whole Warehouse, including `retail_staging`. In the rehearsal the right numbers were back in 17 seconds.
3. **Fix the cause before the next release.** The Lakehouse is not restored, so a release now would publish the wrong data again. Deliver the right files (`python -m retail.fabric_load`), or go back to the right commit if the code was wrong.
4. **Release again.** The Fabric default rebuilds all history, so old rows are put right too (F04). Delivery and release took 262 seconds in the rehearsal.

With no usable restore point, skip step 2: steps 3 and 4 alone also bring the right numbers back.

**Before a risky release, create a restore point** (8 seconds). Fabric makes its own only every 8 hours, and keeps them for 30 days by default.

### Recovery times, rehearsed on Fabric (full data, F4 trial)

| Situation | Time |
|---|---:|
| Bad delivery blocked; readers keep the last good release | 74 s to block, nothing to recover |
| Publish failed part-way: run the release again | 245 s |
| Wrong release live: restore point | 17 s |
| Wrong release live: deliver again and release | 262 s |

## Costs and limits

- **Storage.** Staging keeps a second copy of every table. The full-data DuckDB file was 233 MB before releases, 562 MB after the first one and 383 MB after the second: the dropped live tables leave free blocks that DuckDB reclaims later, so the file settles at roughly the size of both copies. On Fabric, storage is billed on OneLake, and the staging copy roughly doubles the warehouse's share.
- **Copy, not swap.** The promotion copies each staged table (`create table ... as select`). Neither engine can rename a table across schemas, and the copy keeps the whole promotion inside one transaction. On the full data the promotion took 23 seconds on DuckDB, dbt start-up included.
- **Constraints.** dbt contracts are enforced when the staged tables are built. The live copies keep the same column names and types, but not the NOT NULL constraints; the tests have already checked those values.
- **Readers during a promotion.** On DuckDB, the app and Power BI export are separate processes that cannot open the file while the release writes to it. On Fabric, DDL inside a transaction takes schema-modification locks, so a query against a table being replaced waits until the commit. It never sees half a release: in the rehearsal, 91 queries during a release all saw one whole release, and the longest waited 45 seconds.
- **On Fabric.** The promotion is one T-SQL batch: `begin try`, `begin transaction`, `drop table` and `create table as select` for each table, the log insert, `commit`, and a `catch` that rolls back and raises the error again. It published 38 tables in the first Fabric run (R2-07). Stopped on purpose after 20 of 38 real tables, it put every one of them back (R2-08).
