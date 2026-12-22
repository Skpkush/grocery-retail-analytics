"""R2-07: compare the Fabric Warehouse with the DuckDB build, table by table.

Reads every published table from the Warehouse's live schema, copies it to a
local DuckDB file, and compares that copy with the DuckDB baseline using the
same rule as R2-01 (scripts/compare_duckdb_warehouses.py): same columns, same
row count, EXCEPT ALL 0 rows both ways, with DOUBLE columns also tried at 6
decimal places. Then it runs the 23 control totals on the copy; the two that
count raw files count the Lakehouse tables instead.

Tables over BIG_ROWS rows are read from the Delta files the Warehouse publishes
in OneLake (the files Direct Lake reads), because SQL returns about 7,000 rows a
second and the promotions table has 20.9 million. For each of them, SQL must
report the same row count, the same sum of every number column and the same
total length of every text column as the copy, so files that lag behind the live table cannot pass.

It only reads from Fabric. It connects with the `fabric` target in
profiles.yml, so it uses the same settings and sign-in as dbt.

    python scripts/fabric_parity.py --out evidence/02_fabric_run/parity.md
    python scripts/fabric_parity.py --tables dim_date fct_baskets   # a quick look

What the copy converts, so that only values are compared: a Warehouse column
arrives in its T-SQL type (bit, datetime2, float...) and is cast to the
baseline's DuckDB type. A value that does not fit stops the run. The T-SQL
types themselves are checked by the dbt contracts, inside Fabric.

Exit code 0 when every table and every control total matches, 1 otherwise.
"""

from __future__ import annotations

import argparse
import math
import os
import re
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import control_totals  # noqa: E402
from compare_duckdb_warehouses import columns, compare, relations  # noqa: E402

BATCH_ROWS = 100_000
BIG_ROWS = 50_000
# Left in a DuckDB build by the Type 2 history demo (R2-03). A release never publishes them.
DEMO_TABLES = {"snap_household_history_demo", "type2_demo_household_changes"}
NUMBER_TYPES = {"DOUBLE", "FLOAT", "INTEGER", "BIGINT", "SMALLINT", "TINYINT", "HUGEINT"}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _name(value: str) -> str:
    """A schema, table or column name that is safe to place in SQL."""
    if not NAME.fullmatch(value):
        raise SystemExit(f"unexpected name: {value!r}")
    return value


def connect():
    """Open the Warehouse with dbt's own `fabric` target (settings and sign-in)."""
    if not os.getenv("FABRIC_SQL_ENDPOINT"):
        raise SystemExit("FABRIC_SQL_ENDPOINT is not set: see docs/fabric_setup.md, step 4")
    import mssql_python
    from dbt.adapters.fabric.fabric_credentials import FabricCredentials
    from dbt.adapters.fabric.fabric_token_provider import FabricTokenProvider

    auth = os.getenv("FABRIC_AUTH", "cli")
    principal = auth.lower() in ("serviceprincipal", "activedirectoryserviceprincipal")
    credentials = FabricCredentials(
        host=os.environ["FABRIC_SQL_ENDPOINT"], database=os.getenv("FABRIC_WAREHOUSE", "retail_warehouse"),
        schema=os.getenv("FABRIC_SCHEMA", "retail"),
        authentication="ActiveDirectoryServicePrincipal" if principal else auth,
        tenant_id=os.getenv("FABRIC_TENANT_ID"), client_id=os.getenv("FABRIC_CLIENT_ID"),
        client_secret=os.getenv("DBT_ENV_SECRET_FABRIC_CLIENT_SECRET"))
    text = f"Server={credentials.host};Database={credentials.database};Encrypt=yes;TrustServerCertificate=no"
    if principal:
        text += (f";Authentication=ActiveDirectoryServicePrincipal;UID={{{credentials.client_id}}}"
                 f";PWD={{{credentials.client_secret}}}")
    return mssql_python.connect(text, autocommit=True,
                                attrs_before=FabricTokenProvider(credentials).get_sql_attrs_before())


def published(baseline: Path) -> dict[str, list[tuple[str, str]]]:
    """The tables a release publishes, with the baseline's column names and types."""
    con = duckdb.connect()
    con.execute(f"attach '{baseline.as_posix()}' as base (read_only)")
    try:
        return {name: columns(con, "base", name)
                for name, kind in relations(con, "base").items()
                if kind == "BASE TABLE" and name not in DEMO_TABLES}
    finally:
        con.close()


def big_tables(baseline: Path, tables: dict) -> set[str]:
    con = duckdb.connect(str(baseline), read_only=True)
    try:
        return {t for t in tables if con.execute(f'select count(*) from "{t}"').fetchone()[0] > BIG_ROWS}
    finally:
        con.close()


