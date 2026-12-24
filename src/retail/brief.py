"""Executive brief and interview Q&A, with every number traced to a query or test (R1-10).

Every number in reports/executive_brief.md and docs/interview_qa.md is a Fact: a
value, how it is shown, where it comes from and what checks it. A fact comes
either from a SQL query run here against the warehouse (QUERIES, or an analysis
in analyses/), or from a results file written by a tested module
(reports/*.json). The prose templates below contain no digits of their own,
outside `code` and the quarter names Q3 and Q4; tests/test_executive_brief.py
checks that, so a number cannot be typed into the brief by hand.

Writes reports/executive_brief.md, reports/executive_brief.json and
docs/interview_qa.md.

    python -m retail.brief
"""

from __future__ import annotations

import importlib.util
import json
import logging
import re
import string
from dataclasses import asdict, dataclass

import yaml

from retail.config import LANDING_DIR, PROJECT_ROOT, REPORTS_DIR, skipped_tables
from retail.transform import connect

logger = logging.getLogger(__name__)

MD_PATH = REPORTS_DIR / "executive_brief.md"
JSON_PATH = REPORTS_DIR / "executive_brief.json"
QA_PATH = PROJECT_ROOT / "docs" / "interview_qa.md"
MANIFEST_PATH = PROJECT_ROOT / "target" / "manifest.json"

CONTROL_TOTALS = "scripts/control_totals.py"
BRIDGE_TEST = "tests/dbt/assert_revenue_bridge_closes.sql"
RFM_TEST = "tests/dbt/assert_rfm_migration_balances.sql"


@dataclass
class Fact:
    name: str
    value: float | int | str
    text: str
    source: str
    checked_by: str


# --------------------------------------------------------------------------- formatting

def money(v: float, signed: bool = False) -> str:
    sign = ("+" if v >= 0 else "-") if signed else ("-" if v < 0 else "")
    return f"{sign}${abs(v):,.2f}"


def count(v: float) -> str:
    return f"{int(v):,}"


def pct(v: float, decimals: int = 1) -> str:
    return f"{v:.{decimals}f}%"


def ci_pct(ci: list[float]) -> str:
    return f"95% CI {ci[0]:.1f}-{ci[1]:.1f}%"


def ci_money(ci: list[float]) -> str:
    return f"95% CI {money(ci[0], True)} to {money(ci[1], True)}"


# --------------------------------------------------------------------------- warehouse queries

_Q3 = "JOIN dim_date d ON d.date_key = {t}.business_date WHERE d.quarter_number = 3"
_Q4 = "JOIN dim_date d ON d.date_key = {t}.business_date WHERE d.quarter_number = 4"
_DEC_AT_RISK = ("FROM mart_rfm_migration WHERE snapshot_date = (SELECT max(snapshot_date) FROM "
                "mart_rfm_migration) AND to_segment = '3. At risk'")

