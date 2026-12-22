# R2-07: first Fabric run and parity with DuckDB

**Status: not run yet.** Nothing has been created on or sent to Fabric. This page records what was
prepared; the results go below after the run. Until then the project is *designed and
compiled for Fabric*.

## Prepared (22 Dec 2026)

| Piece | What | File |
|---|---|---|
| Parity check | Reads the 38 published tables from the Warehouse and compares each with the DuckDB build (column names, row counts, EXCEPT ALL both ways), then checks the 23 control totals. Read-only | `scripts/fabric_parity.py` |
| Its tests | 13 tests: it passes on identical data, and fails on a changed value, a repeated row, a missing table, a renamed column and a wrong total | `tests/test_fabric_parity.py` |
| Setup guide | How to get a work account with a personal email, the Azure CLI commands, the parity command, no separate ODBC driver | `docs/fabric_setup.md` |

## Problems found before the run

| Problem | Effect | Fix |
|---|---|---|
| `python -m retail.release --target fabric` also ran the 7 dbt unit tests, whose fixtures are DuckDB SQL (R2-01 says to leave them out on Fabric) | The first release would probably have been blocked | `src/retail/release.py` leaves them out for the `fabric` target only; tested |
| The DuckDB file still holds two tables from the Type 2 demo, which a release never publishes | Parity would have failed with "missing in Fabric" | Left out by name; the remaining 38 equal dbt's own list of published tables |

## Rehearsal, on DuckDB only

A stand-in connection answered the script's queries from the DuckDB build itself: 38 of 38 tables
identical and 23 of 23 totals, on the full data. That shows the script handles every
table and all 20.9 million promotion rows. It says nothing about Fabric: the driver, the sign-in, the
T-SQL and the numbers it produces are first tested by the real run.

## Results

Not run yet. To add: loader summary, dbt freshness, release output, `parity.md`.