def fabric_columns(connection, schema: str) -> dict[str, list[tuple[str, str]]]:
    cursor = connection.cursor()
    # Capitals: the Warehouse's collation makes system names case-sensitive too.
    cursor.execute("select TABLE_NAME, COLUMN_NAME, DATA_TYPE from INFORMATION_SCHEMA.COLUMNS "
                   f"where TABLE_SCHEMA = '{_name(schema)}' order by TABLE_NAME, ORDINAL_POSITION")
    found: dict[str, list[tuple[str, str]]] = {}
    for table, column, kind in cursor.fetchall():
        found.setdefault(table, []).append((column, kind))
    return found


def copy_table(connection, schema: str, table: str, wanted: list[tuple[str, str]],
               con: duckdb.DuckDBPyConnection) -> int:
    """Stream one Warehouse table into the local copy, in the baseline's types."""
    cursor = connection.cursor()
    listed = ", ".join(f"[{_name(c)}]" for c, _ in wanted)
    cursor.execute(f"select {listed} from [{_name(schema)}].[{_name(table)}]")
    _create(con, table, wanted)
    for batch in cursor.arrow_reader(batch_size=BATCH_ROWS):
        if batch.num_rows:
            _insert(con, table, wanted, batch)
    cursor.close()
    return con.execute(f'select count(*) from "{table}"').fetchone()[0]


def _create(con: duckdb.DuckDBPyConnection, table: str, wanted: list[tuple[str, str]]) -> None:
    con.execute(f'create table "{table}" (' + ", ".join(f'"{c}" {t}' for c, t in wanted) + ")")


def _insert(con: duckdb.DuckDBPyConnection, table: str, wanted: list[tuple[str, str]], rows) -> None:
    """Append Arrow rows (a batch or a reader), cast to the baseline's types."""
    con.register("batch", rows)
    con.execute(f'insert into "{table}" select ' + ", ".join(f'cast("{c}" as {t})' for c, t in wanted) + " from batch")
    con.unregister("batch")


def onelake_reader(schema: str, table: str):
    """Stream a Warehouse table from the Delta files it publishes in OneLake."""
    from deltalake import DeltaTable, QueryBuilder

    from retail.fabric_load import ONELAKE, onelake_options

    if not (workspace := os.getenv("FABRIC_WORKSPACE")):
        raise SystemExit("FABRIC_WORKSPACE is not set: see docs/fabric_setup.md, step 4")
    warehouse = os.getenv("FABRIC_WAREHOUSE", "retail_warehouse")
    files = DeltaTable(f"abfss://{workspace}@{ONELAKE}/{warehouse}.Warehouse/Tables/{_name(schema)}/{_name(table)}",
                       storage_options=onelake_options())
    return pa.RecordBatchReader.from_stream(QueryBuilder().register("t", files).execute("select * from t"))


def copy_files(connection, schema: str, table: str, wanted: list[tuple[str, str]],
               con: duckdb.DuckDBPyConnection, read) -> int:
    """Copy a big table from its Delta files, then make SQL confirm the files are current."""
    _create(con, table, wanted)
    _insert(con, table, wanted, read(schema, table))
    numbers = [_name(c) for c, t in wanted if t in NUMBER_TYPES]
    texts = [_name(c) for c, t in wanted if t == "VARCHAR"]  # length in UTF-8 bytes on both sides
    cursor = connection.cursor()
    cursor.execute("select count_big(*)" + "".join(f", sum(cast([{c}] as float))" for c in numbers)
                   + "".join(f", sum(cast(datalength([{c}]) as float))" for c in texts)
                   + f" from [{_name(schema)}].[{_name(table)}]")
    live = cursor.fetchone()
    copied = con.execute("select count(*)" + "".join(f', sum(cast("{c}" as double))' for c in numbers)
                         + "".join(f', sum(cast(strlen("{c}") as double))' for c in texts)
                         + f' from "{table}"').fetchone()
    for name, a, b in zip(["row count", *numbers, *texts], live, copied, strict=True):
        if (a is None) != (b is None) or (a is not None and not math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6)):
            raise SystemExit(f"{table}: the OneLake files do not match the live table ({name}: {a} live, {b} in files). "
                             "The Warehouse may still be publishing them: wait a minute and run this again.")
    return copied[0]


def lakehouse_count(connection, lakehouse: str, table: str) -> int:
    cursor = connection.cursor()
    cursor.execute(f"select count_big(*) from [{_name(lakehouse)}].[dbo].[{_name(table)}]")
    return cursor.fetchone()[0]