# name: (SQL returning one value, formatter, what checks it)
QUERIES: dict[str, tuple[str, object, str]] = {
    "merch_sales": ("SELECT round(sum(sales_value), 2) FROM fct_sales WHERE is_merch", money, CONTROL_TOTALS),
    "baskets": ("SELECT count(*) FROM fct_baskets", count, CONTROL_TOTALS),
    "households": ("SELECT count(DISTINCT household_id) FROM fct_baskets", count, CONTROL_TOTALS),
    "known_lines": ("SELECT count(*) FROM fct_sales", count, CONTROL_TOTALS),
    "quarantined_lines": ("SELECT count(*) FROM quarantine_transactions", count, CONTROL_TOTALS),
    "promotion_listings": ("SELECT count(*) FROM read_parquet('{landing}/promotions.parquet')", count,
                           CONTROL_TOTALS),
    "promotion_keys": ("SELECT count(*) FROM fct_promotions", count, CONTROL_TOTALS),
    "trips_q3": ("SELECT count(*) FROM fct_baskets b " + _Q3.format(t="b"), count, CONTROL_TOTALS),
    "trips_q4": ("SELECT count(*) FROM fct_baskets b " + _Q4.format(t="b"), count, CONTROL_TOTALS),
    "basket_value_q3": ("SELECT round(sum(s.sales_value) / (SELECT count(*) FROM fct_baskets b "
                        + _Q3.format(t="b") + "), 2) FROM fct_sales s " + _Q3.format(t="s")
                        + " AND s.is_merch", money, BRIDGE_TEST),
    "basket_value_q4": ("SELECT round(sum(s.sales_value) / (SELECT count(*) FROM fct_baskets b "
                        + _Q4.format(t="b") + "), 2) FROM fct_sales s " + _Q4.format(t="s")
                        + " AND s.is_merch", money, BRIDGE_TEST),
    "bridge_change": ("SELECT round(sum(sales_change), 2) FROM mart_revenue_bridge WHERE base_quarter = 3",
                      lambda v: money(v, True), f"{BRIDGE_TEST}, {CONTROL_TOTALS}"),
    "bridge_trips": ("SELECT round(sum(trips_effect), 2) FROM mart_revenue_bridge WHERE base_quarter = 3",
                     lambda v: money(v, True), f"{BRIDGE_TEST}, {CONTROL_TOTALS}"),
    "bridge_basket": ("SELECT round(sum(basket_value_effect), 2) FROM mart_revenue_bridge "
                      "WHERE base_quarter = 3", lambda v: money(v, True), f"{BRIDGE_TEST}, {CONTROL_TOTALS}"),
    "never_targeted": ("SELECT count(DISTINCT household_id) FROM fct_campaign_spend_panel WHERE treated = 0",
                       count, CONTROL_TOTALS),
    "dec_at_risk": ("SELECT sum(households) " + _DEC_AT_RISK, count, RFM_TEST),
    "dec_at_risk_new": ("SELECT sum(households) " + _DEC_AT_RISK
                        + " AND from_segment IS DISTINCT FROM '3. At risk'", count, RFM_TEST),
    "dec_at_risk_from_top": ("SELECT sum(households) " + _DEC_AT_RISK
                             + " AND from_segment IN ('1. Champions', '2. Loyal')", count, RFM_TEST),
}


def query_facts(con) -> list[Fact]:
    facts = []
    for name, (sql, fmt, check) in QUERIES.items():
        value = con.execute(sql.replace("{landing}", LANDING_DIR.as_posix())).fetchone()[0]
        value = float(value) if isinstance(value, float) or "round(" in sql else int(value)
        facts.append(Fact(name, value, fmt(value), f"SQL: {sql}",
                          f"{check}, tests/test_executive_brief.py (re-runs it)"))
    return facts


def analysis_facts() -> list[Fact]:
    """Customer facts from the analyses the findings use (run through the read-only SQL guard)."""
    from retail.analytics import run_analysis

    conc = run_analysis("customer_concentration")
    rfm = run_analysis("rfm_segments").set_index("segment")
    champ, risk = rfm.loc["1. Champions"], rfm.loc["3. At risk"]
    total = int(rfm.households.sum())
    c_src, r_src = "analyses/07_customer_concentration.sql", "analyses/06_rfm_segments.sql"
    check = "tests/test_warehouse.py::test_shares_sum_to_100, tests/test_executive_brief.py (re-runs it)"
    top = 100 / len(conc)
    return [
        Fact("top_decile", top, pct(top, 0), f"{c_src}: one row per decile", check),
        Fact("top_decile_share", float(conc.sales_share_pct.iloc[0]), pct(conc.sales_share_pct.iloc[0]),
             f"{c_src}: first decile, sales_share_pct", check),
        Fact("champions", int(champ.households), count(champ.households), f"{r_src}: 1. Champions", check),
        Fact("champions_hh_share", 100 * champ.households / total, pct(100 * champ.households / total, 0),
             f"{r_src}: Champions households / all segmented households", check),
        Fact("champions_sales_share", float(champ.sales_share_pct), pct(champ.sales_share_pct),
             f"{r_src}: 1. Champions, sales_share_pct", check),
        Fact("at_risk", int(risk.households), count(risk.households), f"{r_src}: 3. At risk", check),
        Fact("at_risk_recency", float(risk.avg_recency_days), f"{risk.avg_recency_days:.0f}",
             f"{r_src}: 3. At risk, avg_recency_days", check),
        Fact("at_risk_sales_share", float(risk.sales_share_pct), pct(risk.sales_share_pct),
             f"{r_src}: 3. At risk, sales_share_pct", check),
    ]


# --------------------------------------------------------------------------- results files

