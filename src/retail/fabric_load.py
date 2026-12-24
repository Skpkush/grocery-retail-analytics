"""Load: deliver the landed Parquet files to a Lakehouse as Delta tables (R2-04).

Each source table is written to the Lakehouse as a Delta table (Tables/<name>),
which the Fabric Warehouse reads as <lakehouse>.dbo.<name> (models/staging/
_sources.yml). A delivery manifest, the Delta table Tables/delivery_manifest,
gets one row per table per delivery. It records:

  * what arrived: content hash, rows in the file, landing mode;
  * what the loader did: loaded / unchanged / skipped_placeholder, rows written,
    rows after, the table's Delta version;
  * when: landed_at (UTC), which dbt source freshness reads on Fabric
    (macros/landed_at.sql).

A repeated delivery adds 0 rows. A table is rewritten only when its content
differs from the last delivery that was loaded, or when the table no longer
matches that delivery (missing, other row count, other Delta version). Otherwise
it is left as it is, and the manifest records the delivery as "unchanged" with 0
rows written. Each delivery replaces the whole table (the source files are full
snapshots), so even a forced reload never duplicates rows.

A placeholder landed by a skipped run (RETAIL_SKIP_TABLES, R1-01) is never
loaded: the table keeps its last real delivery.

Where it writes:
  * Fabric (FABRIC_WORKSPACE and FABRIC_LAKEHOUSE set): the Lakehouse in OneLake,
    abfss://<workspace>@onelake.dfs.fabric.microsoft.com/<lakehouse>.Lakehouse/Tables.
    It signs in with a service principal (FABRIC_TENANT_ID, FABRIC_CLIENT_ID and
    DBT_ENV_SECRET_FABRIC_CLIENT_SECRET, from GitHub secrets), or with the Azure CLI
    login when no secret is set. Nothing secret is in the repository.
  * Otherwise: a local folder with the same layout, data/lakehouse/Tables
    (RETAIL_LAKEHOUSE_DIR moves it). This uses the same Delta writer (delta-rs,
    no Spark), so the tests and evidence exercise the real code path.

    python -m retail.fabric_load                 # every table
    python -m retail.fabric_load --tables campaigns products
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds

from retail.config import DATA_DIR, LANDING_DIR, SOURCE_FILES

logger = logging.getLogger("retail")

MANIFEST_TABLE = "delivery_manifest"
ONELAKE = "onelake.dfs.fabric.microsoft.com"

MANIFEST_SCHEMA = pa.schema([
    ("delivery_id", pa.string()),
    ("table_name", pa.string()),
    ("content_sha256", pa.string()),
    ("mode", pa.string()),
    ("rows_in_file", pa.int64()),
    ("action", pa.string()),
    ("rows_written", pa.int64()),
    ("rows_after", pa.int64()),
    ("table_version", pa.int64()),
    ("landed_at", pa.timestamp("us", tz="UTC")),
])


@dataclass(frozen=True)
class Lakehouse:
    """The Tables folder of a Lakehouse: a OneLake URI or a local folder."""

    tables_uri: str
    storage_options: dict[str, str] | None = None

    def uri(self, table: str) -> str:
        return f"{self.tables_uri.rstrip('/')}/{table}"

    @property
    def is_fabric(self) -> bool:
        return self.tables_uri.startswith("abfss://")

    @classmethod
    def from_env(cls) -> Lakehouse:
        workspace, lakehouse = os.getenv("FABRIC_WORKSPACE"), os.getenv("FABRIC_LAKEHOUSE")
        if workspace and lakehouse:
            return cls(f"abfss://{workspace}@{ONELAKE}/{lakehouse}.Lakehouse/Tables", onelake_options())
        local = Path(os.getenv("RETAIL_LAKEHOUSE_DIR", DATA_DIR / "lakehouse")) / "Tables"
        local.mkdir(parents=True, exist_ok=True)
        return cls(local.resolve().as_posix())


def onelake_options() -> dict[str, str]:
    """delta-rs storage options for OneLake, from the environment only."""
    options = {"use_fabric_endpoint": "true"}
    secret = os.getenv("DBT_ENV_SECRET_FABRIC_CLIENT_SECRET")
    if secret:
        options.update({
            "azure_tenant_id": os.environ["FABRIC_TENANT_ID"],
            "azure_client_id": os.environ["FABRIC_CLIENT_ID"],
            "azure_client_secret": secret,
        })
    else:
        options["use_azure_cli"] = "true"
    return options


@dataclass
class Delivery:
    """What happened to one table in one delivery: one row of the manifest."""

    delivery_id: str
    table_name: str
    content_sha256: str | None
    mode: str
    rows_in_file: int
    action: str
    rows_written: int
    rows_after: int
    table_version: int
    landed_at: datetime


def delta_schema(schema: pa.Schema) -> pa.Schema:
    """The landed schema in types Delta and the Fabric SQL endpoint read.

    R factors land as dictionary-encoded strings (Delta has no dictionary type),
    and transaction_timestamp as a nanosecond timestamp with no zone: the source
    stores UTC, so it is written as a UTC microsecond timestamp (Delta
    `timestamp`, datetime2 in the SQL endpoint).
    """
    fields = []
    for field in schema:
        kind = field.type
        if pa.types.is_dictionary(kind):
            kind = kind.value_type
        if pa.types.is_large_string(kind):
            kind = pa.string()
        if pa.types.is_timestamp(kind):
            kind = pa.timestamp("us", tz="UTC")
        fields.append(pa.field(field.name, kind, field.nullable))
    return pa.schema(fields)


def _reader(path: Path) -> tuple[pa.RecordBatchReader, int]:
    dataset = ds.dataset(path, format="parquet")
    target = delta_schema(dataset.schema)

    def batches():
        for batch in dataset.to_batches(batch_size=1 << 20):
            yield batch.cast(target, safe=True)

    return pa.RecordBatchReader.from_batches(target, batches()), dataset.count_rows()


def _table_state(lakehouse: Lakehouse, table: str) -> tuple[int, int] | None:
    """(Delta version, rows) of a table, or None when it does not exist."""
    from deltalake import DeltaTable

    uri = lakehouse.uri(table)
    if not DeltaTable.is_deltatable(uri, storage_options=lakehouse.storage_options):
        return None
    delta = DeltaTable(uri, storage_options=lakehouse.storage_options)
    return delta.version(), delta.to_pyarrow_dataset().count_rows()


def read_manifest(lakehouse: Lakehouse) -> list[dict]:
    """Every row of the delivery manifest, oldest first ([] before the first delivery)."""
    from deltalake import DeltaTable

    uri = lakehouse.uri(MANIFEST_TABLE)
    if not DeltaTable.is_deltatable(uri, storage_options=lakehouse.storage_options):
        return []
    rows = DeltaTable(uri, storage_options=lakehouse.storage_options).to_pyarrow_dataset().to_table().to_pylist()
    return sorted(rows, key=lambda r: (r["landed_at"], r["table_name"]))


def _last_loaded(manifest: list[dict], table: str) -> dict | None:
    loaded = [r for r in manifest if r["table_name"] == table and r["action"] == "loaded"]
    return loaded[-1] if loaded else None


def _write_manifest(lakehouse: Lakehouse, deliveries: list[Delivery]) -> None:
    from deltalake import write_deltalake

    table = pa.Table.from_pylist([asdict(d) for d in deliveries], schema=MANIFEST_SCHEMA)
    write_deltalake(lakehouse.uri(MANIFEST_TABLE), table, mode="append",
                    storage_options=lakehouse.storage_options)


def load_table(lakehouse: Lakehouse, name: str, entry: dict | None, landing_dir: Path,
               manifest: list[dict], delivery_id: str, landed_at: datetime) -> Delivery:
    """Deliver one landed table; returns its manifest row (not yet written)."""
    from deltalake import CommitProperties, write_deltalake

    if entry is None:
        raise SystemExit(f"{name} is not landed: run `python -m retail.ingest` first")
    state = _table_state(lakehouse, name)
    common = {"delivery_id": delivery_id, "table_name": name, "landed_at": landed_at,
              "content_sha256": entry.get("raw_sha256"), "mode": entry.get("mode", "unknown")}

    if entry.get("mode") != "real":
        version, rows = state or (-1, 0)
        logger.info("%-22s skipped: the landed file is a %s; the table keeps its last delivery",
                    name, entry.get("mode"))
        return Delivery(**common, rows_in_file=int(entry.get("rows") or 0), action="skipped_placeholder",
                        rows_written=0, rows_after=rows, table_version=version)

    last = _last_loaded(manifest, name)
    reason = None
    if state is None:
        reason = "table does not exist"
    elif last is None:
        reason = "no earlier delivery in the manifest"
    elif last["content_sha256"] != entry.get("raw_sha256"):
        reason = "content changed"
    elif (state[0], state[1]) != (last["table_version"], last["rows_after"]):
        reason = (f"table is at version {state[0]} with {state[1]:,} rows, not version "
                  f"{last['table_version']} with {last['rows_after']:,} as last delivered")
    if reason is None:
        logger.info("%-22s unchanged: 0 rows written (%s rows, version %s)", name, f"{state[1]:,}", state[0])
        return Delivery(**common, rows_in_file=int(entry["rows"]), action="unchanged",
                        rows_written=0, rows_after=state[1], table_version=state[0])

    reader, rows_in_file = _reader(landing_dir / f"{name}.parquet")
    if rows_in_file != entry.get("rows"):
        raise SystemExit(f"{name}: landed file has {rows_in_file:,} rows, the landing manifest says {entry.get('rows')}")
    write_deltalake(
        lakehouse.uri(name), reader, mode="overwrite", schema_mode="overwrite",
        storage_options=lakehouse.storage_options,
        commit_properties=CommitProperties(custom_metadata={
            "retail.delivery_id": delivery_id, "retail.content_sha256": str(entry.get("raw_sha256"))}),
    )
    version, rows_after = _table_state(lakehouse, name)
    logger.info("%-22s loaded %s rows, version %s (%s)", name, f"{rows_after:,}", version, reason)
    return Delivery(**common, rows_in_file=rows_in_file, action="loaded",
                    rows_written=rows_after, rows_after=rows_after, table_version=version)


def deliver(lakehouse: Lakehouse | None = None, landing_dir: Path = LANDING_DIR,
            tables: tuple[str, ...] | None = None) -> list[Delivery]:
    """Deliver the landed tables to the Lakehouse and append the manifest rows.

    Tables are written before the manifest. If a run stops in between, the next
    run sees a table that does not match the last recorded delivery and reloads
    it in full, so no rows are lost or duplicated.
    """
    lakehouse = lakehouse or Lakehouse.from_env()
    manifest_path = landing_dir / "manifest.json"
    landing = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest = read_manifest(lakehouse)
    landed_at = datetime.now(UTC)
    delivery_id = f"{landed_at:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"
    deliveries = [load_table(lakehouse, name, landing.get(name), landing_dir, manifest, delivery_id, landed_at)
                  for name in (tables or tuple(SOURCE_FILES))]
    _write_manifest(lakehouse, deliveries)
    return deliveries


def summary(deliveries: list[Delivery]) -> str:
    lines = ["| Table | Action | Rows in file | Rows written | Rows after | Delta version |",
             "|---|---|---:|---:|---:|---:|"]
    for d in deliveries:
        lines.append(f"| {d.table_name} | {d.action} | {d.rows_in_file:,} | {d.rows_written:,} | "
                     f"{d.rows_after:,} | {d.table_version} |")
    return "\n".join(lines)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tables", nargs="+", choices=list(SOURCE_FILES), help="only these tables")
    args = parser.parse_args()
    lakehouse = Lakehouse.from_env()
    logger.info("delivering to %s", lakehouse.tables_uri if not lakehouse.is_fabric else "the Fabric Lakehouse")
    deliveries = deliver(lakehouse, tables=tuple(args.tables) if args.tables else None)
    print(summary(deliveries))


if __name__ == "__main__":
    main()
