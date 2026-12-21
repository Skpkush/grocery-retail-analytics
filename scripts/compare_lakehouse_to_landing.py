"""Check that each Lakehouse Delta table holds exactly its landed Parquet file (R2-04).

For every table: rows in the landed file, rows in the Delta table's current
version, and EXCEPT ALL both ways on every column (DuckDB). The loader writes
transaction_timestamp as UTC, so it is compared in UTC; R factor columns are
compared as text. Works on the local Lakehouse folder (data/lakehouse/Tables,
or RETAIL_LAKEHOUSE_DIR).

    python scripts/compare_lakehouse_to_landing.py [--out evidence/02_lakehouse/lakehouse_vs_landing.md]

Exit code 0 when every table matches.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail.config import LANDING_DIR, SOURCE_FILES  # noqa: E402
from retail.fabric_load import Lakehouse  # noqa: E402


def compare(con: duckdb.DuckDBPyConnection, lakehouse: Lakehouse, name: str) -> tuple:
    from deltalake import DeltaTable

    delta = DeltaTable(lakehouse.uri(name))
    files = ", ".join(f"'{uri}'" for uri in delta.file_uris())
    landed = f"read_parquet('{(LANDING_DIR / f'{name}.parquet').as_posix()}')"
    loaded = f"read_parquet([{files}])" if files else None
    columns = [r[0] for r in con.execute(f"describe select * from {landed}").fetchall()]
    types = dict(con.execute(f"describe select * from {loaded}").fetchall()[i][:2]
                 for i in range(len(columns))) if loaded else {}

    def select(source: str, side: str) -> str:
        # DuckDB reads the landed R factors as VARCHAR already; only the UTC
        # timestamps written by the loader need turning back into plain timestamps.
        parts = [f'cast("{c}" as timestamp) as "{c}"'
                 if side == "delta" and types.get(c, "").startswith("TIMESTAMP WITH TIME ZONE") else f'"{c}"'
                 for c in columns]
        return f"select {', '.join(parts)} from {source}"

    rows_landed = con.execute(f"select count(*) from {landed}").fetchone()[0]
    if loaded is None:
        return name, rows_landed, 0, delta.version(), None, None
    rows_delta = con.execute(f"select count(*) from {loaded}").fetchone()[0]
    left = select(landed, "landed")
    right = select(loaded, "delta")
    only_landed = con.execute(f"select count(*) from ({left} except all {right})").fetchone()[0]
    only_delta = con.execute(f"select count(*) from ({right} except all {left})").fetchone()[0]
    return name, rows_landed, rows_delta, delta.version(), only_landed, only_delta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    lakehouse = Lakehouse.from_env()
    con = duckdb.connect()
    con.execute("set TimeZone = 'UTC'")
    results = [compare(con, lakehouse, name) for name in SOURCE_FILES]
    ok = all(r[1] == r[2] and r[4] == 0 and r[5] == 0 for r in results)
    lines = [
        "# Lakehouse Delta tables vs landed Parquet files",
        "",
        f"Result: **{'every table identical' if ok else 'MISMATCH'}** "
        "(EXCEPT ALL both ways on every column; timestamps compared in UTC).",
        "",
        "| Table | Rows landed | Rows in Delta | Delta version | Only in landed | Only in Delta |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, landed, delta, version, only_l, only_d in results:
        lines.append(f"| {name} | {landed:,} | {delta:,} | {version} | {only_l} | {only_d} |")
    report = "\n".join(lines) + "\n"
    print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