def _json(name: str) -> dict:
    return json.loads((REPORTS_DIR / name).read_text(encoding="utf-8"))


def result_facts() -> list[Fact]:
    sens, stats, exp = _json("sensitivity.json"), _json("stats_results.json"), _json("experiment_power.json")
    dbt_vars = yaml.safe_load((PROJECT_ROOT / "dbt_project.yml").read_text(encoding="utf-8"))["vars"]
    facts: list[Fact] = []

    def add(name, value, text, source, check):
        facts.append(Fact(name, value, text, source, check))

    add("data_year", dbt_vars["data_start_date"][:4], dbt_vars["data_start_date"][:4],
        "dbt_project.yml: var data_start_date",
        "dim_date row-count test in models/marts/core/_core__models.yml")
    add("lookback_days", dbt_vars["habitual_lookback_days"], str(dbt_vars["habitual_lookback_days"]),
        "dbt_project.yml: var habitual_lookback_days", "tests/dbt/assert_coupon_lookbacks_reproduce_published_flag.sql")
    add("incremental_lookback", dbt_vars["incremental_lookback_days"], str(dbt_vars["incremental_lookback_days"]),
        "dbt_project.yml: var incremental_lookback_days", "tests/test_incremental.py, tests/test_replay.py")

    s_src, s_chk = "reports/sensitivity.json", "tests/test_sensitivity.py"
    c = sens["coupons"]
    pub, same = c["published"], c["by_window"]["56"]["same_product"]
    add("coupon_pct", pub["pct"], pct(pub["pct"]), f"{s_src}: coupons.published.pct", s_chk)
    add("coupon_ci", pub["ci95_clustered"], ci_pct(pub["ci95_clustered"]),
        f"{s_src}: coupons.published.ci95_clustered (households resampled)", s_chk)
    add("coupon_redemptions", pub["redemptions"], count(pub["redemptions"]),
        f"{s_src}: coupons.published.redemptions", f"{s_chk}, {CONTROL_TOTALS}")
    add("coupon_households", pub["households"], count(pub["households"]),
        f"{s_src}: coupons.published.households", f"{s_chk}, {CONTROL_TOTALS}")
    add("same_product_pct", same["pct"], pct(same["pct"]),
        f"{s_src}: coupons.by_window.56.same_product.pct", s_chk)
    add("same_product_ci", same["ci95_clustered"], ci_pct(same["ci95_clustered"]),
        f"{s_src}: coupons.by_window.56.same_product.ci95_clustered", s_chk)

    pr = sens["promotions"]
    pp = pr["published_population"]
    common = {k: v["0"] for k, v in pr["common_pairs"].items()}
    add("promo_both", pp["display_mailer"]["difference_pct"], pct(pp["display_mailer"]["difference_pct"]),
        f"{s_src}: promotions.published_population.display_mailer", s_chk)
    add("promo_both_ci", pp["display_mailer"]["ci95_products_resampled"],
        ci_pct(pp["display_mailer"]["ci95_products_resampled"]),
        f"{s_src}: promotions.published_population.display_mailer.ci95_products_resampled", s_chk)
    add("promo_display", pp["display_only"]["difference_pct"], pct(pp["display_only"]["difference_pct"]),
        f"{s_src}: promotions.published_population.display_only", s_chk)
    add("promo_mailer", pp["mailer_only"]["difference_pct"], pct(pp["mailer_only"]["difference_pct"]),
        f"{s_src}: promotions.published_population.mailer_only", s_chk)
    add("common_pairs", pr["common"]["pairs"], count(pr["common"]["pairs"]),
        f"{s_src}: promotions.common.pairs", s_chk)
    add("common_both", common["display_mailer"]["difference_pct"], pct(common["display_mailer"]["difference_pct"]),
        f"{s_src}: promotions.common_pairs.display_mailer.0", s_chk)

    d = stats["campaign_did"]
    st_src, st_chk = "reports/stats_results.json", "tests/test_event_study.py"
    failed = sum(r["placebo"]["p_value"] < 0.05 for r in d.values())
    add("failing_types", [failed, len(d)], f"{failed} of {len(d)}",
        f"{st_src}: campaign_did.*.placebo.p_value < 0.05", st_chk)
    tc = d["Type C"]
    add("typec_launch", tc["did"]["effect_per_household_week"], money(tc["did"]["effect_per_household_week"], True),
        f"{st_src}: campaign_did.Type C.did", st_chk)
    add("typec_launch_ci", tc["did"]["ci95"], ci_money(tc["did"]["ci95"]), f"{st_src}: campaign_did.Type C.did.ci95",
        st_chk)
    add("typec_placebo", tc["placebo"]["effect_per_household_week"],
        money(tc["placebo"]["effect_per_household_week"], True), f"{st_src}: campaign_did.Type C.placebo", st_chk)
    add("typec_placebo_ci", tc["placebo"]["ci95"], ci_money(tc["placebo"]["ci95"]),
        f"{st_src}: campaign_did.Type C.placebo.ci95", st_chk)

    e_src, e_chk = "reports/experiment_power.json", "tests/test_experiment.py"
    allp = exp["pooled"]["All types"]
    smallest = allp["smallest_holdout_that_detects"]
    add("alpha", exp["alpha"], pct(100 * exp["alpha"], 0), f"{e_src}: alpha", e_chk)
    add("power", exp["power"], pct(100 * exp["power"], 0), f"{e_src}: power", e_chk)
    add("holdout", exp["holdout"], pct(100 * exp["holdout"], 0), f"{e_src}: holdout", e_chk)
    add("pooled_campaigns", allp["campaigns"], count(allp["campaigns"]), f"{e_src}: pooled.All types.campaigns",
        e_chk)
    add("mde_10", allp["mde"], money(allp["mde"]), f"{e_src}: pooled.All types.mde", e_chk)
    add("min_effect", exp["minimum_effect"], money(exp["minimum_effect"]), f"{e_src}: minimum_effect", e_chk)
    add("power_at_min", allp["power_at_min_effect"], pct(100 * allp["power_at_min_effect"], 0),
        f"{e_src}: pooled.All types.power_at_min_effect", e_chk)
    add("smallest_holdout", smallest, pct(100 * smallest, 0) if smallest else "none up to 50%",
        f"{e_src}: pooled.All types.smallest_holdout_that_detects", e_chk)
    add("mde_smallest", allp["mde_by_holdout"][f"{smallest:.0%}"] if smallest else None,
        money(allp["mde_by_holdout"][f"{smallest:.0%}"]) if smallest else "n/a",
        f"{e_src}: pooled.All types.mde_by_holdout", e_chk)
    typ = exp["typical_campaign"]["Type A"]
    add("typea_mde", typ["mde"], money(typ["mde"]), f"{e_src}: typical_campaign.Type A.mde", e_chk)
    add("typea_households", typ["households"], count(typ["households"]),
        f"{e_src}: typical_campaign.Type A.households", e_chk)
    return facts


