# R2-04: Lakehouse loader with a delivery manifest, on a schedule

Acceptance from the plan: "A repeated delivery adds 0 rows". Evidence path: `src/retail/fabric_load.py`.

The acceptance passes on the full data, delivered to a local Lakehouse folder. The
loader uses the same Delta writer and the same code path it uses for OneLake; only
the location changes. The first delivery to Fabric followed in R2-07
(22 Dec 2026, `../02_fabric_run/`): 22,627,890 rows, and a repeat wrote 0.

## What was built

| Piece | File | What it does |
|---|---|---|
| Loader | `src/retail/fabric_load.py` | Writes each landed Parquet file to the Lakehouse as a Delta table, `Tables/<name>` (read by the Warehouse as `<lakehouse>.dbo.<name>`). It appends one row per table per delivery to `Tables/delivery_manifest`. The writer is delta-rs (`deltalake`), not Spark. |
| Delivery manifest | `Tables/delivery_manifest` (Delta) | Per table and delivery: delivery_id, table_name, content_sha256, mode, rows_in_file, action (`loaded` / `unchanged` / `skipped_placeholder`), rows_written, rows_after, table_version, landed_at (UTC). dbt source freshness reads `max(landed_at)` per table on Fabric (`macros/landed_at.sql`, R2-02). |
| Schedule | `.github/workflows/fabric-load.yml` | Mondays 06:00 UTC, plus a manual run with optional tables to skip. Each run lands the files (`retail.ingest`), delivers them (`retail.fabric_load`) and writes the delivery table to the job summary. One load runs at a time and is never cancelled half-way. If Fabric is not configured, it stops after a notice and changes nothing. |
| Check | `scripts/compare_lakehouse_to_landing.py` | Compares each Delta table with its landed file: row counts, then EXCEPT ALL both ways on every column |
| Tests | `tests/test_fabric_load.py` (11) | Repeat, change, placeholder, interrupted run, outside change, bad landing, credentials, freshness columns, workflow |

**How a delivery decides what to do.** A table is rewritten only in these cases:
- its content hash differs from the last delivery loaded;
- the table no longer matches that delivery: it is missing, or has another row count or Delta version.

Otherwise the table is left as it is, and the manifest records `unchanged` with 0 rows written.

**Other rules.**
- Each load replaces the whole table, because the source files are full snapshots. Even a forced reload never duplicates rows.
- A placeholder from a skipped run is never loaded (R1-01), so the table keeps its last real delivery.
- Tables are written before the manifest. If a run stops in between, the next run finds a table with no matching manifest row and reloads it in full.

**Types.**
- R factors land dictionary-encoded and are written as plain strings, because Delta has no dictionary type.
- `transaction_timestamp` lands as a naive nanosecond timestamp. The source stores UTC, so it is written as a UTC microsecond timestamp (Delta `timestamp`, `datetime2` in the SQL endpoint).

## Results on the full data (local Lakehouse)

| Check | Result | Evidence |
|---|---|---|
| First delivery | 8 tables loaded, 22,627,890 rows written (transactions 1,469,307; promotions 20,940,529), all at Delta version 0 | `delivery_run_1.log`, `delivery_manifest.md` |
| **Repeated delivery** | **8 tables unchanged, 0 rows written**; every table keeps its row count and stays at Delta version 0 | `delivery_run_2.log`, `delivery_manifest.md` |
| Content | Every Delta table is identical to its landed file: EXCEPT ALL both ways is 0 / 0 on all 8 tables, with timestamps compared in UTC. As a sensitivity check, comparing in New York time instead makes all 1,469,307 transaction rows differ, so the comparison does detect a shift. | `lakehouse_vs_landing.md`, `lakehouse_vs_landing.log` |

The tests cover the cases the full-data run does not:
- **Changed delivery:** the table is replaced, 70 rows rather than 50 + 70, at version 1.
- **Placeholder:** it is skipped and the table keeps its 50 rows at version 0.
- **Stopped run:** the run stops after the tables but before the manifest; the retry reloads to exactly 50 rows.
- **Outside change:** 5 rows appended by hand are removed by a reload.
- **Bad landing:** a missing landed table, or a landed file whose row count differs from the landing manifest, stops the load.

Full suite: 228 passed, 3 skipped (`pytest.log`); `ruff check .` is clean.

## Security: no credential in Git

Only names are kept in the repository; every value is set in GitHub.

| Setting | Where | Used for |
|---|---|---|
| `FABRIC_WORKSPACE`, `FABRIC_LAKEHOUSE` | repository variables | OneLake path, `abfss://<workspace>@onelake.dfs.fabric.microsoft.com/<lakehouse>.Lakehouse/Tables`. Use the Lakehouse **name**, which dbt also uses in three-part names. |
| `FABRIC_TENANT_ID`, `FABRIC_CLIENT_ID`, `FABRIC_CLIENT_SECRET` | repository secrets | Service principal for OneLake; the same names as the dbt `fabric` target |

Run by hand without a secret, the loader signs in with the Azure CLI (`az login`).
`tests/test_fabric_load.py` checks that the workflow takes every credential from
`secrets.*` and the locations from `vars.*`, and that the job can only read the repository.

## Notes and limits

- **Freshness on each engine.**
  - On Fabric, the scheduled run records even an unchanged delivery, so freshness stays current while the schedule runs and goes stale if it stops. That is what a delivery check should catch.
  - On DuckDB, `data/landing/manifest.json` keeps the time the content was last landed. A local warehouse that is not re-landed will warn after 8 days.
- **Memory.** Landing the 20.9M-row promotions file needs several GB of memory. The data pipeline CI skips it, but the load workflow lands everything. If a runner runs out of memory, `skip_tables: promotions` keeps the last promotions delivery in the Lakehouse.
- **Old Delta files.** A reload leaves old Delta files for time travel. Fabric's table maintenance cleans them up; the loader does not vacuum.
- **OneLake.** Deliveries by hand, signed in with the Azure CLI, work (R2-07). The service principal sign-in and the weekly schedule have not been run with Fabric connected: the workflow stops with a notice until its settings exist.