def totals(connection, copy: Path, lakehouse: str) -> list[dict]:
    """The control totals on the copy; raw-file counts come from the Lakehouse."""
    con = duckdb.connect(str(copy), read_only=True)
    results = []
    try:
        for name, expected, sql in control_totals.CHECKS:
            raw = re.fullmatch(r"SELECT count\(\*\) FROM read_parquet\('\{landing\}/(\w+)\.parquet'\)", sql)
            actual = (lakehouse_count(connection, lakehouse, raw.group(1)) if raw
                      else con.execute(sql).fetchone()[0])
            actual = None if actual is None else float(actual)
            results.append({"check": name, "expected": expected, "actual": actual,
                            "ok": actual is not None and abs(actual - expected) < 0.005})
    finally:
        con.close()
    return results


def run(connection, baseline: Path, copy: Path, schema: str, lakehouse: str,
        only: list[str] | None = None, read=onelake_reader) -> tuple[list[dict], list[dict]]:
    """(one row per table, one row per control total); totals are skipped with `only`."""
    tables = published(baseline)
    if unknown := set(only or ()) - set(tables):
        raise SystemExit(f"not a published table: {', '.join(sorted(unknown))}")
    tables = {name: cols for name, cols in tables.items() if not only or name in only}
    big = big_tables(baseline, tables)
    found = fabric_columns(connection, schema)
    problems: dict[str, str] = {}
    con = duckdb.connect(str(copy))
    con.execute("set TimeZone = 'UTC'")  # Delta labels datetime2 as UTC; otherwise a cast shifts it to local time
    try:
        for name, cols in tables.items():
            if name not in found:
                problems[name] = "missing in Fabric"
            elif [c for c, _ in found[name]] != [c for c, _ in cols]:
                problems[name] = "column names or order differ"
            else:
                rows = (copy_files(connection, schema, name, cols, con, read) if name in big
                        else copy_table(connection, schema, name, cols, con))
                print(f"{name}: {rows:,} rows read{' from OneLake' if name in big else ''}", flush=True)
    finally:
        con.close()
    compared, _ = compare(baseline, copy)
    rows = [{**r, "status": problems.get(r["relation"], r["status"])}
            for r in compared if r["relation"] in tables]
    return rows, [] if only or problems else totals(connection, copy, lakehouse)


def to_markdown(rows: list[dict], checks: list[dict]) -> str:
    same = sum(r["status"].startswith("identical") for r in rows)
    lines = [f"# Fabric and DuckDB parity, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC", "",
             "Produced by `python scripts/fabric_parity.py`. Fabric: the live schema of the Warehouse. "
             "Baseline: the DuckDB build. Tables over "
             f"{BIG_ROWS:,} rows were read from the Warehouse's own Delta files in OneLake, after SQL confirmed the "
             "same row count, column sums and text lengths.", "",
             f"## Tables: {same} of {len(rows)} identical", "",
             "| Table | Columns | Rows in DuckDB | Rows in Fabric | Only in DuckDB | Only in Fabric | Status |",
             "|---|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        numbers = [f"{r[k]:,}" if k in r else "" for k in
                   ("columns", "rows", "candidate_rows", "only_base", "only_cand")]
        lines.append(f"| {r['relation']} | {' | '.join(numbers)} | {r['status']} |")
    lines += ["", "\"Only in\" counts rows EXCEPT ALL finds on exact values, before any rounding.", ""]
    if checks:
        good = sum(c["ok"] for c in checks)
        lines += [f"## Control totals: {good} of {len(checks)} match", "",
                  "| Check | Expected | Fabric | Result |", "|---|---:|---:|---|"]
        lines += [f"| {c['check']} | {control_totals._fmt(c['expected'])} | {control_totals._fmt(c['actual'])} | "
                  f"{'match' if c['ok'] else '**MISMATCH**'} |" for c in checks]
    else:
        lines.append("Control totals were not run: they need every table.")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", type=Path, default=control_totals.WAREHOUSE)
    parser.add_argument("--tables", nargs="+", help="only these tables (skips the control totals)")
    parser.add_argument("--out", type=Path, help="write the report as Markdown to this file")
    args = parser.parse_args()
    connection = connect()
    try:
        with tempfile.TemporaryDirectory(prefix="fabric_parity_") as folder:
            rows, checks = run(connection, args.baseline, Path(folder) / "fabric_copy.duckdb",
                               os.getenv("FABRIC_SCHEMA", "retail"),
                               os.getenv("FABRIC_LAKEHOUSE", "retail_lakehouse"), args.tables)
    finally:
        connection.close()
    report = to_markdown(rows, checks)
    print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
    good = all(r["status"].startswith("identical") for r in rows) and all(c["ok"] for c in checks)
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