def check_facts() -> list[Fact]:
    """Counts of checks that pass: control totals, dbt tests, Power BI against SQL."""
    from retail import reconcile, sql_guard

    spec = importlib.util.spec_from_file_location("control_totals", PROJECT_ROOT / CONTROL_TOTALS)
    totals = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(totals)
    # DuckDB allows one connection configuration per file per process: release the
    # governed read-only connection before the control-totals script opens its own.
    sql_guard.reset_connection()
    ct = totals.run()
    recon = reconcile.reconcile()
    sql_guard.reset_connection()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    # Disabled tests (the R2-03 history demo's, off by default) stay in the manifest.
    tests = [n for n in manifest["nodes"].values()
             if n["resource_type"] == "test" and n["config"].get("enabled", True)]
    ok_ct, ok_rc = sum(r["ok"] for r in ct), sum(r["match"] for r in recon)
    return [
        Fact("control_ok", [ok_ct, len(ct)], f"{ok_ct} of {len(ct)}", CONTROL_TOTALS, CONTROL_TOTALS),
        Fact("recon_ok", [ok_rc, len(recon)], f"{ok_rc} of {len(recon)}", "src/retail/reconcile.py",
             "tests/test_reconciliation.py"),
        Fact("dbt_data_tests", len(tests), count(len(tests)), "target/manifest.json: test nodes",
             "dbt build"),
        Fact("dbt_unit_tests", len(manifest.get("unit_tests", {})), count(len(manifest.get("unit_tests", {}))),
             "target/manifest.json: unit tests", "dbt build"),
    ]


