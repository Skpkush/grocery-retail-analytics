# R2-08: recovery rehearsal on Fabric

**Status: passed (22 Dec 2026).** Releases were broken on purpose on the real Fabric workspace, with the
full data, and recovered. Every recovery was timed, and no retry added a duplicate row.

Run with `python scripts/recovery_rehearsal.py`; each step checks its own outcome and stops at the first
surprise. Output: `rehearsal.log`. Tests of the script: `tests/test_recovery_rehearsal.py`.

## Results

| # | What was broken | What happened | Live tables | Time |
|---|---|---|---|---:|
| 1 | A products file with every product twice (184,662 rows) | **Blocked** by the unique test on `product_id`; 168 later steps skipped | All 38 untouched | 74 s to block |
| 2 | A publish stopped after 20 of 38 tables | **Failed** and rolled back | All 38 untouched, including the 20 already replaced | 226 s, build included |
| 3 | Nothing: the same command again after 2 | **Promoted**. Every fact and dimension table has the same row count, so no duplicates | All 38 replaced | **245 s to recover** |
| 4 | The release from 3 counts as wrong: it moved one product to another department, and all 199 data tests passed | **Restore point**: the Warehouse put back in place | Rows and checksums of all 38 equal those before the rehearsal | **17 s to recover** |
| 5 | The wrong products file is still in the Lakehouse | Original file delivered again, then a **new release** | Same row counts; `parity_after_recovery.md`: 38 of 38 tables and 23 of 23 control totals match DuckDB | **262 s to recover** |

"Untouched" means the same `object_id`, creation time, row count and checksum for every table. A table that is
replaced gets a new `object_id`, even when its rows are the same.

## What it showed

- **A restore is fast, but it is not the whole fix.** It does not touch the Lakehouse, so the next release would
  publish the wrong file again. Deliver the right file before any new release (step 5).
- **A restore also undoes the log.** `release_log` lost the three rows written after the restore point. Copy
  the log first; this rehearsal's is below.
- **Readers wait; they never see half a release.** During step 3 a second connection asked two live tables the
  same question every 2 seconds: 90 answers from the old release, 1 from the new one, none mixed and no errors.
  The slowest answer took 45 seconds. The script did not record when, but a query has to wait while the tables are
  being swapped. Times in `rehearsal.log` are local (UTC+5:30).
- **New files reached SQL quickly.** The SQL endpoint showed each new products file 8 to 9 seconds after the load, with
  an explicit refresh.

## Release log before the restore

The three rehearsal rows, which the restore removed:

| Release | Status | Tables | Logged at (UTC) |
|---|---|---:|---|
| `20261222T090500Z-0170fe7` | blocked | 0 | 09:06:12 |
| `20261222T090639Z-0170fe7` | failed | 0 | 09:10:22 |
| `20261222T091029Z-0170fe7` | promoted | 38 | 09:14:29 |

## Limits

- One run of each failure, on an idle F4 trial capacity. The times show the order of magnitude; they are not a guarantee.
- The publish was stopped by a planned error inside the transaction. A lost connection or a paused capacity was not
  rehearsed.
- The restore point was taken just before the rehearsal. Without one, the newest system restore point
  can be up to 8 hours old ([Microsoft](https://learn.microsoft.com/en-us/fabric/data-warehouse/restore-in-place)).
