"""Reconcile Power BI (DAX) measure values against independent SQL.

reports/powerbi_dax_results.json holds values returned by the live Power BI
model. This module recomputes each one in SQL against the warehouse and writes
reports/reconciliation.md. tests/test_reconciliation.py fails if any value
drifts, so a stale or wrong dashboard number cannot go unnoticed.

    python -m retail.reconcile
"""

from __future__ import annotations

import json
import math

from retail.analytics import load_stats, run_analysis
from retail.config import REPORTS_DIR
from retail.sql_guard import execute_readonly_query

DAX_PATH = REPORTS_DIR / "powerbi_dax_results.json"
OUT_PATH = REPORTS_DIR / "reconciliation.md"
TOLERANCE = 1e-6  # relative


def _one(sql: str) -> dict:
    return execute_readonly_query(sql).rows[0]


def sql_values() -> dict[str, float]:
    """Every value computed in SQL, keyed like the DAX results."""
    out: dict[str, float] = {}
    t = _one("""
        SELECT SUM(s.sales_value) AS net_sales, COUNT(DISTINCT s.basket_id) AS baskets,
               COUNT(DISTINCT s.household_id) AS households,
               SUM(s.retail_disc + s.coupon_match_disc) / SUM(s.gross_sales) AS discount_rate,
               SUM(CASE WHEN p.brand = 'Private' THEN s.sales_value END) / SUM(s.sales_value) AS pl,
               SUM(CASE WHEN s.retail_disc > 0 THEN s.sales_value END) / SUM(s.sales_value) AS promo
        FROM fct_sales s JOIN dim_product p USING (product_id) WHERE s.is_merch""")
    repeat = _one("""SELECT AVG(CASE WHEN n >= 2 THEN 1.0 ELSE 0 END) AS r FROM
                     (SELECT household_id, COUNT(DISTINCT basket_id) n FROM fct_sales WHERE is_merch GROUP BY 1)""")
    coupons = _one("SELECT COUNT(*) FILTER (WHERE is_scored) AS scored, "
                   "COUNT(*) FILTER (WHERE is_scored AND is_habitual) AS habitual FROM mart_coupon_redemptions")
    # Same rule as 07_customer_concentration.sql decile 1 (rank <= 10% of households), unrounded.
    top10 = _one("""
        WITH r AS (SELECT household_id, SUM(sales_value) AS s,
                          ROW_NUMBER() OVER (ORDER BY SUM(sales_value) DESC) AS rk, COUNT(*) OVER () AS n
                   FROM fct_sales WHERE is_merch GROUP BY household_id)
        SELECT SUM(CASE WHEN rk <= 0.1 * n THEN s END) / SUM(s) AS share FROM r""")
    out |= {
        "total/Net Sales": t["net_sales"], "total/Baskets": t["baskets"], "total/Households": t["households"],
        "total/Avg Basket Value": t["net_sales"] / t["baskets"], "total/Discount Rate %": t["discount_rate"],
        "total/Private Label Share %": t["pl"], "total/Promo Sales Share %": t["promo"],
        "total/Top 10% Household Share": top10["share"],
        "total/Repeat Household Rate %": repeat["r"],
        "total/Baskets per Household": t["baskets"] / t["households"],
        "total/Scored Redemptions": coupons["scored"], "total/Habitual Redemptions": coupons["habitual"],
        "total/Habitual Redemption %": coupons["habitual"] / coupons["scored"],
    }
    q = run_analysis("kpi_by_quarter").set_index("quarter")
    q_exact = execute_readonly_query("""
        SELECT d.quarter_name, SUM(s.sales_value) AS sales, COUNT(DISTINCT s.basket_id) AS baskets
        FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date
        WHERE s.is_merch GROUP BY 1""").rows
    qd = {r["quarter_name"]: r for r in q_exact}
    q3, q4 = qd["Q3 2017"], qd["Q4 2017"]
    out |= {
        "q4/Net Sales": q4["sales"],
        "q4/Net Sales QoQ %": q4["sales"] / q3["sales"] - 1,
        "q4/Avg Basket QoQ %": (q4["sales"] / q4["baskets"]) / (q3["sales"] / q3["baskets"]) - 1,
    }
    assert len(q) == 4
    for row in execute_readonly_query("""
            SELECT g.rfm_segment, COUNT(*) AS households, SUM(g.annual_sales) AS sales,
                   SUM(g.annual_sales) / SUM(SUM(g.annual_sales)) OVER () AS share
            FROM (SELECT m.rfm_segment, m.household_id, SUM(s.sales_value) AS annual_sales
                  FROM mart_rfm_segments m JOIN fct_sales s USING (household_id)
                  WHERE s.is_merch GROUP BY 1, 2) g GROUP BY 1""").rows:
        out[f"rfm_segment/{row['rfm_segment']}/Households"] = row["households"]
        out[f"rfm_segment/{row['rfm_segment']}/Segment Sales Share %"] = row["share"]
    for row in execute_readonly_query("""
            SELECT deal_segment, COUNT(*) AS households,
                   SUM(annual_sales) / SUM(SUM(annual_sales)) OVER () AS share
            FROM mart_rfm_segments WHERE deal_segment IS NOT NULL GROUP BY 1""").rows:
        out[f"deal_segment/{row['deal_segment']}/Households"] = row["households"]
        out[f"deal_segment/{row['deal_segment']}/Segment Sales Share %"] = row["share"]
    for row in execute_readonly_query("""
            SELECT campaign_type, AVG(CASE WHEN is_habitual THEN 1.0 ELSE 0 END) AS h
            FROM mart_coupon_redemptions WHERE is_scored GROUP BY 1""").rows:
        out[f"habitual_by_type/{row['campaign_type']}"] = row["h"]
    for row in execute_readonly_query("""
            SELECT p.department, SUM(s.sales_value) AS sales,
                   COUNT(DISTINCT s.household_id) / (SELECT COUNT(*) FROM dim_household)::DOUBLE AS pen,
                   SUM(CASE WHEN p.brand = 'Private' THEN s.sales_value END) / SUM(s.sales_value) AS pl,
                   SUM(s.retail_disc + s.coupon_match_disc) / SUM(s.gross_sales) AS disc
            FROM fct_sales s JOIN dim_product p USING (product_id) WHERE s.is_merch GROUP BY 1""").rows:
        d = row["department"]
        out |= {f"department/{d}/Net Sales": row["sales"], f"department/{d}/Product Penetration %": row["pen"],
                f"department/{d}/Private Label Share %": row["pl"] or 0.0,
                f"department/{d}/Discount Rate %": row["disc"]}
    for k, v in load_stats().get("promotion_lift", {}).items():
        out[f"promotion_lift/{k}"] = v["lift_pct"] / 100
    return out | r3_sql_values() | r3_page_sql_values() | redesign_sql_values()