def derived_facts(facts: dict[str, Fact]) -> list[Fact]:
    dup = facts["promotion_listings"].value - facts["promotion_keys"].value
    return [Fact("promotion_duplicates", dup, count(dup), "promotion_listings - promotion_keys",
                 f"{CONTROL_TOTALS} (both counts)")]


def collect() -> dict[str, Fact]:
    from retail import sql_guard

    sql_guard.reset_connection()  # one connection configuration per file per process
    con = connect(read_only=True)
    try:
        facts = query_facts(con)
    finally:
        con.close()
    facts += analysis_facts() + result_facts() + check_facts()
    by_name = {f.name: f for f in facts}
    for f in derived_facts(by_name):
        by_name[f.name] = f
    return by_name


# --------------------------------------------------------------------------- templates

BRIEF = """# Executive brief: what the {data_year} loyalty data shows, and what it cannot

_Generated by `python -m retail.brief`. Every number is listed under "Where each number comes
from" with the query or test behind it; the text itself contains no typed-in numbers
(`tests/test_executive_brief.py`)._

**Scope.** {households} loyalty-card households, {baskets} merchandise baskets and
{merch_sales} of merchandise sales in {data_year}. The data has no costs or margins, so
nothing here is a saving or a return on investment.

## Findings

**Sales grew in Q4 because baskets got bigger, not because shoppers came more often.**
Q4 merchandise sales were {bridge_change} against Q3. Trips fell from {trips_q3} to
{trips_q4}, worth {bridge_trips}; the average basket rose from {basket_value_q3} to
{basket_value_q4}, worth {bridge_basket}. _Confidence: high. It is an accounting identity:
it says where the change sits, not why (Q4 holds Thanksgiving and Christmas)._

**A small group of households carries the business.** The top {top_decile} of households
bring in {top_decile_share} of merchandise sales. The {champions} "Champions"
({champions_hh_share} of households) bring in {champions_sales_share}, and {at_risk}
"At risk" households, frequent shoppers with no visit for about {at_risk_recency} days,
still hold {at_risk_sales_share}. Households move quickly: of the {dec_at_risk} at risk at
the end of December (monthly snapshot), {dec_at_risk_new} were not at risk a month earlier,
{dec_at_risk_from_top} of them Loyal or Champions. _Confidence: high for what happened;
segments describe behaviour and do not predict who will leave._

**Half of coupon redemptions follow an earlier purchase of something the coupon covers;
for the product actually redeemed it is about a quarter.** {coupon_pct} of
{coupon_redemptions} redemptions by {coupon_households} households ({coupon_ci}) followed a
purchase of any covered product in the previous {lookback_days} days; for the redeemed
product it is {same_product_pct} ({same_product_ci}). _Confidence: moderate. It is a proxy:
an earlier purchase does not show that the coupon changed nothing._

**Promoted weeks are associated with higher sales.** Against the same product in the same
store in unpromoted weeks, sales were {promo_both} higher with a display and a mailer
({promo_both_ci}), {promo_display} with a display only and {promo_mailer} with a mailer
only. On the {common_pairs} product-store pairs that had all three, display and mailer
together is {common_both}. _Confidence: moderate. An observed association, not a causal
effect: the retailer chooses what and when to promote._

**Campaign effects cannot be measured with this data.** {failing_types} campaign types fail
the pre-launch (placebo) check against the {never_targeted} never-targeted households.
Type C shows {typec_launch} per household per week at launch ({typec_launch_ci}) beside
{typec_placebo} before launch ({typec_placebo_ci}): targeted households were already moving
differently, so the launch figure is not a campaign effect. _Confidence: none; the effect
is not identified._

## Decisions for the business

- **Measure campaigns with a randomised holdout.** At {alpha} significance and {power}
  power, a {holdout} holdout across the {pooled_campaigns} campaigns detects {mde_10} per
  household per week, not the {min_effect} Type C showed (the chance of detecting
  {min_effect} is {power_at_min}). A {smallest_holdout} holdout for one programme cycle
  detects {mde_smallest}. The choice: a larger holdout for one cycle, or accept that effects
  below {mde_10} go unseen (`docs/experiment_design.md`).
- **Set the smallest campaign effect worth acting on.** It needs campaign costs, which are
  not in this data; {min_effect} is a working placeholder.
- **Test coupon exclusions before using them.** Define "recent buyer" by the product
  redeemed, and exclude recent buyers for a random part of the list first.
- **Test display and mailer against mailer only in randomly chosen stores** before making
  displays a rule.

## What this brief does not claim

- No savings or return on investment: the data has no costs or margins.
- No causal effect of promotions or campaigns.
- Panel households only, one year: no year-on-year comparison.

## How the numbers are checked

{known_lines} transaction lines reached the sales table, and {quarantined_lines} lines with
unknown products were quarantined, not deleted. {control_ok} control totals match.
`dbt build` runs {dbt_data_tests} data tests and {dbt_unit_tests} unit tests, and
{recon_ok} values from the Power BI model match SQL.
"""

