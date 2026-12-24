# F04: corrections older than the reload window

**Status: passed (22 Dec 2026)** on the CI sample, on the full data (DuckDB) and on Fabric.

A normal release rereads the last 3 days of `fct_sales` and the latest week of `fct_promotions`. A correction
older than that needs an explicit backfill. Until today the release command had none: a plain
`dbt build --full-refresh` writes straight to the live tables, without the staging gate. The fix is
`python -m retail.release --full-refresh`.

## Results

"Wrong rows" are rows in the table but not in a clean rebuild, and the reverse.

| Where | Old correction | Wrong rows after a normal run | Wrong rows after the backfill |
|---|---|---|---|
| CI sample | The oldest sale moved to another product | 1 / 1, **release promoted, every test passed** | 0 / 0 |
| CI sample | First promotion week with other mailers | More than 0, **same release** | 0 / 0 |
| CI sample | The oldest sale also worth $1 more | Release **blocked** by `assert_sales_value_reconciles_to_the_cent` | 0 / 0 |
| Full data, DuckDB | The oldest sale moved to another product | 1 / 1, every selected test passed | 0 / 0 |
| Full data, DuckDB | First promotion week with other mailers | 177,874 / 177,874, every selected test passed | 0 / 0 |
| Full data, Fabric | The oldest sale moved to another product | 1 / 1, **all 199 data tests passed** | 0 / 0 |

On the CI sample, five analysis tables and the monthly household table were also compared with a clean rebuild: no difference
(DOUBLE columns at 6 decimals). On Fabric, `fct_sales` was compared with its source view.

## On Fabric

`python scripts/backfill_rehearsal.py`, output in `fabric_drill.log`. Both trial builds stopped in the staging schema,
so the live tables never showed the changed sale; their fingerprints did not change. The last step delivered the
original file and published with `--full-refresh`. Afterwards `parity_after_backfill.md`: 38 of 38 tables and 23 of 23 control totals match DuckDB.

| Run on Fabric | Build and tests only | With publishing |
|---|---:|---:|
| Normal | 196 s | 235 and 243 s (R2-08, same day) |
| `--full-refresh` | 148 s | 217 and 254 s |

Both kinds take about the same time. These are a few runs on an F4 trial, not a benchmark; the local test suite was
running on the same computer during the 254 s one.

## Full refresh is now the default on Fabric

Because it takes about as long and closes the gap, `python -m retail.release --target fabric` does a full refresh since
22 Dec 2026. `--incremental` turns that off. DuckDB releases stay incremental unless `--full-refresh` is given.
Checked on Fabric with the plain command (`fabric_default_release.log`): promoted after a
full refresh, 250 of 250 passed, same row counts in all 38 tables. 33 tables have the same checksum as before the
release. The other 5 hold floating-point sums whose last digit depends on the order of addition; compared with
DuckDB, they are identical at 6 decimals.

The drill above ran before this change; its "normal" step now passes `--incremental`, which was the default then.

## Limits

- **An incremental release cannot detect an old correction that keeps the totals.** On DuckDB, or with `--incremental`,
  somebody has to know that history changed and run a full refresh. The runbook says so (`docs/recovery.md`, F04).
- The promotion correction was not repeated on Fabric; only the sales one was.

Tests: `tests/test_backfill.py` (output: `tests.log`).