def r3_sql_values() -> dict[str, float]:
    """R3-02 measures: time comparisons, the partial-week rule, the revenue bridge and RFM
    migration. Computed from fct_sales, fct_baskets, dim_date, dim_product and the monthly
    household snapshot, not from the marts or pbi_* tables the model reads."""
    out: dict[str, float] = {}
    days = {r["retail_week"]: r["n"] for r in execute_readonly_query(
        "SELECT retail_week, COUNT(*) AS n FROM dim_date GROUP BY 1").rows}
    sales = execute_readonly_query("""
        SELECT d.quarter_number AS q, d.month_number AS m, d.retail_week AS w, d.date_key,
               SUM(s.sales_value) AS sales, COUNT(DISTINCT s.basket_id) AS baskets
        FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date
        WHERE s.is_merch GROUP BY 1, 2, 3, 4""").rows

    def total(**where) -> float:
        return sum(r["sales"] for r in sales if all(r[k] == v for k, v in where.items()))

    q_baskets = {r["q"]: r["b"] for r in execute_readonly_query("""
        SELECT d.quarter_number AS q, COUNT(DISTINCT s.basket_id) AS b
        FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date WHERE s.is_merch GROUP BY 1""").rows}

    # Time Comparison calculation group, applied to Net Sales and Avg Basket Value.
    tc = "time_comparison"
    out |= {
        f"{tc}/Q4 2017/Net Sales/Prior Quarter": total(q=3),
        f"{tc}/Q4 2017/Net Sales/QoQ Change %": total(q=4) / total(q=3) - 1,
        f"{tc}/Q4 2017/Avg Basket Value/QoQ Change %":
            (total(q=4) / q_baskets[4]) / (total(q=3) / q_baskets[3]) - 1,
        f"{tc}/Q3 2017/Net Sales/Year to Date": total(q=1) + total(q=2) + total(q=3),
        f"{tc}/December/Net Sales/Prior Month": total(m=11),
        f"{tc}/December/Net Sales/MoM Change %": total(m=12) / total(m=11) - 1,
        f"{tc}/November/Net Sales/Quarter to Date": total(m=10) + total(m=11),
    }

    # Partial week: week-over-week and the rolling average skip any week with fewer than 7 days.
    weekly = {w: total(w=w) for w in sorted(days)}
    wow = {w: weekly[w] / weekly[w - 1] - 1 for w in weekly
           if w - 1 in weekly and days[w] == 7 and days[w - 1] == 7}
    rolling = {w: sum(weekly[w - i] for i in range(4)) / 4 for w in weekly
               if all(w - i in weekly and days[w - i] == 7 for i in range(4))}
    out |= {
        "partial_week/weeks with WoW Growth %": len(wow),
        "partial_week/weeks with Rolling 4-Week Sales": len(rolling),
        "partial_week/WoW Growth %/week 3": wow[3],
        "partial_week/WoW Growth %/week 53": wow[53],
        "partial_week/Rolling 4-Week Sales/week 5": rolling[5],
        "partial_week/Rolling 4-Week Sales/week 53": rolling[53],
        f"{tc}/week 52/Net Sales/WoW Change %": wow[52],
        f"{tc}/week 53/Net Sales/Rolling 4-Week Average": rolling[53],
    }

    # Revenue bridge: midpoint decomposition with store-wide trips (fct_baskets).
    trips = {r["q"]: r["t"] for r in execute_readonly_query("""
        SELECT d.quarter_number AS q, COUNT(*) AS t
        FROM fct_baskets b JOIN dim_date d ON d.date_key = b.business_date GROUP BY 1""").rows}
    seg = execute_readonly_query("""
        SELECT d.quarter_number AS q, p.department, p.brand, SUM(s.sales_value) AS sales
        FROM fct_sales s JOIN dim_product p ON p.product_id = s.product_id
        JOIN dim_date d ON d.date_key = s.business_date
        WHERE s.is_merch GROUP BY 1, 2, 3""").rows

    def bridge(q2: int, keep) -> dict[str, float]:
        s1 = sum(r["sales"] for r in seg if r["q"] == q2 - 1 and keep(r))
        s2 = sum(r["sales"] for r in seg if r["q"] == q2 and keep(r))
        t1, t2 = trips[q2 - 1], trips[q2]
        return {"Sales Change": s2 - s1,
                "Trips Effect": (t2 - t1) * (s1 / t1 + s2 / t2) / 2,
                "Basket Value Effect": (s2 / t2 - s1 / t1) * (t1 + t2) / 2}

    for name, keep in [("total", lambda r: True), ("own brand", lambda r: r["brand"] == "Private")]:
        for k, v in bridge(4, keep).items():
            out[f"bridge/Q4 2017/{name}/{k}"] = v
    for dept in ["GROCERY", "DRUG GM", "PRODUCE", "MEAT"]:
        b = bridge(4, lambda r, d=dept: r["department"] == d)
        out[f"bridge/Q4 2017/{dept}/Trips Effect"] = b["Trips Effect"]
        out[f"bridge/Q4 2017/{dept}/Basket Value Effect"] = b["Basket Value Effect"]
    for k in ["Trips Effect", "Basket Value Effect"]:
        out[f"bridge/Q2 2017/total/{k}"] = bridge(2, lambda r: True)[k]

    # RFM migration: November to December month-ends, from the household snapshot.
    moves = execute_readonly_query("""
        SELECT COALESCE(p.rfm_segment, '0. First trip this month') AS from_segment,
               c.rfm_segment AS to_segment, COUNT(*) AS households
        FROM fct_household_rfm_monthly c
        LEFT JOIN fct_household_rfm_monthly p
          ON p.household_id = c.household_id AND p.snapshot_date = DATE '2017-11-30' AND p.is_scored
        WHERE c.snapshot_date = DATE '2017-12-31' AND c.is_scored
        GROUP BY 1, 2""").rows
    at_risk = [r for r in moves if r["to_segment"] == "3. At risk"]
    for r in at_risk:
        out[f"migration/December 2017/3. At risk/from {r['from_segment']}"] = r["households"]
    out["migration/December 2017/3. At risk/Moved In %"] = (
        sum(r["households"] for r in at_risk if r["from_segment"] != "3. At risk")
        / sum(r["households"] for r in at_risk))
    champions = [r for r in moves if r["from_segment"] == "1. Champions"]
    out["migration/December 2017/1. Champions/Stayed %"] = (
        sum(r["households"] for r in champions if r["to_segment"] == "1. Champions")
        / sum(r["households"] for r in champions))
    out["migration/December 2017/all/Migrating Households"] = sum(r["households"] for r in moves)
    out["migration/September 2017/3. At risk/Migrating Households"] = _one("""
        SELECT COUNT(*) AS n FROM fct_household_rfm_monthly
        WHERE snapshot_date = DATE '2017-09-30' AND is_scored AND rfm_segment = '3. At risk'""")["n"]
    return out


