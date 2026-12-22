"""F11: recompute every promotion output from the raw files, and compare it with what is published.

The published promotion figures come from dbt models and SQL that share their inputs, so a wrong
row could mislead all of them alike. This check starts again from the landed source files. It uses
no dbt model, takes the retailer's own week number instead of a date conversion, and counts weeks
in arrays instead of SQL joins. Then it compares, and names every difference:

    fct_promotions          every row (keys, placements, listing counts)
    mart_promotion_pairs    every pair and column, sales to a millionth of a dollar
    reports/                stats_results.json, sensitivity.json and powerbi_dax_results.json
    Power BI table          analysis_promotion_lift and pbi_promotion_lift

    python scripts/promotion_check.py            # exit 1 if anything differs
    python scripts/promotion_check.py --drill    # F11: alter one output at a time in a copy

The formula for the published intervals is the project's own (retail.sensitivity, retail.stats), run on
the recomputed pairs; pairs, weeks, sales and percentages are computed here.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail import sensitivity  # noqa: E402

WAREHOUSE = Path(os.getenv("RETAIL_WAREHOUSE", ROOT / "data" / "warehouse.duckdb"))
LANDING = Path(os.getenv("RETAIL_LANDING_DIR", ROOT / "data" / "landing"))
REPORTS = ROOT / "reports"
FIRST, LAST = 2, 52  # full retail weeks; 1 and 53 are partial
STATES = {"display_mailer": (True, True), "display_only": (True, False), "mailer_only": (False, True)}
LABELS = {"display_mailer": "Display + mailer", "display_only": "Display only", "mailer_only": "Mailer only"}
CENT_FRACTION = 1e-6


# ---- recomputed from the raw files --------------------------------------------

def raw_pairs(landing: Path) -> pd.DataFrame:
    """Weeks and sales of every promoted product x store pair, in the layout of mart_promotion_pairs."""
    con = duckdb.connect()
    sales, products, promotions = ((landing / f"{name}.parquet").as_posix()
                                   for name in ("transactions", "products", "promotions"))
    sold = con.sql(f"""
        select product_id::varchar as product_id, store_id::varchar as store_id, week::int as week,
               sum(sales_value) as sales
        from '{sales}'
        where week between {FIRST} and {LAST} and product_id::varchar in (
            select product_id::varchar from '{products}'
            where not (starts_with(coalesce(product_type, ''), 'GASOLINE') or contains(coalesce(product_type, ''), 'GIFT CARD')
                       or coalesce(department, '') in ('COUPON', 'POSTAL CENTER', 'CHARITABLE CONT')))
        group by all""").df()
    pairs = sold[["product_id", "store_id"]].drop_duplicates()
    con.register("pairs", pairs)
    listed = con.sql(f"""
        select product_id::varchar as product_id, store_id::varchar as store_id, week::int as week,
               max((display_location::varchar <> '0')::int) as display, max((mailer_location::varchar <> '0')::int) as mailer
        from '{promotions}' where week between {FIRST} and {LAST}
          and (product_id::varchar, store_id::varchar) in (select (product_id, store_id) from pairs)
        group by all""").df()
    con.close()
    pairs = pairs.sort_values(["product_id", "store_id"], ignore_index=True)
    pairs["row"] = np.arange(len(pairs))
    weeks = LAST - FIRST + 1
    amount = np.zeros((len(pairs), weeks))
    display, mailer = np.zeros((len(pairs), weeks), bool), np.zeros((len(pairs), weeks), bool)
    at = sold.merge(pairs, on=["product_id", "store_id"])
    amount[at.row, at.week - FIRST] = at.sales
    at = listed.merge(pairs, on=["product_id", "store_id"])
    display[at.row, at.week - FIRST] = at.display == 1
    mailer[at.row, at.week - FIRST] = at.mailer == 1

    promoted = display | mailer
    out = pairs[["product_id", "store_id"]].copy()
    for state, (on_display, in_mailer) in STATES.items():
        cells = (display == on_display) & (mailer == in_mailer)
        out[f"{state}_weeks"], out[f"{state}_sales"] = cells.sum(axis=1), (amount * cells).sum(axis=1)
    for post in sensitivity.POST_WEEKS:
        baseline = ~promoted
        for gap in range(1, post + 1):  # leave out weeks that follow a promoted week by `gap` weeks
            baseline[:, gap:] &= ~promoted[:, :-gap]
        out[f"baseline_post{post}_weeks"] = baseline.sum(axis=1)
        out[f"baseline_post{post}_sales"] = (amount * baseline).sum(axis=1)
    return out[promoted.any(axis=1)].reset_index(drop=True)


def headline(pairs: pd.DataFrame) -> dict[str, dict]:
    """Published comparison per promotion type: pairs, and how much higher sales were (percent)."""
    out = {}
    for state, label in LABELS.items():
        rows = pairs[(pairs[f"{state}_weeks"] > 0) & (pairs.baseline_post0_weeks > 0)]
        promoted = (rows[f"{state}_sales"] / rows[f"{state}_weeks"]).to_numpy()
        baseline = (rows.baseline_post0_sales / rows.baseline_post0_weeks).to_numpy()
        out[label] = {"pairs": len(rows), "lift_pct": round(100 * (promoted.sum() / baseline.sum() - 1), 1)}
    return out


def expected_reports(pairs: pd.DataFrame) -> dict[str, dict]:
    """What each published file and table must say, from the recomputed pairs."""
    head = headline(pairs)
    detail = json.loads(json.dumps(sensitivity.promotion_sensitivity(pairs)))  # keys as in the JSON file
    table = {}
    for state, label in LABELS.items():
        low, high = detail["published_population"][state]["ci95_products_resampled"]
        table[label] = {"lift_pct": head[label]["lift_pct"], "ci_low_pct": low, "ci_high_pct": high,
                        "product_store_pairs": head[label]["pairs"]}
    return {"stats_results.json": head, "sensitivity.json": detail, "analysis_promotion_lift": table,
            "pbi_promotion_lift": table,
            "powerbi_dax_results.json": {label: h["lift_pct"] for label, h in head.items()}}


# ---- what is published --------------------------------------------------------

def published_reports(con: duckdb.DuckDBPyConnection, reports: Path = REPORTS) -> dict[str, dict]:
    def load(name: str) -> dict:
        return json.loads((reports / name).read_text(encoding="utf-8"))

    out = {"stats_results.json": {label: {k: v[k] for k in ("pairs", "lift_pct")}
                                  for label, v in load("stats_results.json")["promotion_lift"].items()},
           "sensitivity.json": load("sensitivity.json")["promotions"],
           "powerbi_dax_results.json": {label: round(100 * v, 6)
                                        for label, v in load("powerbi_dax_results.json")["promotion_lift"].items()}}
    for table in ("analysis_promotion_lift", "pbi_promotion_lift"):
        rows = con.sql(f"select promotion, lift_pct, ci_low_pct, ci_high_pct, product_store_pairs from {table}").fetchall()
        out[table] = {r[0]: dict(zip(("lift_pct", "ci_low_pct", "ci_high_pct", "product_store_pairs"), r[1:], strict=True))
                      for r in rows}
    return out


# ---- the comparison -----------------------------------------------------------

def flat(value: object, name: str = "") -> dict[str, object]:
    if isinstance(value, dict):
        return {k: v for key, item in value.items() for k, v in flat(item, f"{name}/{key}").items()}
    if isinstance(value, list):
        return {k: v for i, item in enumerate(value) for k, v in flat(item, f"{name}[{i}]").items()}
    return {name: value}


def compare_reports(expected: dict[str, dict], published: dict[str, dict]) -> list[str]:
    left, right = flat(expected), flat(published)
    return [f"{key.lstrip('/')}: published {right.get(key, 'missing')}, recomputed {left.get(key, 'nothing')}"
            for key in sorted(left.keys() | right.keys())
            if key not in left or key not in right or abs(left[key] - right[key]) > 1e-9]


def compare_pairs(expected: pd.DataFrame, con: duckdb.DuckDBPyConnection) -> list[str]:
    keys = ["product_id", "store_id"]
    both = expected.merge(con.sql("select * from mart_promotion_pairs").df(), on=keys, how="outer",
                          suffixes=("", "_mart"), indicator=True)
    problems = [f"mart_promotion_pairs: {len(rows):,} pairs {text}, first {tuple(rows.iloc[0][keys])}"
                for side, text in (("left_only", "missing"), ("right_only", "that should not be there"))
                if len(rows := both[both._merge == side])]
    both = both[both._merge == "both"]
    for column in (c for c in expected.columns if c not in keys):
        # "not close", rather than "far", so that a missing value counts as different.
        wrong = both[~((both[column] - both[f"{column}_mart"]).abs() <= CENT_FRACTION)]
        if len(wrong):
            row = wrong.iloc[0]
            problems.append(f"mart_promotion_pairs.{column}: {len(wrong):,} pairs differ, first {tuple(row[keys])}: "
                            f"published {row[f'{column}_mart']}, recomputed {row[column]}")
    return problems


def compare_listings(con: duckdb.DuckDBPyConnection, landing: Path) -> list[str]:
    """fct_promotions against the raw listings: row count, then a checksum over every value."""
    raw = f"""select product_id::varchar as product_id, store_id::varchar as store_id, week::int as week,
        min(nullif(display_location::varchar, '0')) as display_location,
        min(nullif(mailer_location::varchar, '0')) as mailer_location,
        max(display_location::varchar <> '0') as on_display, max(mailer_location::varchar <> '0') as in_mailer,
        count(*) as source_rows
        from '{(landing / 'promotions.parquet').as_posix()}' group by all"""
    columns = ("product_id, store_id, week, coalesce(display_location, ''), coalesce(mailer_location, ''), "
               "on_display::boolean, in_mailer::boolean, source_rows::bigint")
    sums = [con.sql(f"select count(*), sum(hash({columns})::hugeint) from ({source})").fetchall()[0]
            for source in (raw, "select * from fct_promotions")]
    if sums[0] == sums[1]:
        return []
    return [f"fct_promotions: differs from the raw listings ({sums[1][0]:,} rows published, {sums[0][0]:,} recomputed)"]


def problems(con: duckdb.DuckDBPyConnection, landing: Path, pairs: pd.DataFrame,
             expected: dict[str, dict], published: dict[str, dict]) -> list[str]:
    return compare_listings(con, landing) + compare_pairs(pairs, con) + compare_reports(expected, published)


# ---- the drill ----------------------------------------------------------------

ALTERED_TABLES = {
    "One pair's display + mailer sales, plus $1": (
        "mart_promotion_pairs", "update mart_promotion_pairs set display_mailer_sales = display_mailer_sales + 1 "
        "where rowid = (select min(rowid) from mart_promotion_pairs where display_mailer_weeks > 0)"),
    "One pair's baseline, one week fewer": (
        "mart_promotion_pairs", "update mart_promotion_pairs set baseline_post0_weeks = baseline_post0_weeks - 1 "
        "where rowid = (select min(rowid) from mart_promotion_pairs where baseline_post0_weeks > 1)"),
    "One pair deleted": (
        "mart_promotion_pairs", "delete from mart_promotion_pairs where rowid = (select min(rowid) from mart_promotion_pairs)"),
    "One of the listings: mailer flag turned off": (
        "fct_promotions", "update fct_promotions set in_mailer = false "
        "where rowid = (select min(rowid) from fct_promotions where in_mailer)"),
    "Power BI table: one interval bound, plus 0.1": (
        "analysis_promotion_lift", "update analysis_promotion_lift set ci_low_pct = ci_low_pct + 0.1 "
        "where promotion = 'Display only'"),
    "Power BI table: one percentage, plus 0.1": (
        "pbi_promotion_lift", "update pbi_promotion_lift set lift_pct = lift_pct + 0.1 where promotion = 'Mailer only'"),
}
ALTERED_REPORTS = {
    "Published percentage, plus 0.1": ("stats_results.json", ("Display + mailer", "lift_pct")),
    "Sensitivity result, plus 0.1": ("sensitivity.json", ("common_pairs", "display_mailer", "4", "difference_pct")),
    "Value captured from Power BI, plus 0.1": ("powerbi_dax_results.json", ("Display only",)),
}


def passes_older_comparisons(con: duckdb.DuckDBPyConnection, published: dict) -> bool:
    """What compared promotion results before F11: the pairs table rounded to 0.1% (tests/test_sensitivity.py)
    and the values captured from Power BI (tests/test_reconciliation.py), both against stats_results.json."""
    report = published["stats_results.json"]
    return (headline(con.sql("select * from mart_promotion_pairs").df()) == report
            and published["powerbi_dax_results.json"] == {label: v["lift_pct"] for label, v in report.items()})


def drill(con: duckdb.DuckDBPyConnection, landing: Path, pairs: pd.DataFrame,
          expected: dict, published: dict, refresh=None) -> list[tuple[str, str, bool, list[str]]]:
    """Alter one output at a time (con must be a copy). Returns (change, where, passed the older comparisons, problems)."""
    results = []
    for change, (table, sql) in ALTERED_TABLES.items():
        con.execute("begin")
        con.execute(sql)
        now = refresh(con) if refresh else published
        results.append((change, table, passes_older_comparisons(con, published), problems(con, landing, pairs, expected, now)))
        con.execute("rollback")
    for change, (name, path) in ALTERED_REPORTS.items():
        altered = json.loads(json.dumps(published))
        at = altered[name]
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = round(at[path[-1]] + 0.1, 6)
        results.append((change, name, passes_older_comparisons(con, altered), problems(con, landing, pairs, expected, altered)))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--drill", action="store_true", help="alter one output at a time in a copy of the warehouse")
    args = parser.parse_args()
    pairs = raw_pairs(LANDING)
    expected = expected_reports(pairs)
    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    try:
        found = problems(con, LANDING, pairs, expected, published_reports(con))
    finally:
        con.close()
    values = len(flat(expected))
    print(f"Recomputed from the raw files: {len(pairs):,} pairs x {pairs.shape[1] - 2} values, {values} report values")
    print("\n".join(found) if found else "Every published promotion output matches.")
    if not args.drill or found:
        return 1 if found else 0

    with tempfile.TemporaryDirectory(prefix="promotion_check_") as folder:
        copy = Path(folder) / "copy.duckdb"
        shutil.copyfile(WAREHOUSE, copy)
        con = duckdb.connect(str(copy))
        try:
            results = drill(con, LANDING, pairs, expected, published_reports(con), refresh=published_reports)
        finally:
            con.close()
    print("\nOne output altered at a time, in a copy:")
    for change, where, passed_before, caught in results:
        print(f"\n  {change} ({where})\n    comparisons before F11: {'passed, not noticed' if passed_before else 'failed'}"
              f"\n    this comparison:        {'FAILED as it must' if caught else 'PASSED, NOT NOTICED'}")
        print("\n".join(f"      {text}" for text in caught[:3]))
    return 0 if all(caught for *_, caught in results) else 1


if __name__ == "__main__":
    sys.exit(main())
