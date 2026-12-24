"""Feed the Power BI model: the pbi_* tables, and the analysis results they include.

The semantic model reads one warehouse table per model table, the dbt models
in models/marts/powerbi/ (R3-01). Two copies of the model read them:

  - Direct Lake on the Fabric Warehouse (Retail_Analytics_DirectLake.SemanticModel),
    which reads the tables in place;
  - Import, the local fallback (Retail_Analytics.SemanticModel), which reads the
    same tables exported here to powerbi/data/*.parquet.

Statistical results (promotion lift, campaign tests) come from the Python
analysis, not SQL. They reach the warehouse as dbt seeds written from
reports/stats_results.json and reports/sensitivity.json, so both engines and
both models show the same numbers, with their confidence intervals.

    python -m retail.export_powerbi            # export the pbi_* tables to Parquet
    python -m retail.export_powerbi --seeds    # rewrite the analysis seeds, then run dbt
"""

from __future__ import annotations

import argparse
import json

import pandas as pd

from retail.config import POWERBI_DATA_DIR, PROJECT_ROOT, REPORTS_DIR
from retail.transform import connect

# Parquet file (read by the Import model's partitions) -> warehouse table (read by Direct Lake).
EXPORTS = {
    "fct_sales": "pbi_sales",
    "dim_product": "pbi_product",
    "dim_household": "pbi_household",
    "dim_date": "pbi_date",
    "dim_campaign": "pbi_campaign",
    "fct_coupon_redemptions": "pbi_coupon_redemptions",
    "fct_campaign_targets": "pbi_campaign_targets",
    "basket_affinity": "pbi_basket_affinity",
    "promotion_lift": "pbi_promotion_lift",
    "campaign_tests": "pbi_campaign_tests",
    "rfm_migration": "pbi_rfm_migration",
    "store": "pbi_store",
    "store_access": "pbi_store_access",
}
SEEDS_DIR = PROJECT_ROOT / "seeds" / "powerbi"


def _stats_tables() -> dict[str, pd.DataFrame]:
    path = REPORTS_DIR / "stats_results.json"
    if not path.exists():
        return {}
    stats = json.loads(path.read_text(encoding="utf-8"))
    # Intervals resample products, as in reports/findings.md (R1-07): a product's pairs across
    # stores are not independent. The point estimates are the same in both files.
    sens_path = REPORTS_DIR / "sensitivity.json"
    sens = json.loads(sens_path.read_text(encoding="utf-8")) if sens_path.exists() else {}
    by_product = sens.get("promotions", {}).get("published_population", {})
    keys = {"Display + mailer": "display_mailer", "Display only": "display_only", "Mailer only": "mailer_only"}

    def interval(name: str, v: dict) -> list[float]:
        return by_product.get(keys.get(name, ""), {}).get("ci95_products_resampled", v["ci95_pct"])

    lift = pd.DataFrame([
        {"promotion": k, "lift_pct": v["lift_pct"], "ci_low_pct": interval(k, v)[0],
         "ci_high_pct": interval(k, v)[1], "product_store_pairs": v["pairs"]}
        for k, v in stats.get("promotion_lift", {}).items()
    ], columns=["promotion", "lift_pct", "ci_low_pct", "ci_high_pct", "product_store_pairs"])
    tests = pd.DataFrame([
        {"campaign_type": ctype, "test": "Launch effect" if t == "did" else "Placebo (pre-launch)",
         "effect_per_household_week": r[t]["effect_per_household_week"],
         "ci_low": r[t]["ci95"][0], "ci_high": r[t]["ci95"][1], "p_value": r[t]["p_value"],
         "significant": r[t]["p_value"] < 0.05}
        for ctype, r in stats.get("campaign_did", {}).items() for t in ("did", "placebo")
    ])
    return {"promotion_lift": lift, "campaign_tests": tests}


def write_seeds() -> list[str]:
    """Write the analysis results as dbt seeds (seeds/powerbi/analysis_*.csv), floats exact."""
    SEEDS_DIR.mkdir(parents=True, exist_ok=True)
    written = []
    for name, frame in _stats_tables().items():
        path = SEEDS_DIR / f"analysis_{name}.csv"
        frame.to_csv(path, index=False, lineterminator="\n")  # shortest exact float text
        written.append(path.name)
    return written


def export() -> list[str]:
    """Copy each pbi_* table to powerbi/data/<file>.parquet for the Import model."""
    POWERBI_DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = connect(read_only=True)
    written = []
    try:
        for name, table in EXPORTS.items():
            path = (POWERBI_DATA_DIR / f"{name}.parquet").as_posix()
            con.execute(f"COPY (SELECT * FROM main.{table}) TO '{path}' (FORMAT PARQUET, COMPRESSION ZSTD)")
            written.append(name)
    finally:
        con.close()
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seeds", action="store_true", help="rewrite seeds/powerbi from reports/*.json")
    if parser.parse_args().seeds:
        print("Seeds:", ", ".join(write_seeds()), "->", SEEDS_DIR, "(run dbt build next)")
        return
    print("Exported:", ", ".join(export()), "->", POWERBI_DATA_DIR)


if __name__ == "__main__":
    main()