def r3_page_sql_values() -> dict[str, float]:
    """R3-04 pages: department changes, stores, where at-risk households came from and campaign
    tests. From fct_sales, the monthly household snapshot and reports/stats_results.json."""
    out: dict[str, float] = {}
    for r in execute_readonly_query("""
            SELECT p.department, SUM(CASE WHEN d.quarter_number = 4 THEN s.sales_value ELSE -s.sales_value END) AS change
            FROM fct_sales s JOIN dim_product p USING (product_id) JOIN dim_date d ON d.date_key = s.business_date
            WHERE s.is_merch AND d.quarter_number IN (3, 4) GROUP BY 1""").rows:
        out[f"department_change/Q4 2017/{r['department']}"] = r["change"]

    for period, quarters in [("2017", "1, 2, 3, 4"), ("Q4 2017", "4")]:
        t = _one(f"""
            WITH st AS (SELECT s.store_id, SUM(s.sales_value) AS sales, COUNT(DISTINCT s.household_id) AS hh
                        FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date
                        WHERE s.is_merch AND d.quarter_number IN ({quarters}) GROUP BY 1)
            SELECT COUNT(*) AS stores, COUNT(*) FILTER (WHERE hh >= 30) AS stores_30,
                   SUM(sales) FILTER (WHERE hh >= 30) / SUM(sales) AS share_30 FROM st""")
        out |= {f"store/{period}/all/Stores with Sales": t["stores"],
                f"store/{period}/all/Stores with 30+ Households": t["stores_30"],
                f"store/{period}/all/Sales in Stores with 30+ Households %": t["share_30"]}
    for r in execute_readonly_query("""
            WITH st AS (
            SELECT CAST(s.store_id AS VARCHAR) AS store_id,
                   SUM(s.sales_value) FILTER (WHERE d.quarter_number = 4) AS q4,
                   SUM(s.sales_value) FILTER (WHERE d.quarter_number = 3) AS q3,
                   COUNT(DISTINCT s.household_id) FILTER (WHERE d.quarter_number = 4) AS hh,
                   COUNT(DISTINCT s.basket_id) FILTER (WHERE d.quarter_number = 4) AS baskets
            FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date
            WHERE s.is_merch GROUP BY 1)
            SELECT *, (SELECT SUM(q4) FROM st) AS all_q4 FROM st WHERE store_id IN ('367', '406', '292')""").rows:
        key = f"store/Q4 2017/{r['store_id']}"
        out |= {f"{key}/Net Sales": r["q4"], f"{key}/Store Sales Share %": r["q4"] / r["all_q4"],
                f"{key}/Net Sales QoQ %": r["q4"] / r["q3"] - 1, f"{key}/Households": r["hh"],
                f"{key}/Avg Basket Value": r["q4"] / r["baskets"]}

    origins = execute_readonly_query("""
        SELECT COALESCE(p.rfm_segment, '0. First trip this month') AS from_segment, COUNT(*) AS households
        FROM fct_household_rfm_monthly c
        LEFT JOIN fct_household_rfm_monthly p
          ON p.household_id = c.household_id AND p.snapshot_date = DATE '2017-11-30' AND p.is_scored
        WHERE c.snapshot_date = DATE '2017-12-31' AND c.is_scored AND c.rfm_segment = '3. At risk'
        GROUP BY 1""").rows
    for r in origins:
        out[f"prior_segment_share/December 2017/3. At risk/from {r['from_segment']}"] = (
            r["households"] / sum(o["households"] for o in origins))

    for campaign_type, t in load_stats().get("campaign_did", {}).items():
        out |= {f"campaign/{campaign_type}/Launch Effect": t["did"]["effect_per_household_week"],
                f"campaign/{campaign_type}/Placebo Effect": t["placebo"]["effect_per_household_week"],
                f"campaign/{campaign_type}/Placebo Check is Fails": int(t["placebo"]["p_value"] < 0.05)}
    return out


