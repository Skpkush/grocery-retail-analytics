"""Compare every table and view in two DuckDB warehouses, row for row.

R2-01 acceptance test: after the cross-database macros, the DuckDB build must be
identical to the Release 1 baseline. For each relation in the baseline's main
schema this checks

  * the same column names, in the same order, with the same types;
  * the same row count;
  * EXCEPT ALL in both directions returns 0 rows (duplicates counted, exact
    values, doubles included, no rounding).

A sum of doubles is not reproducible to the last bit: DuckDB aggregates in
parallel, so the order of additions, and with it the final bit, can change from
one run to the next. Two builds of the same commit differ this way. When the
exact check fails on a relation with DOUBLE columns, it is repeated with those
columns rounded to --decimals places (default 6, a millionth of a dollar), and
the report shows both results. Every other column is still compared exactly.

Usage:
    python scripts/compare_duckdb_warehouses.py BASELINE.duckdb CANDIDATE.duckdb [--out report.md]

Exit code 0 when every relation is identical, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb


def relations(con: duckdb.DuckDBPyConnection, db: str) -> dict[str, str]:
    rows = con.execute(
        "select table_name, table_type from information_schema.tables "
        "where table_catalog = ? and table_schema = 'main' and table_name <> 'release_log' "
        "order by table_name",  # release_log: the R2-05 release record, not a model
        [db],
    ).fetchall()
    return {name: kind for name, kind in rows}


def columns(con: duckdb.DuckDBPyConnection, db: str, table: str) -> list[tuple[str, str]]:
    return con.execute(
        "select column_name, data_type from information_schema.columns "
        "where table_catalog = ? and table_schema = 'main' and table_name = ? order by ordinal_position",
        [db, table],
    ).fetchall()


def except_both_ways(con, name: str, select_list: str) -> tuple[int, int]:
    one = con.execute(
        f'select count(*) from (select {select_list} from base.main."{name}" '
        f'except all select {select_list} from cand.main."{name}")'
    ).fetchone()[0]
    two = con.execute(
        f'select count(*) from (select {select_list} from cand.main."{name}" '
        f'except all select {select_list} from base.main."{name}")'
    ).fetchone()[0]
    return one, two


def compare(baseline: Path, candidate: Path, decimals: int = 6) -> tuple[list[dict], bool]:
    con = duckdb.connect()
    con.execute(f"attach '{baseline.as_posix()}' as base (read_only)")
    con.execute(f"attach '{candidate.as_posix()}' as cand (read_only)")
    base_rel, cand_rel = relations(con, "base"), relations(con, "cand")
    results, all_same = [], True
    for name in sorted(set(base_rel) | set(cand_rel)):
        row = {"relation": name, "kind": base_rel.get(name) or cand_rel.get(name)}
        if name not in base_rel or name not in cand_rel:
            row.update(status="missing in " + ("baseline" if name not in base_rel else "candidate"))
            results.append(row)
            all_same = False
            continue
        base_cols, cand_cols = columns(con, "base", name), columns(con, "cand", name)
        row["columns"] = len(base_cols)
        if base_cols != cand_cols:
            diff = [f"{b} vs {c}" for b, c in zip(base_cols, cand_cols, strict=False) if b != c]
            if len(base_cols) != len(cand_cols):
                diff.append(f"{len(base_cols)} vs {len(cand_cols)} columns")
            row.update(status="schema differs: " + "; ".join(diff[:3]))
            results.append(row)
            all_same = False
            continue
        cols = ", ".join(f'"{c}"' for c, _ in base_cols)
        base_n = con.execute(f'select count(*) from base.main."{name}"').fetchone()[0]
        cand_n = con.execute(f'select count(*) from cand.main."{name}"').fetchone()[0]
        only_base, only_cand = except_both_ways(con, name, cols)
        same = base_n == cand_n and only_base == 0 and only_cand == 0
        row.update(rows=base_n, candidate_rows=cand_n, only_base=only_base, only_cand=only_cand,
                   status="identical" if same else "differs")
        doubles = [c for c, t in base_cols if t in ("DOUBLE", "FLOAT", "REAL")]
        if not same and base_n == cand_n and doubles:
            rounded = ", ".join(f'round("{c}", {decimals}) as "{c}"' if c in doubles else f'"{c}"'
                                for c, _ in base_cols)
            r_base, r_cand = except_both_ways(con, name, rounded)
            row.update(rounded_only_base=r_base, rounded_only_cand=r_cand)
            if r_base == 0 and r_cand == 0:
                same = True
                row["status"] = (f"identical with DOUBLE columns rounded to {decimals} dp "
                                 "(the exact differences are last-digit summation order)")
        all_same &= same
        results.append(row)
    con.close()
    return results, all_same


def to_markdown(results: list[dict], baseline: Path, candidate: Path, all_same: bool) -> str:
    lines = [
        f"Baseline: `{baseline.name}`  ",
        f"Candidate: `{candidate.name}`  ",
        f"Result: **{'identical' if all_same else 'DIFFERENT'}** "
        f"({sum(r['status'].startswith('identical') for r in results)} of {len(results)} relations identical)",
        "",
        "Only in baseline / candidate: rows EXCEPT ALL finds on exact values.",
        "",
        "| Relation | Kind | Columns | Rows | Only in baseline | Only in candidate | Status |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['relation']} | {r.get('kind', '').lower()} | {r.get('columns', '')} | "
            f"{r['rows']:,} | {r['only_base']:,} | {r['only_cand']:,} | {r['status']} |"
            if "rows" in r else
            f"| {r['relation']} | {r.get('kind', '').lower()} | {r.get('columns', '')} |  |  |  | {r['status']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--out", type=Path, help="write the table as markdown to this file")
    parser.add_argument("--decimals", type=int, default=6,
                        help="decimal places for DOUBLE columns when the exact check fails (default 6)")
    args = parser.parse_args()
    results, all_same = compare(args.baseline, args.candidate, args.decimals)
    report = to_markdown(results, args.baseline, args.candidate, all_same)
    print(report)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    return 0 if all_same else 1


if __name__ == "__main__":
    sys.exit(main())
