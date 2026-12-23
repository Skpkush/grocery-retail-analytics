"""The report must work for a store manager, who sees one store, as well as for all stores (R3-06).

Fixed dollar limits emptied "What moved sales?" and cut "$34.34K" to "$0.03..." for a single store.
Limits are now a share of the sales the reader may see.
"""

from __future__ import annotations

import json
import re

import pytest
from conftest import ROOT, requires_warehouse

PAGES = ROOT / "powerbi" / "Retail_Analytics.Report" / "definition" / "pages"
MONEY = re.compile(r"sales|discount|coupons|effect|change", re.I)


def visuals():
    return [(p.parent.parent.parent.name, p.parent.name, json.loads(p.read_text(encoding="utf-8-sig")))
            for p in sorted(PAGES.glob("*/visuals/*/visual.json"))]


def limits(node) -> list[tuple[str, float]]:
    """Every (measure, number) comparison in a visual's filters."""
    found = []
    if isinstance(node, dict):
        c = node.get("Comparison")
        if c and "Measure" in c["Left"]:
            found.append((c["Left"]["Measure"]["Property"], float(c["Right"]["Literal"]["Value"].rstrip("LDM"))))
        node = list(node.values())
    if isinstance(node, list):
        found += [x for child in node for x in limits(child)]
    return found


def saved_limit(page: str, visual: str) -> float:
    (_, value), = limits(next(v for p, n, v in visuals() if (p, n) == (page, visual)).get("filterConfig", {}))
    return value


def test_no_chart_hides_rows_under_a_dollar_amount():
    fixed = [(p, n, m, v) for p, n, visual in visuals() for m, v in limits(visual.get("filterConfig", {}))
             if MONEY.search(m) and not m.endswith("%")]
    assert not fixed, "use a share of the viewer's sales (share_at_least)"


def test_no_card_is_fixed_to_millions():
    fixed = [(p, n) for p, n, visual in visuals()
             if '"1000000D"' in json.dumps(visual).replace("'", '"')]
    assert not fixed


@requires_warehouse
@pytest.mark.parametrize("store", [None, "367"])
def test_the_limits_keep_the_full_report_and_show_one_store(store):
    from retail.sql_guard import execute_readonly_query as q

    scope = "s.is_merch" + (f" AND s.store_id = '{store}'" if store else "")
    rows = q(f"""SELECT EXTRACT(quarter FROM s.business_date) qn, p.department d, SUM(s.sales_value) v
                 FROM fct_sales s JOIN dim_product p USING (product_id) WHERE {scope} GROUP BY 1, 2""").rows
    sales = {(r["qn"], r["d"]): float(r["v"]) for r in rows}
    total = {n: sum(v for (qn, _), v in sales.items() if qn == n) for n in (1, 2, 3, 4)}
    names = {d for _, d in sales}
    for page, dollars in (("executive_overview", 2000), ("revenue_drivers", 1500)):
        share = saved_limit(page, "departments")
        for n in (2, 3, 4):
            change = {d: abs(sales.get((n, d), 0) - sales.get((n - 1, d), 0)) for d in names}
            shown = {d for d, v in change.items() if v / total[n] >= share}
            if store:
                assert len(shown) >= 5
            else:
                assert shown == {d for d, v in change.items() if v >= dollars}
    for visual, field, dollars in (("departments", "department", 20000), ("reach", "product_category", 5000)):
        share = saved_limit("product_analytics", visual)
        rows = q(f"""SELECT p.{field} d, SUM(s.sales_value) v FROM fct_sales s JOIN dim_product p USING (product_id)
                     WHERE {scope} GROUP BY 1""").rows
        shown = {r["d"] for r in rows if float(r["v"]) / sum(total.values()) >= share}
        if store:
            assert len(shown) >= 5
        else:
            assert shown == {r["d"] for r in rows if float(r["v"]) >= dollars}