QA = """# Interview questions and answers

_Generated by `python -m retail.brief` with the same traced numbers as
`reports/executive_brief.md`; the sources are listed at the end. Answers are in my own
voice: edit the wording, not the numbers._

### Give me the two-minute version.

I modelled a grocery retailer's loyalty data ({known_lines} transaction lines with known products,
{households} households, {data_year}) into a tested star schema with dbt, then used it to
ask whether discounts, coupons and campaigns change behaviour. The honest answers: sales
growth in Q4 came from bigger baskets, a small group of households carries the business,
coupons and promotions show associations I can measure but not causes, and campaign
effects cannot be measured with this data, so I designed the experiment that could.

### Why did sales grow in Q4?

Q4 was {bridge_change} against Q3. I split that with a midpoint decomposition into trips
and basket value, so there is no leftover term: trips fell, worth {bridge_trips}, and the
average basket rose from {basket_value_q3} to {basket_value_q4}, worth {bridge_basket}. A
dbt test checks that the pieces add up to the change for every quarter pair. It says where
the change sits, not why; seasonality is the first thing I would test.

### Your campaign analysis shows {typec_launch} a week for Type C. Why not report it as the effect?

Because the same model run on the weeks before launch shows {typec_placebo}. Targeted
households were already moving differently from never-targeted ones, so the launch figure
sits on top of a pre-existing trend. All three campaign types fail that placebo check
({failing_types}). The week-by-week event-study chart shows the gap moving before launch.
Reporting the launch number would be reporting the targeting rule, not the campaign.

### So how would you measure campaigns?

With a randomised holdout drawn from the target lists, so the comparison group is like the
targeted group by design. I sized it at {alpha} significance and {power} power using the
real spend spread and its correlation with pre-launch spend. One Type A campaign of
{typea_households} households with a {holdout} holdout only detects {typea_mde} per
household per week. Pooling the {pooled_campaigns} campaigns gets to {mde_10}, still above
{min_effect}; a {smallest_holdout} holdout gets to {mde_smallest}. Because households sit on
several lists, I took the pooled standard error from redrawing the holdout on the real data
rather than from a formula.

### Are coupons wasted on people who would have bought anyway?

Partly, and the answer depends on the definition. {coupon_pct} of redemptions
({coupon_ci}, households resampled) followed a purchase of any product the coupon covers in
the previous {lookback_days} days. For the product actually redeemed it is
{same_product_pct}. Broad coupons inflate the first number. And it is a proxy: an earlier
purchase does not prove the coupon changed nothing, so I would test any exclusion with a
holdout before using it.

### Promoted weeks show sales {promo_both} higher. Is that what promotions cause?

No. It is an observed association: sales of a product in a store in promoted weeks against
the same product and store in unpromoted weeks. The retailer chooses what and when to
promote, so timing and demand are mixed in. Each published figure also used different
product-store pairs; on the {common_pairs} pairs that had all three promotion types, display
and mailer together is {common_both}. The interval resamples products, not pairs, because a
product's pairs across stores are not independent.

### How do you know the numbers are right?

{control_ok} control totals are checked on every change, and any change has to be explained
or rolled back. `dbt build` runs {dbt_data_tests} data tests and {dbt_unit_tests} unit tests,
and an error stops the build. {recon_ok} values from the Power BI model match the same
figures computed in SQL. Lines with unknown products ({quarantined_lines}) are quarantined,
not deleted, and a blocking test checks that landed lines equal sales plus quarantine.

### What was the hardest data problem?

Silent ones. The promotions file lists some product-store-week keys more than once
({promotion_duplicates} extra listings), which I merge to one row. Timestamps are UTC, and
a fixed cut-off put some lines in the wrong retail week during daylight saving time; a
quality check comparing my week to the retailer's own caught it. And an incremental model
that silently loaded nothing into an empty target, which now has a recovery path and a
blocking test.

### How do incremental loads stay correct?

There is no line-level key, because identical lines are legitimate (the same item scanned
twice). So each run replaces whole trading days from the latest loaded date minus
{incremental_lookback} days, instead of merging rows. Tests check that a rerun changes
nothing, that a withdrawn day is cleared, and that a full rebuild and an incremental run
give the same table row for row, compared both ways.

### Does it run on Microsoft Fabric?

Yes. The same dbt project builds on DuckDB, which is free and fast for this data size, and on
a Fabric Warehouse, where I ran it on a trial capacity with the full data. Every published
table and control total matches between the two; the only differences are in the last decimals
of a few averages and sums. It was not clean at first: Fabric rejected several things DuckDB
accepts, and comparing the two found a rounding error that every test had passed. Power BI
reads the Warehouse through Direct Lake. A load is scheduled every
week with its own sign-in. It refreshes the source tables only: I start the build and the
release myself, and the data is a fixed set, so a weekly run finds nothing new.

### What would you do next?

Run the campaign holdout, because it is the one question the data cannot answer today.
Then test coupon exclusions and display-plus-mailer in randomly chosen stores, so the two
associations become measured effects.

### Did you use AI tools?

Yes. I used Claude Code, an AI coding assistant: it wrote much of the code and
documentation to my plan. I set the plan, the acceptance test for each task and the rules
for what a claim may say, and I treated its work like any contributor's: a task is done
only when its test passes and its evidence is saved, and every number here is generated
from a query or a tested results file, not typed.
"""