def redesign_sql_values() -> dict[str, float]:
    """R3-05 redesign: each quarter's household change and each segment's share of households."""
    hh = {r["quarter_name"]: r["hh"] for r in execute_readonly_query("""
        SELECT d.quarter_name, COUNT(DISTINCT s.household_id) AS hh
        FROM fct_sales s JOIN dim_date d ON d.date_key = s.business_date WHERE s.is_merch GROUP BY 1""").rows}
    names = sorted(hh)
    out = {f"redesign/{q}/Households QoQ %": hh[q] / hh[before] - 1 for before, q in zip(names, names[1:], strict=False)}
    segments = execute_readonly_query("""
        SELECT r.rfm_segment, COUNT(DISTINCT s.household_id) AS hh
        FROM fct_sales s JOIN mart_rfm_segments r USING (household_id) WHERE s.is_merch GROUP BY 1""").rows
    total = sum(r["hh"] for r in segments)
    return out | {f"redesign/{r['rfm_segment']}/Segment Household Share %": r["hh"] / total for r in segments}


def _flatten(d: dict, prefix: str = "") -> dict[str, float]:
    flat = {}
    for k, v in d.items():
        if k.startswith("_"):
            continue
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            flat |= _flatten(v, f"{key}/")
        else:
            flat[key] = v
    return flat


