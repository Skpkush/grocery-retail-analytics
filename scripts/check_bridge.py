"""R1-11 checkpoint: does your own revenue-bridge SQL close to the control totals?

You write the query (no AI, no copying mart_revenue_bridge); this only checks the
answer. It runs your SQL read-only against the warehouse and compares it with the
three bridge control totals in scripts/control_totals.py.

Your query must return one row with three columns:

    sales_change, trips_effect, basket_value_effect     (Q4 minus Q3 2017)

    python scripts/check_bridge.py evidence/01_checkpoint/my_bridge.sql
    python scripts/check_bridge.py evidence/01_checkpoint/my_bridge.sql --log   # also record the attempt

Exit code 0 when all checks pass.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

LOG_PATH = ROOT / "evidence" / "01_checkpoint" / "attempts.md"
COLUMNS = ("sales_change", "trips_effect", "basket_value_effect")
TOLERANCE = 0.005
# The answer has to be built from the star schema, not read back from the finished bridge.
NOT_ALLOWED = re.compile(r"\b(mart_revenue_bridge|revenue_bridge|int_\w+|kpi_by_quarter)\b", re.I)


def targets() -> dict[str, float]:
    """The bridge control totals, read from scripts/control_totals.py (not typed here)."""
    spec = importlib.util.spec_from_file_location("control_totals", ROOT / "scripts" / "control_totals.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    names = {"Bridge Q3 to Q4: sales change": "sales_change",
             "Bridge Q3 to Q4: trips effect": "trips_effect",
             "Bridge Q3 to Q4: basket value effect": "basket_value_effect"}
    return {names[name]: expected for name, expected, _ in module.CHECKS if name in names}


def check_source(sql: str) -> list[str]:
    code = re.sub(r"/\*.*?\*/", " ", re.sub(r"--[^\n]*", " ", sql), flags=re.S)  # comments may name them
    hits = sorted({m.group(0).lower() for m in NOT_ALLOWED.finditer(code)})
    return [f"Uses {h}: build the bridge from fct_sales, fct_baskets and dim_date instead." for h in hits]


def compare(row: dict, expected: dict[str, float]) -> list[tuple[str, bool, str]]:
    """One (check, passed, detail) per check. `row` maps lower-case column names to values."""
    results = []
    for col in COLUMNS:
        if col not in row or row[col] is None:
            results.append((col, False, "column missing (name it exactly as above)"))
            continue
        got = float(row[col])
        ok = abs(got - expected[col]) < TOLERANCE
        results.append((col, ok, f"yours {got:,.2f}" + ("" if ok else f", expected {expected[col]:,.2f}")))
    if all(c in row and row[c] is not None for c in COLUMNS):
        gap = float(row["sales_change"]) - float(row["trips_effect"]) - float(row["basket_value_effect"])
        results.append(("effects add up to the change", abs(gap) < 0.01, f"leftover {gap:,.2f}"))
    return results


def hint(results: list[tuple[str, bool, str]]) -> str | None:
    passed = {name for name, ok, _ in results if ok}
    if "sales_change" not in passed:
        return ("The total change is off: check that you use merchandise lines only and the retailer's "
                "quarters (dim_date), not calendar arithmetic on dates.")
    if {"trips_effect", "basket_value_effect"} - passed:
        if "effects add up to the change" not in passed:
            return ("The total is right but the effects leave a remainder: one quarter's values are being "
                    "used as the base. Re-read the Method section of evidence/01_baseline/revenue_bridge.md.")
        return ("The effects add up but split differently: check what a 'trip' is (merchandise baskets) and "
                "what basket value is divided by.")
    return None


def run(sql: str) -> dict:
    from retail import sql_guard

    try:
        result = sql_guard.execute_readonly_query(sql, max_rows=5)
    except sql_guard.SQLValidationError as exc:
        raise SystemExit(f"Not run: {exc} (write one SELECT or WITH query in the file).") from exc
    if result.row_count != 1:
        raise SystemExit(f"Your query returned {result.row_count} rows; it must return exactly one.")
    return {k.lower(): v for k, v in result.rows[0].items()}


def log(path: Path, sql: str, results: list[tuple[str, bool, str]]) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not LOG_PATH.exists():
        LOG_PATH.write_text("# R1-11 attempts\n\nWritten by `scripts/check_bridge.py --log`.\n\n"
                            "| When | Query file | SQL hash | Result | Detail |\n|---|---|---|---|---|\n",
                            encoding="utf-8")
    passed = all(ok for _, ok, _ in results)
    detail = "; ".join(f"{name}: {d}" for name, ok, d in results if not ok) or "all checks pass"
    digest = hashlib.sha256(sql.encode("utf-8")).hexdigest()[:12]
    rel = path.resolve().relative_to(ROOT) if path.resolve().is_relative_to(ROOT) else path
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(f"| {datetime.now():%Y-%m-%d %H:%M} | `{rel.as_posix()}` | `{digest}` | "
                 f"{'PASS' if passed else 'fail'} | {detail} |\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sql_file", type=Path)
    parser.add_argument("--log", action="store_true", help=f"append the attempt to {LOG_PATH.relative_to(ROOT)}")
    args = parser.parse_args()
    sql = args.sql_file.read_text(encoding="utf-8")
    problems = check_source(sql)
    if problems:
        print("\n".join(problems))
        sys.exit(2)
    results = compare(run(sql), targets())
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<30} {detail}")
    tip = hint(results)
    if tip:
        print(f"\nHint: {tip}")
    if args.log:
        log(args.sql_file, sql, results)
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
