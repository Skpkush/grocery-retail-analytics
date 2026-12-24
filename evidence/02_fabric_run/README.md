# R2-07: first Fabric run and parity with DuckDB

**Status: passed (22 Dec 2026).** The project loads, builds, tests and publishes on Microsoft Fabric.
All 38 published tables match the DuckDB build, and 23 of 23 control totals match.

It ran on a free 60-day Fabric trial (F4, Central India), signed in as the project owner through the
Azure CLI. The recovery rehearsal followed the same day (R2-08, `../02_recovery/`). The scheduled load
and the service principal followed on 24 Dec (`../02_weekly_load/`). The Power BI model on Direct Lake followed in R3-06 (`../03_service/`).

## Results

| Step | Result | Evidence |
|---|---|---|
| Load the 8 raw tables into the Lakehouse | 22,627,890 rows in 83 s | `load_first.log` |
| Load the same delivery again | 8 of 8 unchanged, 0 rows written, 32 s | `load_repeat.log` |
| Source freshness | 8 of 8 passed | `freshness.log` |
| Staged build and tests | 250 of 250 passed, 0 warnings, 199 of them data tests | `release.log` |
| Publish | 38 tables from `retail_staging` to `retail` in one transaction | `release.log` |
| Parity with DuckDB | 38 of 38 tables, 23 of 23 control totals | `parity.md` |
| Offline check, with the new rules | clean | `fabric_compile.md` |

**How exact is "match"?** Most tables, including `fct_sales` and all 20,927,744 rows of `fct_promotions`,
are equal on exact values. The tables marked "rounded to 6 dp" in `parity.md` differ only beyond the sixth
decimal, because the two engines add decimals in a different order. DuckDB differs from itself the
same way between two runs.

## What the first run found

Seven release attempts were blocked or failed before the first good one. Each time the gate held:
nothing was published until every test passed.

| Attempt | What Fabric rejected | Fix |
|---|---|---|
| Freshness | "No column name was specified": the query's column had no name | `macros/landed_at.sql` names it |
| Trial build | dbt-fabric has no macro for table comments (`persist_docs`) | Off for the `fabric` target only (`dbt_project.yml`) |
| Release 1 | "Nested CTE cannot be used in this query": ephemeral models inside statements that already use a CTE | The 4 intermediate models are views on Fabric, never published |
| Releases 2 and 3 | Deadlocks: dbt-fabric renames existing views, and several renames at once lock each other. The first fix dropped the views without telling dbt | `drop_staged_views` drops last release's build views before the build starts |
| Release 4 | 2 tests: "Invalid object name" for a CTE read from a subquery | Rewritten as joins. On DuckDB, old and new return the same rows on clean data and on 4 kinds of corrupted data |
| Release 5 | A mistake in `drop_staged_views` itself: a commit with no open transaction | Removed |
| Release 6 | "Lock request time out": replacing a table waited over 30 s behind a 45 s build | `lock_timeout` 5 minutes (`profiles.yml`) |
| Release 7 | Build green, publishing failed: `set xact_abort` is not supported | `begin try` / `catch` that rolls back. Tested on Fabric with two throwaway tables: a stop after the first table and a missing table both left the live tables unchanged |
| Release 8 | Published, but **parity found a wrong table** (below) | Release 9 is the current one |

**The number that was wrong.** In `fct_campaign_spend_panel`, `days / 7.0` is an exact decimal in T-SQL, cut to
six places: 4.714285 weeks instead of 4.7142857. That moved a household's weekly spend by up to $0.0007.
All 199 tests and all 23 control totals passed with it; only the row-by-row comparison saw it.
The model now divides doubles. DuckDB's own values did not change.

**Checks added,** so these are caught without Fabric: the offline check now rejects `set xact_abort`,
tests that read a CTE from a subquery, ephemeral models and `persist_docs` on Fabric
(`scripts/fabric_compile_offline.py`, `tests/test_fabric_compile.py`). Locks and the decimal division can only
be seen by a real run and the parity check.

**The parity script changed too.** SQL returned about 7,000 rows a second, so 20.9 million rows would have
taken about an hour. Tables over 50,000 rows are now read from the Delta files the Warehouse
publishes in OneLake, and SQL must confirm the row count, column sums and text lengths first. The comparison rule
itself is unchanged. The first version of that reader shifted `fct_baskets` times from UTC to the PC's
time zone, so parity failed on that table; the Warehouse values were right, and the reader is fixed and tested.

The release ran from the working copy on top of commit `8a75ef8`, which is why its ID carries that commit: the
fixes above were committed with this page, after the run.

## Prepared before the run

| Piece | What | File |
|---|---|---|
| Parity check | Reads the 38 published tables from the Warehouse and compares each with the DuckDB build (column names, row counts, EXCEPT ALL both ways), then checks the 23 control totals. Read-only | `scripts/fabric_parity.py` |
| Its tests | 17 tests: it passes on identical data, and fails on a changed value, a repeated row, a missing table, a renamed column, a wrong total, files that lag behind the live table and times shifted to a local time zone | `tests/test_fabric_parity.py` |
| Setup guide | How to get a work account with a personal email, the Azure CLI commands, the parity command, no separate ODBC driver | `docs/fabric_setup.md` |

## Problems found before the run

| Problem | Effect | Fix |
|---|---|---|
| `python -m retail.release --target fabric` also ran the 7 dbt unit tests, whose fixtures are DuckDB SQL (R2-01 says to leave them out on Fabric) | The first release would probably have been blocked | `src/retail/release.py` leaves them out for the `fabric` target only; tested |
| The DuckDB file still holds two tables from the Type 2 demo, which a release never publishes | Parity would have failed with "missing in Fabric" | Left out by name; the remaining 38 equal dbt's own list of published tables |

## Rehearsal, on DuckDB only

A stand-in connection answered the script's queries from the DuckDB build itself: 38 of 38 tables
identical and 23 of 23 totals, on the full data. That shows the script handles every
table and all 20.9 million promotion rows. It said nothing about Fabric, and missed two things: system
table names are case-sensitive there, and reading by SQL is slow.
