"""Query the dbt Semantic Layer with MetricFlow and check it against the data.

R2-02 acceptance test: "metrics queryable with MetricFlow". Every metric in
models/marts/_semantic_layer.yml is queried through MetricFlow's engine (the
one behind `mf query`) on the DuckDB warehouse and compared with:

  * the committed control totals (scripts/control_totals.py), for the metrics
    that have one: sales, trips, households, coupon redemptions, Q3 and Q4;
  * a direct SQL query on the marts, for the rest (units, discounts, own brand).

Run after `dbt build`. Writes a markdown table with --out.

    PYTHONUTF8=1 python scripts/check_metrics.py --out evidence/02_semantic_layer/metric_checks.md

PYTHONUTF8=1 matters on Windows: MetricFlow writes emoji to the console.
Exit code 0 when every metric matches to the cent (counts exactly).
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOLERANCE = 0.005


def control_totals() -> dict[str, float]:
    spec = importlib.util.spec_from_file_location("control_totals", ROOT / "scripts" / "control_totals.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {name: expected for name, expected, _ in module.CHECKS}


class SemanticLayer:
    def __init__(self) -> None:
        os.environ.setdefault("DBT_PROFILES_DIR", str(ROOT))
        os.chdir(ROOT)
        # MetricFlow reads target/semantic_manifest.json, which names the relations of
        # whichever target dbt last parsed (a `--target ci` run points it at the CI
        # sample). Parse for the default target first.
        from dbt.cli.main import dbtRunner

        if not dbtRunner().invoke(["parse", "--quiet"]).success:
            raise SystemExit("dbt parse failed")
        from dbt_metricflow.cli.cli_configuration import CLIConfiguration

        self.cfg = CLIConfiguration()
        self.cfg.setup()

    def query(self, metrics: list[str], group_by: list[str] | None = None) -> list[dict]:
        from metricflow.engine.metricflow_engine import MetricFlowQueryRequest

        request = MetricFlowQueryRequest.create(metric_names=metrics, group_by_names=group_by or [])
        table = self.cfg.mf.query(request).result_df
        names = list(table.column_names)
        return [dict(zip(names, row, strict=True)) for row in table.rows]

    def sql_value(self, sql: str) -> float:
        """A direct query through MetricFlow's own connection (DuckDB allows one per file)."""
        return float(self.cfg.sql_client.query(sql).rows[0][0])

    def total(self, metric: str) -> float:
        return float(self.query([metric])[0][metric])

    def by_quarter(self, metric: str) -> dict[int, float]:
        rows = self.query([metric], ["metric_time__quarter"])
        out = {}
        for row in rows:
            start = row["metric_time__quarter"]
            month = start.month if isinstance(start, (date, datetime)) else int(str(start)[5:7])
            out[(month - 1) // 3 + 1] = float(row[metric])
        return out


def checks(sl: SemanticLayer) -> list[tuple[str, str, float, float]]:
    """(metric, compared with, expected, MetricFlow value)."""
    ct = control_totals()
    q_sales, q_trips = sl.by_quarter("merchandise_sales"), sl.by_quarter("trips")
    q_value = sl.by_quarter("basket_value")
    sales = sl.total("merchandise_sales")
    rows = [
        ("merchandise_sales", "control total: Merchandise net sales", ct["Merchandise net sales"], sales),
        ("trips", "control total: Baskets", ct["Baskets"], sl.total("trips")),
        ("shopping_households", "control total: Purchasing households",
         ct["Purchasing households"], sl.total("shopping_households")),
        ("merchandise_sales, Q3", "control total: Q3 sales", ct["Q3 sales"], q_sales[3]),
        ("merchandise_sales, Q4", "control total: Q4 sales", ct["Q4 sales"], q_sales[4]),
        ("merchandise_sales, Q4 - Q3", "control total: Q4 minus Q3 sales", ct["Q4 minus Q3 sales"],
         q_sales[4] - q_sales[3]),
        ("trips, Q3", "control total: Q3 trips", ct["Q3 trips"], q_trips[3]),
        ("trips, Q4", "control total: Q4 trips", ct["Q4 trips"], q_trips[4]),
        ("basket_value, Q3", "Q3 sales / Q3 trips", ct["Q3 sales"] / ct["Q3 trips"], q_value[3]),
        ("basket_value, Q4", "Q4 sales / Q4 trips", ct["Q4 sales"] / ct["Q4 trips"], q_value[4]),
        ("sales_per_household", "sales / households", ct["Merchandise net sales"] / ct["Purchasing households"],
         sl.total("sales_per_household")),
        ("line_merchandise_sales", "control total: Merchandise net sales", ct["Merchandise net sales"],
         sl.total("line_merchandise_sales")),
        ("merchandise_units", "SQL: sum(units) from fct_baskets",
         sl.sql_value("select sum(units) from fct_baskets"), sl.total("merchandise_units")),
        ("gross_sales", "SQL: sum(gross_sales) from fct_baskets",
         sl.sql_value("select sum(gross_sales) from fct_baskets"), sl.total("gross_sales")),
        ("total_discount", "SQL: sum(total_discount) from fct_baskets",
         sl.sql_value("select sum(total_discount) from fct_baskets"), sl.total("total_discount")),
        ("shelf_value", "SQL: sum(sales_value + total_discount) from fct_baskets",
         sl.sql_value("select sum(sales_value + total_discount) from fct_baskets"), sl.total("shelf_value")),
        ("discount_rate", "SQL: discounts / shelf value",
         sl.sql_value("select sum(total_discount) / sum(sales_value + total_discount) from fct_baskets"),
         sl.total("discount_rate")),
        ("own_brand_share", "SQL: Private-brand merchandise sales / merchandise sales",
         sl.sql_value("select sum(case when p.brand = 'Private' then s.sales_value else 0 end) / sum(s.sales_value) "
                   "from fct_sales s join dim_product p using (product_id) where s.is_merch"),
         sl.total("own_brand_share")),
        ("coupon_redemptions", "control total: Coupon redemptions", ct["Coupon redemptions"],
         sl.total("coupon_redemptions")),
        ("scored_redemptions", "control total: Scored redemptions", ct["Scored redemptions"],
         sl.total("scored_redemptions")),
        ("habitual_scored_redemptions", "control total: Habitual redemptions", ct["Habitual redemptions"],
         sl.total("habitual_scored_redemptions")),
        ("habitual_redemption_rate", "Habitual / Scored redemptions",
         ct["Habitual redemptions"] / ct["Scored redemptions"], sl.total("habitual_redemption_rate")),
    ]
    return rows


def matches(expected: float, actual: float) -> bool:
    if abs(expected) < 10:  # ratios: compare to 1e-9
        return abs(expected - actual) < 1e-9
    return abs(expected - actual) <= TOLERANCE


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write the table as markdown to this file")
    args = parser.parse_args()

    results = checks(SemanticLayer())
    ok = all(matches(e, a) for _, _, e, a in results)
    lines = [
        "# Semantic Layer metrics checked through MetricFlow",
        "",
        f"Result: **{'all match' if ok else 'MISMATCH'}** ({sum(matches(e, a) for _, _, e, a in results)} "
        f"of {len(results)} checks). Money to the cent, counts exactly, ratios to 1e-9.",
        "",
        "| Metric (MetricFlow) | Compared with | Expected | MetricFlow | Match |",
        "|---|---|---:|---:|---|",
    ]
    for metric, source, expected, actual in results:
        fmt = (lambda v: f"{v:.6f}") if abs(expected) < 10 else (lambda v: f"{v:,.2f}")
        lines.append(f"| {metric} | {source} | {fmt(expected)} | {fmt(actual)} | "
                     f"{'yes' if matches(expected, actual) else 'NO'} |")
    report = "\n".join(lines) + "\n"
    print(report)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