_ALLOWED = {"Q3", "Q4"}


def untraced_digits(template: str) -> list[str]:
    """Digits in the template outside {placeholders}, `code` and the quarter names."""
    text = re.sub(r"\{[a-z0-9_]+\}", "", template)
    text = re.sub(r"`[^`]*`", "", text)
    return [w for w in re.findall(r"\S*\d\S*", text) if w.strip(".,;:()?") not in _ALLOWED]


def placeholders(template: str) -> list[str]:
    return [f for _, f, _, _ in string.Formatter().parse(template) if f]


def sources_table(facts: dict[str, Fact], names: list[str]) -> str:
    lines = ["## Where each number comes from", "", "| Number | Value | Source | Checked by |", "|---|---|---|---|"]
    for name in dict.fromkeys(names):
        f = facts[name]
        source = f.source.replace("|", "\\|")
        lines.append(f"| `{name}` | {f.text} | `{source}` | {f.checked_by} |")
    return "\n".join(lines) + "\n"


def render(template: str, facts: dict[str, Fact]) -> str:
    body = template.format(**{name: facts[name].text for name in placeholders(template)})
    return body + "\n" + sources_table(facts, placeholders(template))


def promotions_missing() -> bool:
    """True when promotions were skipped (RETAIL_SKIP_TABLES), as on the CI data pipeline."""
    if "promotions" in skipped_tables():
        return True
    path = REPORTS_DIR / "sensitivity.json"
    return not path.exists() or not json.loads(path.read_text(encoding="utf-8")).get("promotions")


def write() -> dict[str, Fact]:
    """Write the brief and Q&A. Without promotions the brief would be partial, so the
    committed full-data documents are kept as they are."""
    if promotions_missing():
        logger.warning("executive brief not rewritten: promotions were skipped, so the committed "
                       "full-data brief is kept")
        return load() if JSON_PATH.exists() else {}
    facts = collect()
    JSON_PATH.write_text(json.dumps({n: asdict(f) for n, f in facts.items()}, indent=2), encoding="utf-8")
    MD_PATH.write_text(render(BRIEF, facts), encoding="utf-8")
    QA_PATH.write_text(render(QA, facts), encoding="utf-8")
    return facts


def load() -> dict[str, Fact]:
    return {n: Fact(**f) for n, f in json.loads(JSON_PATH.read_text(encoding="utf-8")).items()}


def main() -> None:
    facts = write()
    print(f"{len(facts)} facts; wrote {MD_PATH.name} and {QA_PATH.name}")


if __name__ == "__main__":
    main()
