"""F10: row-level security by store, checked against SQL (R3-03).

The Power BI role 'Store Scope' (powerbi/.../roles/Store Scope.tmdl) shows each user only the
stores mapped to them in the synthetic seed seeds/powerbi/rls_store_access.csv, the households
that bought in those stores, and those households' coupon, campaign and migration rows.

The check runs one DAX query per test user under a role and compares every value with SQL
computed here from the base warehouse tables (fct_sales, dim_household, dim_product, the coupon
and campaign facts and the monthly RFM snapshot), not from the pbi_* tables the model reads.

The local Power BI Desktop engine accepts only Windows accounts as EffectiveUserName, so the
made-up users cannot be impersonated there. For each user the check therefore adds a test role
to the open (unsaved) Desktop model: the Store Scope filters with USERPRINCIPALNAME () replaced
by that user's name, and nothing else changed (test_roles() builds them and
tests/bi/test_rls.py checks the substitution). The real role is also run unchanged under the
Windows account, which has no mapping, as a second unmapped user. Signing in as real users is
the Service test in R3-06.

    python -m retail.rls_check --queries   # write the test roles and DAX queries to reports/rls/
    python -m retail.rls_check             # compare reports/rls_results.json with SQL
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re

from retail.config import PROJECT_ROOT, REPORTS_DIR
from retail.sql_guard import execute_readonly_query

ROLE_FILE = (PROJECT_ROOT / "powerbi" / "Retail_Analytics.SemanticModel" / "definition" / "roles"
             / "Store Scope.tmdl")
MAPPING = PROJECT_ROOT / "seeds" / "powerbi" / "rls_store_access.csv"
RESULTS_PATH = REPORTS_DIR / "rls_results.json"
OUT_PATH = REPORTS_DIR / "rls_f10.md"
QUERY_DIR = REPORTS_DIR / "rls"
TOLERANCE = 1e-6
IDENTITY = "USERPRINCIPALNAME ()"
DRILL_DEPARTMENT = "GROCERY"  # the Department Detail drill-through page, entered from Grocery

# Test users: one store, several stores, and a user with no mapping (not in the seed).
USERS = {
    "one store": "store.367@retail-demo.example",
    "several stores": "district.east@retail-demo.example",
    "unmapped": "new.starter@retail-demo.example",
}
# Head office (role National) and the real Store Scope role under the Windows account, which
# has no mapping. Neither needs a test role.
EXTRA_RUNS = {"national": "National", "unmapped (real role, Windows account)": "Store Scope"}

TABLES = ["Sales", "Store", "Store Access", "Household", "Coupon Redemptions", "Campaign Targets",
          "RFM Migration", "Product", "Date", "Campaign", "Promotion Lift", "Campaign Tests",
          "Basket Affinity"]
NATIONAL_TABLES = ["Product", "Date", "Campaign", "Promotion Lift", "Campaign Tests", "Basket Affinity"]


def mapping() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    with MAPPING.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(row["user_principal_name"].lower(), []).append(row["store_id"])
    return {u: sorted(s) for u, s in out.items()}


def role_filters() -> dict[str, str]:
    """Table -> filter expression of the Store Scope role, read from its TMDL."""
    text = ROLE_FILE.read_text(encoding="utf-8")
    return {m.group(1).strip("'"): m.group(2).strip()
            for m in re.finditer(r"^\ttablePermission ('[^']+'|\S+) = (.+)$", text, flags=re.M)}


def test_roles() -> dict[str, dict[str, str]]:
    """One test role per user: the Store Scope filters with the identity function replaced."""
    filters = role_filters()
    return {f"F10 {label}": {t: f.replace(IDENTITY, json.dumps(upn)) for t, f in filters.items()}
            for label, upn in USERS.items()}


def _dax_list(values: list[str]) -> str:
    return "{ " + ", ".join(json.dumps(v) for v in values) + " }" if values else '{ "" }'


def probe_store(stores: list[str]) -> str:
    """The largest store outside the user's scope (its rows must not appear); the largest
    store when every store is in scope."""
    sql = ("SELECT store_id FROM fct_sales WHERE is_merch GROUP BY 1 ORDER BY SUM(sales_value) DESC "
           "LIMIT 5")
    top = [r["store_id"] for r in execute_readonly_query(sql).rows]
    return next((s for s in top if s not in stores), top[0])


def dax_query(upn: str | None, stores: list[str], national: bool = False) -> str:
    """Every F10 value for one user, as (Key, Value) rows. upn None: no Store Access check.
    National (every store in scope) checks against the whole Store table, not a list of 433."""
    allowed = "ALL ( Store[store_id] )" if national else _dax_list(stores)
    probe = probe_store(stores)
    rows = [f'("rows/{t}", COUNTROWS ( \'{t}\' ) + 0)' for t in TABLES]
    rows += [
        f'("leak/Sales rows outside the mapped stores", COUNTROWS ( FILTER ( Sales, NOT Sales[store_id] IN {allowed} ) ) + 0)',
        f'("leak/Store rows outside the mapped stores", COUNTROWS ( FILTER ( Store, NOT Store[store_id] IN {allowed} ) ) + 0)',
        '("leak/Households with no purchase in scope", COUNTROWS ( FILTER ( Household, CALCULATE ( COUNTROWS ( Sales ) ) = 0 ) ) + 0)',
        '("leak/Coupon Redemptions of hidden households", COUNTROWS ( FILTER ( \'Coupon Redemptions\', NOT \'Coupon Redemptions\'[household_id] IN VALUES ( Household[household_id] ) ) ) + 0)',
        '("leak/Campaign Targets of hidden households", COUNTROWS ( FILTER ( \'Campaign Targets\', NOT \'Campaign Targets\'[household_id] IN VALUES ( Household[household_id] ) ) ) + 0)',
        '("leak/RFM Migration of hidden households", COUNTROWS ( FILTER ( \'RFM Migration\', NOT \'RFM Migration\'[household_id] IN VALUES ( Household[household_id] ) ) ) + 0)',
        f'("escape/Sales rows of store {probe} asked for directly", CALCULATE ( COUNTROWS ( Sales ), Sales[store_id] = "{probe}" ) + 0)',
        '("escape/Net Sales with every filter removed", CALCULATE ( [Net Sales], REMOVEFILTERS () ))',
        '("escape/Households with ALL ( Household )", COUNTROWS ( ALL ( Household ) ) + 0)',
        '("measure/Net Sales", [Net Sales])',
        '("measure/Baskets", [Baskets] + 0)',
        '("measure/Households", [Households] + 0)',
        '("measure/Avg Basket Value", [Avg Basket Value])',
        '("measure/Migrating Households, December 2017", CALCULATE ( [Migrating Households], \'Date\'[date_key] = DATE ( 2017, 12, 31 ) ) + 0)',
        '("national/Promotion Lift %, Display + mailer", CALCULATE ( [Promotion Lift %], \'Promotion Lift\'[promotion] = "Display + mailer" ))',
    ]
    if upn is not None:
        rows.append(f'("leak/Store Access rows of other users", COUNTROWS ( FILTER ( \'Store Access\', '
                    f'\'Store Access\'[user_principal_name] <> {json.dumps(upn)} ) ) + 0)')
    d = DRILL_DEPARTMENT
    drill = f'Product[department] = "{d}"'
    rows += [
        f'("drill/{d}/Net Sales", CALCULATE ( [Net Sales], {drill} ))',
        f'("drill/{d}/Category Sales Share %", CALCULATE ( [Category Sales Share %], {drill} ))',
        f'("drill/{d}/Product Penetration %", CALCULATE ( [Product Penetration %], {drill} ))',
        f'("drill/{d}/Private Label Share %", CALCULATE ( [Private Label Share %], {drill} ))',
        f'("drill/{d}/Discount Rate %", CALCULATE ( [Discount Rate %], {drill} ))',
        f'("drill/{d}/weeks with sales", COUNTROWS ( FILTER ( VALUES ( \'Date\'[retail_week] ), CALCULATE ( [Net Sales], {drill} ) <> 0 ) ) + 0)',
        f'("drill/{d}/largest weekly Households", MAXX ( VALUES ( \'Date\'[retail_week] ), CALCULATE ( [Households], {drill} ) ) + 0)',
        f'("drill/{d}/categories with sales", COUNTROWS ( FILTER ( CALCULATETABLE ( VALUES ( Product[product_category] ), {drill} ), CALCULATE ( [Net Sales], {drill} ) <> 0 ) ) + 0)',
    ]
    body = ",\n        ".join(rows)
    return ("// F10 row-level security check, generated by python -m retail.rls_check --queries.\n"
            "// Run under the role named in reports/rls/roles.json.\n"
            "EVALUATE\n    SELECTCOLUMNS (\n        {\n        " + body + "\n        },\n"
            '        "Key", [Value1], "Value", [Value2]\n    )\n')


def runs() -> dict[str, dict]:
    """Every run: role to apply, user (None for the Windows account), mapped stores."""
    m = mapping()
    out = {label: {"role": f"F10 {label}", "user": upn, "stores": m.get(upn.lower(), [])}
           for label, upn in USERS.items()}
    all_stores = [r["store_id"] for r in execute_readonly_query(
        "SELECT DISTINCT store_id FROM fct_sales WHERE is_merch").rows]
    out["national"] = {"role": "National", "user": None, "stores": sorted(all_stores)}
    out["unmapped (real role, Windows account)"] = {"role": "Store Scope", "user": None, "stores": []}
    return out


def _in(stores: list[str]) -> str:
    assert all(re.fullmatch(r"\d+", s) for s in stores)
    return "(" + ", ".join(f"'{s}'" for s in stores) + ")" if stores else "('')"


def sql_values(stores: list[str], upn: str | None, national: bool = False) -> dict[str, float | None]:
    """The same values from the base tables, for a user who may see these stores."""
    s_in = _in(stores)
    q = execute_readonly_query
    one = lambda sql: q(sql).rows[0]  # noqa: E731
    scoped_hh = f"(SELECT DISTINCT household_id FROM fct_sales WHERE is_merch AND store_id IN {s_in})"
    hh_filter = "TRUE" if national else f"household_id IN {scoped_hh}"
    sales = one(f"""SELECT COUNT(*) n, SUM(sales_value) net, COUNT(DISTINCT basket_id) b,
                           COUNT(DISTINCT household_id) h
                    FROM fct_sales WHERE is_merch AND store_id IN {s_in}""")
    first_scored = one("SELECT MIN(snapshot_date) d FROM fct_household_rfm_monthly WHERE is_scored")["d"]
    counts = {
        "Sales": sales["n"],
        "Store": len(stores),
        "Store Access": 0 if upn is None else len(mapping().get(upn.lower(), [])),
        "Household": one(f"SELECT COUNT(*) n FROM dim_household WHERE {hh_filter}")["n"],
        "Coupon Redemptions": one(f"SELECT COUNT(*) n FROM fct_coupon_redemptions WHERE {hh_filter}")["n"],
        "Campaign Targets": one(f"SELECT COUNT(*) n FROM fct_campaign_targets WHERE {hh_filter}")["n"],
        "RFM Migration": one(f"""SELECT COUNT(*) n FROM fct_household_rfm_monthly
                                 WHERE is_scored AND snapshot_date > DATE '{first_scored}' AND {hh_filter}""")["n"],
        "Product": one("SELECT COUNT(*) n FROM dim_product")["n"],
        "Date": one("SELECT COUNT(*) n FROM dim_date")["n"],
        "Campaign": one("SELECT COUNT(*) n FROM dim_campaign")["n"],
        "Promotion Lift": one("SELECT COUNT(*) n FROM analysis_promotion_lift")["n"],
        "Campaign Tests": one("SELECT COUNT(*) n FROM analysis_campaign_tests")["n"],
        "Basket Affinity": one("SELECT COUNT(*) n FROM mart_basket_affinity")["n"],
    }
    if national:  # National sees all stores, including the Store Access mapping
        counts["Store Access"] = sum(len(v) for v in mapping().values())
    hh_all = counts["Household"]
    probe = probe_store(stores)
    out: dict[str, float | None] = {f"rows/{t}": counts[t] for t in TABLES}
    out |= {k: 0 for k in [
        "leak/Sales rows outside the mapped stores", "leak/Store rows outside the mapped stores",
        "leak/Coupon Redemptions of hidden households", "leak/Campaign Targets of hidden households",
        "leak/RFM Migration of hidden households"]}
    # Households with no in-scope purchase: none under Store Scope; under National, the two
    # households with no merchandise purchase at all.
    out["leak/Households with no purchase in scope"] = (
        one(f"SELECT COUNT(*) n FROM dim_household WHERE household_id NOT IN {scoped_hh}")["n"] if national else 0)
    if upn is not None:
        out["leak/Store Access rows of other users"] = 0
    out[f"escape/Sales rows of store {probe} asked for directly"] = (
        one(f"SELECT COUNT(*) n FROM fct_sales WHERE is_merch AND store_id = '{probe}'")["n"] if national else 0)
    out["escape/Net Sales with every filter removed"] = sales["net"]
    out["escape/Households with ALL ( Household )"] = hh_all
    out["measure/Net Sales"] = sales["net"]
    out["measure/Baskets"] = sales["b"]
    out["measure/Households"] = sales["h"]
    out["measure/Avg Basket Value"] = sales["net"] / sales["b"] if sales["b"] else None
    out["measure/Migrating Households, December 2017"] = one(f"""
        SELECT COUNT(*) n FROM fct_household_rfm_monthly
        WHERE is_scored AND snapshot_date = DATE '2017-12-31' AND {hh_filter}""")["n"]
    out["national/Promotion Lift %, Display + mailer"] = one(
        "SELECT lift_pct / 100 v FROM analysis_promotion_lift WHERE promotion = 'Display + mailer'")["v"]
    d = DRILL_DEPARTMENT
    dept = one(f"""
        SELECT SUM(s.sales_value) net, COUNT(DISTINCT s.household_id) h,
               SUM(CASE WHEN p.brand = 'Private' THEN s.sales_value ELSE 0 END) pl,
               SUM(s.retail_disc + s.coupon_match_disc) disc, SUM(s.gross_sales) gross,
               COUNT(DISTINCT CASE WHEN s.sales_value <> 0 THEN p.product_category END) cats
        FROM fct_sales s JOIN dim_product p USING (product_id)
        WHERE s.is_merch AND s.store_id IN {s_in} AND p.department = '{d}'""")
    weekly = q(f"""
        SELECT dd.retail_week, SUM(s.sales_value) net, COUNT(DISTINCT s.household_id) h
        FROM fct_sales s JOIN dim_product p USING (product_id) JOIN dim_date dd ON dd.date_key = s.business_date
        WHERE s.is_merch AND s.store_id IN {s_in} AND p.department = '{d}' GROUP BY 1""").rows
    ratio = lambda a, b: a / b if a is not None and b else None  # noqa: E731
    out |= {
        f"drill/{d}/Net Sales": dept["net"],
        f"drill/{d}/Category Sales Share %": ratio(dept["net"], sales["net"]),
        f"drill/{d}/Product Penetration %": ratio(dept["h"], hh_all),
        f"drill/{d}/Private Label Share %": ratio(dept["pl"], dept["net"]),
        f"drill/{d}/Discount Rate %": ratio(dept["disc"], dept["gross"]),
        f"drill/{d}/weeks with sales": sum(1 for w in weekly if w["net"]),
        f"drill/{d}/largest weekly Households": max((w["h"] for w in weekly), default=0),
        f"drill/{d}/categories with sales": dept["cats"],
    }
    return out


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=TOLERANCE, abs_tol=1e-9)


def reconcile() -> list[dict]:
    stored = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))["runs"]
    rows = []
    for label, run in runs().items():
        expected = sql_values(run["stores"], run["user"], national=run["role"] == "National")
        got = stored[label]
        for key in sorted(expected.keys() | got.keys()):
            rows.append({"run": label, "key": key, "dax": got.get(key), "sql": expected.get(key),
                         "ok": key in got and key in expected and _close(got[key], expected[key])})
    return rows


def _fmt(v) -> str:
    if v is None:
        return "(blank)"
    return f"{v:,.6g}" if isinstance(v, float) and not float(v).is_integer() else f"{int(v):,}"


def write() -> list[dict]:
    rows = reconcile()
    stored = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    run_info = runs()
    lines = ["# F10: row-level security by store", "",
             f"Generated by `python -m retail.rls_check`. DAX values: {stored['_source']}.",
             "SQL values: the base warehouse tables, scoped to each user's stores from the seed.", "",
             f"**{sum(r['ok'] for r in rows)} of {len(rows)} values match.**", "",
             "| Run | Role | Stores in scope | Values | Match |", "|---|---|---|---|---|"]
    for label, info in run_info.items():
        mine = [r for r in rows if r["run"] == label]
        stores = ", ".join(info["stores"]) if 0 < len(info["stores"]) <= 5 else (
            f"all {len(info['stores'])}" if info["stores"] else "none")
        lines.append(f"| {label} | {info['role']} | {stores} | {len(mine)} | "
                     f"{'all' if all(r['ok'] for r in mine) else 'NO'} |")
    for label in run_info:
        lines += ["", f"## {label}", "", "| Check | DAX | SQL | Match |", "|---|---|---|---|"]
        lines += [f"| {r['key']} | {_fmt(r['dax'])} | {_fmt(r['sql'])} | {'yes' if r['ok'] else '**NO**'} |"
                  for r in rows if r["run"] == label]
    OUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


def write_queries() -> None:
    QUERY_DIR.mkdir(parents=True, exist_ok=True)
    info = runs()
    (QUERY_DIR / "roles.json").write_text(json.dumps(
        {"test_roles": test_roles(), "runs": {k: {"role": v["role"], "user": v["user"]} for k, v in info.items()}},
        indent=2) + "\n", encoding="utf-8")
    for label, run in info.items():
        slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
        (QUERY_DIR / f"{slug}.dax").write_text(
            dax_query(run["user"], run["stores"], national=run["role"] == "National"), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queries", action="store_true", help="write the test roles and DAX queries")
    args = parser.parse_args()
    if args.queries:
        write_queries()
        print("Wrote", QUERY_DIR)
        return
    rows = write()
    print(f"{sum(r['ok'] for r in rows)}/{len(rows)} match. Report: {OUT_PATH}")


if __name__ == "__main__":
    main()
