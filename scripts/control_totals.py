"""Check the warehouse against the control totals in the execution plan.

Every number below was verified on the full data on 13 Dec 2026. Any change to
one must be explained in the PR that causes it, or rolled back (locked rule 7).

    python scripts/control_totals.py                      # prints a table, exit 1 on any mismatch
    python scripts/control_totals.py --out evidence/...md # also writes the table as Markdown
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = Path(os.getenv("RETAIL_WAREHOUSE", ROOT / "data" / "warehouse.duckdb"))
LANDING = Path(os.getenv("RETAIL_LANDING_DIR", ROOT / "data" / "landing"))

# (check, expected, SQL returning one value). {landing} is the landing folder.
CHECKS: list[tuple[str, float, str]] = [
    ("Raw transaction lines", 1_469_307,
     "SELECT count(*) FROM read_parquet('{landing}/transactions.parquet')"),
    ("Known-product lines (fct_sales)", 1_464_471, "SELECT count(*) FROM fct_sales"),
    ("Quarantined lines", 4_836, "SELECT count(*) FROM quarantine_transactions"),
    ("Merchandise net sales", 4_198_539.71,
     "SELECT round(sum(sales_value), 2) FROM fct_sales WHERE is_merch"),
    ("Baskets", 141_180, "SELECT count(*) FROM fct_baskets"),
    ("Purchasing households", 2_467, "SELECT count(DISTINCT household_id) FROM fct_baskets"),
    ("Promotion listings", 20_940_529,
     "SELECT count(*) FROM read_parquet('{landing}/promotions.parquet')"),
    ("Promotion keys (fct_promotions)", 20_927_744, "SELECT count(*) FROM fct_promotions"),
    ("Coupon redemptions", 2_102, "SELECT count(*) FROM mart_coupon_redemptions"),
    ("Scored redemptions", 2_046, "SELECT count(*) FROM mart_coupon_redemptions WHERE is_scored"),
    ("Habitual redemptions", 1_036,
     "SELECT count(*) FROM mart_coupon_redemptions WHERE is_scored AND is_habitual"),
    ("Households behind scored redemptions", 405,
     "SELECT count(DISTINCT household_id) FROM mart_coupon_redemptions WHERE is_scored"),
    ("Campaigns in the master", 27, "SELECT count(*) FROM dim_campaign"),
    ("Campaigns in the DiD test", 17,
     "SELECT count(DISTINCT campaign_id) FROM fct_campaign_spend_panel WHERE treated = 1"),
    ("Never-targeted control households", 910,
     "SELECT count(DISTINCT household_id) FROM fct_campaign_spend_panel WHERE treated = 0"),
    ("Q3 trips", 35_825,
     "SELECT count(*) FROM fct_baskets b JOIN dim_date d ON d.date_key = b.business_date "
     "WHERE d.quarter_number = 3"),
    ("Q3 sales", 1_036_272.11,
     "SELECT round(sum(s.sales_value), 2) FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date "
     "WHERE s.is_merch AND d.quarter_number = 3"),
    ("Q4 trips", 35_428,
     "SELECT count(*) FROM fct_baskets b JOIN dim_date d ON d.date_key = b.business_date "
     "WHERE d.quarter_number = 4"),
    ("Q4 sales", 1_100_662.30,
     "SELECT round(sum(s.sales_value), 2) FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date "
     "WHERE s.is_merch AND d.quarter_number = 4"),
    ("Q4 minus Q3 sales", 64_390.19,
     "SELECT round(sum(CASE WHEN d.quarter_number = 4 THEN s.sales_value "
     "WHEN d.quarter_number = 3 THEN -s.sales_value END), 2) "
     "FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date WHERE s.is_merch"),
    # Revenue bridge (R1-04): the Q4 minus Q3 change split into trips and basket value.
    ("Bridge Q3 to Q4: sales change", 64_390.19,
     "SELECT round(sum(sales_change), 2) FROM mart_revenue_bridge WHERE base_quarter = 3"),
    ("Bridge Q3 to Q4: trips effect", -11_908.72,
     "SELECT round(sum(trips_effect), 2) FROM mart_revenue_bridge WHERE base_quarter = 3"),
    ("Bridge Q3 to Q4: basket value effect", 76_298.91,
     "SELECT round(sum(basket_value_effect), 2) FROM mart_revenue_bridge WHERE base_quarter = 3"),
]


def _fmt(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.2f}" if isinstance(value, float) and not float(value).is_integer() else f"{value:,.0f}"


def run() -> list[dict]:
    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    results = []
    try:
        for name, expected, sql in CHECKS:
            try:
                actual = con.execute(sql.replace("{landing}", LANDING.as_posix())).fetchone()[0]
                actual = float(actual) if actual is not None else None
                error = None
            except duckdb.Error as exc:
                actual, error = None, str(exc).splitlines()[0]
            ok = actual is not None and abs(actual - expected) < 0.005
            results.append({"check": name, "expected": expected, "actual": actual, "ok": ok, "error": error})
    finally:
        con.close()
    return results


def to_markdown(results: list[dict]) -> str:
    lines = [f"# Control totals check, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC", "",
             f"Warehouse: `{WAREHOUSE.relative_to(ROOT) if WAREHOUSE.is_relative_to(ROOT) else WAREHOUSE}`. "
             "Produced by `python scripts/control_totals.py`.", "",
             "| Check | Expected | Actual | Result |", "|---|---:|---:|---|"]
    for r in results:
        verdict = "match" if r["ok"] else f"**MISMATCH**{' (' + r['error'] + ')' if r['error'] else ''}"
        lines.append(f"| {r['check']} | {_fmt(r['expected'])} | {_fmt(r['actual'])} | {verdict} |")
    failed = sum(not r["ok"] for r in results)
    lines += ["", f"{len(results) - failed} of {len(results)} match."]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="Write the result table to this Markdown file.")
    args = parser.parse_args()
    results = run()
    report = to_markdown(results)
    print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
