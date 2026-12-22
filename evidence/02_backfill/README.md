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
| `--full-refresh` | 148 s | 217 s |

The full refresh was not slower. These are single runs on an idle F4 trial, so they do not show that it is faster.

## Limits

- **A normal release cannot detect an old correction that keeps the totals.** Somebody has to know that history changed and
  run the backfill. The runbook says so (`docs/recovery.md`, F04).
- The promotion correction was not repeated on Fabric; only the sales one was.

Tests: `tests/test_backfill.py` (output: `tests.log`).