def reconcile() -> list[dict]:
    dax = _flatten(json.loads(DAX_PATH.read_text(encoding="utf-8")))
    sql = sql_values()
    rows = []
    for key, dax_value in dax.items():
        sql_value = sql.get(key)
        ok = sql_value is not None and math.isclose(
            float(dax_value), float(sql_value), rel_tol=TOLERANCE, abs_tol=1e-9)
        rows.append({"check": key, "dax": dax_value, "sql": sql_value, "match": ok})
    return rows


def _fmt(v) -> str:
    if v is None:
        return "missing"
    v = float(v)
    return f"{v:,.0f}" if v.is_integer() or abs(v) >= 1000 else f"{v:.6f}"


def write() -> list[dict]:
    rows = reconcile()
    passed = sum(r["match"] for r in rows)
    lines = [
        "# Power BI to SQL reconciliation", "",
        f"**{passed} of {len(rows)} values match** (relative tolerance {TOLERANCE:g}).", "",
        "DAX values come from the live Power BI model (`reports/powerbi_dax_results.json`). SQL values are "
        "recomputed independently against the DuckDB warehouse by `python -m retail.reconcile`. "
        "`tests/test_reconciliation.py` repeats the check on every test run.", "",
        "| Check | DAX (Power BI) | SQL (DuckDB) | Match |", "| --- | ---: | ---: | :---: |",
    ]
    lines += [f"| {r['check']} | {_fmt(r['dax'])} | {_fmt(r['sql'])} | {'yes' if r['match'] else '**NO**'} |"
              for r in rows]
    OUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


def main() -> None:
    rows = write()
    bad = [r for r in rows if not r["match"]]
    print(f"{len(rows) - len(bad)}/{len(rows)} match. Report: {OUT_PATH}")
    for r in bad:
        print("  MISMATCH", r)


if __name__ == "__main__":
    main()
