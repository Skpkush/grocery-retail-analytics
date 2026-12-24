"""Streamlit front end: executive dashboard, deep dives, copilot, governance."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

st.set_page_config(page_title="Retail Analytics", page_icon="🛒", layout="wide")

from retail import analytics, audit  # noqa: E402
from retail.config import QUALITY_REPORT_PATH, WAREHOUSE_PATH  # noqa: E402
from retail.findings import holdout_recommendation  # noqa: E402
from retail.sql_guard import SQLValidationError, execute_readonly_query  # noqa: E402

TEAL, AMBER, SLATE = "#0F766E", "#D97706", "#475569"
st.markdown(
    """<style>
    .block-container {padding-top: 1.6rem; max-width: 1300px;}
    [data-testid="stMetricValue"] {font-size: 1.6rem;}
    .note {color: #475569; font-size: 0.92rem;}
    </style>""",
    unsafe_allow_html=True,
)



@st.cache_resource(show_spinner=False)
def ensure_warehouse() -> None:
    """Build the warehouse on first start (e.g. a fresh Streamlit Cloud container).

    The 20.9M-row promotions file needs more memory than a small host has, so it is
    skipped; the promotion results come from the committed reports instead.
    """
    if WAREHOUSE_PATH.exists():
        return
    os.environ.setdefault("RETAIL_SKIP_TABLES", "promotions")
    from retail import pipeline

    try:
        pipeline.build_warehouse()
    except BaseException:
        WAREHOUSE_PATH.unlink(missing_ok=True)  # never leave a half-built warehouse behind
        raise


if not WAREHOUSE_PATH.exists():
    with st.spinner("First start: downloading the data and building the warehouse "
                    "(about 2-3 minutes)..."):
        try:
            ensure_warehouse()
        except BaseException as exc:
            ensure_warehouse.clear()
            st.error(f"Could not build the warehouse: {exc}. Run `python -m retail.pipeline` "
                     "locally to see the full log.")
            st.stop()


@st.cache_data(show_spinner=False)
def run(key: str) -> pd.DataFrame:
    return analytics.run_analysis(key)


@st.cache_data(show_spinner=False)
def stats() -> dict:
    return analytics.load_stats()


@st.cache_data(show_spinner=False)
def report_json(name: str) -> dict:
    """A committed results file in reports/ (sensitivity.json, event_study.json)."""
    path = Path(__file__).resolve().parent / "reports" / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@st.cache_data(show_spinner=False)
def structured_findings() -> list[dict]:
    path = Path(__file__).resolve().parent / "reports" / "findings.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


# Column names a reader would not recognise; any other name only loses its underscores.
LABELS = {
    "net_sales": "Net sales ($)", "discount_rate_pct": "Discount rate (%)",
    "sales_share_pct": "Share of sales (%)", "share_pct": "Share of redemptions (%)",
    "difference_pct": "Difference in sales (%)", "decile": "Household decile (1 = highest spend)",
    "week_start": "Week starting", "deal_segment": "Share bought on deal", "household_comp": "Household type",
    "day_name": "Day", "daypart": "Time of day", "avg of avg_basket_value": "Basket ($)",
    "effect_$_per_household_week": "Change in spend per household per week ($)",
    "event_week": "Weeks from launch", "estimate": "Change in weekly spend ($)",
    "placebo_pre": "Placebo window", "pre": "Before launch", "post": "After launch", "ci_low": "95% CI low", "ci_high": "95% CI high", "p_value": "p-value",
    "category_a": "Category A", "category_b": "Category B",
}


def label(name: str | None) -> str | None:
    if not name or name in LABELS or not name.islower():  # text that is already a title stays as it is
        return LABELS.get(name, name)
    return name.removesuffix("_pct").replace("_", " ").capitalize() + (" (%)" if name.endswith("_pct") else "")


def table(df: pd.DataFrame) -> None:
    st.dataframe(df.rename(columns=label), hide_index=True, width="stretch")


def readable(fig):
    """Axis, legend and colour-bar titles in words instead of column names."""
    fig.for_each_xaxis(lambda a: a.update(title_text=label(a.title.text)))
    fig.for_each_yaxis(lambda a: a.update(title_text=label(a.title.text)))
    fig.for_each_trace(lambda t: t.update(name=LABELS[t.name]) if t.name in LABELS else None)
    fig.for_each_annotation(lambda a: a.update(text=a.text.replace("campaign_type=", "")))
    fig.update_layout(legend_title_text=label(fig.layout.legend.title.text))
    if fig.layout.coloraxis.colorbar.title.text:
        fig.update_layout(coloraxis_colorbar_title_text=label(fig.layout.coloraxis.colorbar.title.text))
    return fig


def chart(fig, height: int = 360):
    readable(fig)
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=10, t=50, b=10),
                      title_font_size=15)
    st.plotly_chart(fig, width="stretch")


def md(text: str) -> str:
    """Escape $ so Streamlit does not render currency pairs as LaTeX."""
    return text.replace("$", "\\$")


def note(text: str) -> None:
    st.markdown(f'<p class="note">{text}</p>', unsafe_allow_html=True)


# --- pages ----------------------------------------------------------------------

def overview() -> None:
    kpi = analytics.kpi_summary()
    st.subheader("Q4 2017 vs Q3 2017")
    cards = [("Net sales", "net_sales", lambda v: f"${v / 1e6:,.2f}M", "%"),
             ("Baskets", "baskets", lambda v: f"{v:,.0f}", "%"),
             ("Avg basket", "avg_basket_value", lambda v: f"${v:,.2f}", "%"),
             ("Households", "households", lambda v: f"{v:,.0f}", "%"),
             ("Discount rate", "discount_rate_pct", lambda v: f"{v:.1f}%", " pts"),
             ("Own-brand share", "private_label_share_pct", lambda v: f"{v:.1f}%", " pts")]
    for col, (label, key, fmt, unit) in zip(st.columns(len(cards)), cards, strict=True):
        item = kpi[key]
        col.metric(label, fmt(item["current"]), f"{item['delta']:+.1f}{unit}",
                   delta_color="inverse" if key == "discount_rate_pct" else "normal",
                   help=f"Q3: {fmt(item['prior'])}")
    st.subheader("Findings and recommendations")
    note("Each finding shows its evidence, the action, the caveat and how much weight it can bear. "
         "No savings or ROI are claimed: the data has no costs, and campaign effects are not identified.")
    for i, f in enumerate(structured_findings(), 1):
        with st.expander(f"{i}. {f['title']}", expanded=i <= 2):
            st.markdown(md(f"**Evidence.** {f['evidence']}"))
            st.markdown(md(f"**Action.** {f['recommendation']}"))
            st.markdown(md(f"**Caveat.** {f['caveat']}"))
            st.caption(f"Confidence: {f['confidence']} · Sources: {', '.join(f['sources'])}")
    weekly = run("weekly_trend")
    weekly = weekly[weekly.retail_week.between(2, 52)]
    fig = px.bar(weekly, x="week_start", y="net_sales", title="Weekly merchandise sales (full weeks)",
                 color_discrete_sequence=[TEAL], hover_data=["holidays", "wow_growth_pct"])
    fig.add_scatter(x=weekly.week_start, y=weekly.rolling_4w_sales, name="4-week average",
                    line=dict(color=AMBER))
    chart(fig)
    left, right = st.columns(2)
    dept = run("department_performance").head(10)
    with left:
        chart(px.bar(dept, x="net_sales", y="department", orientation="h", color="discount_rate_pct",
                     color_continuous_scale="Teal", title="Top departments (colour = discount rate %)")
              .update_yaxes(categoryorder="total ascending"))
    with right:
        st.markdown("**Department scorecard**")
        table(dept)


def customers() -> None:
    left, right = st.columns(2)
    with left:
        rfm = run("rfm_segments")
        chart(px.bar(rfm, x="segment", y="sales_share_pct", text="households",
                     title="RFM segments: share of sales (label = households)",
                     color_discrete_sequence=[TEAL]))
    with right:
        conc = run("customer_concentration")
        fig = px.bar(conc, x="decile", y="sales_share_pct", title="Sales share by household decile",
                     color_discrete_sequence=[TEAL])
        fig.add_scatter(x=conc.decile, y=conc.cumulative_share_pct, name="Cumulative %",
                        line=dict(color=AMBER))
        chart(fig)
    deal = run("discount_dependency")
    chart(px.bar(deal, x="deal_segment", y="sales_share_pct", text="households",
                 title="Deal dependence: share of sales by segment (label = households)",
                 color_discrete_sequence=[SLATE]), height=320)
    st.markdown("**Spend by income and household type** (801 surveyed households)")
    demo = run("demographic_spend")
    pivot = demo.pivot(index="income_band", columns="household_comp", values="avg_annual_sales")
    pivot = pivot.reindex(["Under 35K", "35-74K", "75-124K", "125K+"])
    chart(px.imshow(pivot, text_auto=".0f", color_continuous_scale="Teal", aspect="auto",
                    title="Average annual spend ($)"), height=340)
    left, right = st.columns(2)
    with left:
        st.markdown("**When households shop** (store-local time)")
        pat = run("shopping_patterns")
        chart(px.density_heatmap(pat, x="day_name", y="daypart", z="avg_basket_value",
                                 histfunc="avg", text_auto=".2f", color_continuous_scale="Teal",
                                 category_orders={"day_name": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]},
                                 title="Average basket value ($)"), height=320)
    with right:
        st.markdown("**Bought together** (category affinity)")
        table(run("market_basket").head(10))


def campaigns() -> None:
    s = stats()
    coupons = report_json("sensitivity.json").get("coupons", {})
    if coupons:
        st.markdown("**Coupon redemptions following an earlier purchase** (56-day look-back, "
                    f"common cohort of {coupons['cohort']['redemptions']:,} redemptions, "
                    f"{coupons['cohort']['first_redemption']} to {coupons['cohort']['last_redemption']})")
        rows = []
        for w, v in coupons["by_window"].items():
            for key, label in (("any_product", "Any product the coupon covers"),
                               ("same_product", "The redeemed product")):
                x = v[key]
                rows.append({"look_back_days": int(w), "definition": label, "share_pct": x["pct"],
                             "ci_low": x["ci95_clustered"][0], "ci_high": x["ci95_clustered"][1],
                             "redemptions": x["redemptions"], "households": x["households"]})
        cp = pd.DataFrame(rows)
        fig = px.bar(cp, x="look_back_days", y="share_pct", color="definition", barmode="group",
                     error_y=cp.ci_high - cp.share_pct, error_y_minus=cp.share_pct - cp.ci_low,
                     title="Share of redemptions with an earlier purchase (%), 95% CI, households resampled",
                     color_discrete_sequence=[AMBER, TEAL])
        fig.update_xaxes(type="category", title="Look-back (days)")
        chart(fig, height=320)
        note("The published 50.6% counts a purchase of anything the coupon covers. For the redeemed "
             "product itself (identifiable for about half the redemptions) the share is about a quarter. "
             "Neither measures whether the coupon changed behaviour. Detail: reports/sensitivity.md.")
    table(run("campaign_reach"))
    if "campaign_did" in s:
        st.markdown("**Campaign impact test: difference-in-differences with a placebo check**")
        rows = []
        for ctype, r in s["campaign_did"].items():
            for test in ("did", "placebo"):
                x = r[test]
                rows.append({"campaign_type": ctype,
                             "test": "Launch effect" if test == "did" else "Placebo (pre-launch)",
                             "effect_$_per_household_week": x["effect_per_household_week"],
                             "ci_low": x["ci95"][0], "ci_high": x["ci95"][1],
                             "p_value": "<0.0001" if x["p_value"] < 0.0001 else f"{x['p_value']:.4f}",
                             "causal_claim": "Unsuitable: placebo fails" if r["placebo"]["p_value"] < 0.05
                             else "Placebo passes"})
        did = pd.DataFrame(rows)
        fig = px.scatter(did, x="effect_$_per_household_week", y="campaign_type", color="test",
                         title="Effect on weekly spend ($), 95% CI",
                         color_discrete_sequence=[TEAL, AMBER])
        fig.update_traces(marker_size=12)
        for row in did.itertuples():
            fig.add_shape(type="line", x0=row.ci_low, x1=row.ci_high, y0=row.campaign_type,
                          y1=row.campaign_type, line=dict(color=TEAL if row.test == "Launch effect" else AMBER))
        fig.add_vline(x=0, line_dash="dot", line_color=SLATE)
        chart(fig, height=300)
        table(did.rename(columns={"effect_$_per_household_week": "Effect ($)"}))
        events = report_json("event_study.json")
        if events:
            pts = pd.DataFrame([{**p, "campaign_type": t, "ci_low": p["ci95"][0], "ci_high": p["ci95"][1]}
                                for t, r in events.items() for p in r["points"]])
            fig = px.scatter(pts, x="event_week", y="estimate", facet_col="campaign_type",
                             error_y=pts.ci_high - pts.estimate, error_y_minus=pts.estimate - pts.ci_low,
                             color="period", color_discrete_map={"placebo_pre": AMBER, "pre": AMBER,
                                                                 "post": TEAL},
                             title="Week by week: targeted minus never-targeted households, change in weekly "
                                   "spend ($) against the 8 weeks before launch")
            fig.add_vline(x=-0.5, line_dash="dot", line_color=SLATE)
            fig.add_hline(y=0, line_color=SLATE)
            chart(fig, height=360)
        rec = holdout_recommendation(report_json("experiment_power.json"))
    note("Every campaign type fails the placebo test: targeted households were already moving "
             "differently from never-targeted ones before launch, so no launch figure (including Type C's "
             "+$3.12) is a causal estimate. Recommendation: "
             + rec[0].lower() + rec[1:])


def promotions() -> None:
    promo = report_json("sensitivity.json").get("promotions", {})
    if promo:
        rows = []
        for state, label in (("display_mailer", "Display + mailer"), ("display_only", "Display only"),
                             ("mailer_only", "Mailer only")):
            for scope, v in (("Published pairs", promo["published_population"][state]),
                             ("Common pairs (all three types)", promo["common_pairs"][state]["0"])):
                rows.append({"promotion": label, "pairs": scope, "difference_pct": v["difference_pct"],
                             "ci_low": v["ci95_products_resampled"][0], "ci_high": v["ci95_products_resampled"][1],
                             "n_pairs": v["pairs"]})
        lift = pd.DataFrame(rows)
        chart(px.bar(lift, x="promotion", y="difference_pct", color="pairs", barmode="group",
                     text="difference_pct",
                     error_y=lift.ci_high - lift.difference_pct, error_y_minus=lift.difference_pct - lift.ci_low,
                     title="Sales in promoted weeks vs the same product x store in unpromoted weeks (%, "
                           "observed association)",
                     color_discrete_sequence=[TEAL, SLATE])
              # At the foot of the bar, where the error bar does not cover the number.
              .update_traces(textposition="inside", insidetextanchor="start", texttemplate="%{text:.1f}%"),
              height=360)
        note("Observed associations, not causal effects: promotions are timed to demand. The published "
             "figures compare different product x store pairs; the common pairs had all three types. "
             "Intervals resample products. Detail: reports/sensitivity.md.")
    st.markdown("**Own-brand opportunity**: large categories, private-label share and price gap")
    table(run("private_label_gap"))


def ask_page() -> None:
    from retail.copilot import ask

    note("Answers come from the governed SQL library, the metric layer and the documentation. "
         "Every answer lists its sources and is written to the audit log.")
    examples = ["Are coupons incremental?", "Top 10 products in Q4", "Which categories are bought together?",
                "Do campaigns have an impact on spend?", "How is gross sales defined?",
                "Sales in the MEAT department in Q3"]
    choice = st.selectbox("Try an example", [""] + examples)
    question = st.text_input("Your question", value=choice)
    if question:
        with st.spinner("Thinking"):
            result = ask(question)
        st.markdown(md(result.answer))
        st.caption(f"Route: {result.route} · mode: {result.mode} · {result.latency_ms} ms")
        if result.sql:
            with st.expander("SQL that ran"):
                st.code(result.sql, language="sql")


def sql_runner() -> None:
    note("Read-only, governed SQL. One SELECT, no file access, row-capped.")
    library = {a.title: a.sql for a in analytics.list_analyses()}
    pick = st.selectbox("Start from the analysis library", list(library))
    sql = st.text_area("SQL", library[pick], height=300, key=f"sql-{pick}")
    if st.button("Run", type="primary"):
        try:
            res = execute_readonly_query(sql, max_rows=1000)
            df = pd.DataFrame(res.rows, columns=res.columns)
            st.caption(f"{res.row_count:,} rows" + (" (truncated)" if res.truncated else ""))
            st.dataframe(df, hide_index=True, width="stretch")
            st.download_button("Download CSV", df.to_csv(index=False), "query.csv", "text/csv")
        except SQLValidationError as exc:
            st.error(f"Blocked: {exc}")
        except Exception as exc:
            st.error(f"Query failed: {exc}")


def quality() -> None:
    report = json.loads(QUALITY_REPORT_PATH.read_text(encoding="utf-8"))
    checks = pd.DataFrame(report["checks"])
    a, b, c = st.columns(3)
    a.metric("Checks passed", f"{report['passed']}/{report['total']}")
    b.metric("Blocking checks", int((checks.severity == "error").sum()))
    c.metric("Documented warnings", int(((checks.severity == "warn") & (checks.violations > 0)).sum()))
    checks["status"] = checks.apply(lambda r: "✅" if r.passed and not (r.severity == "warn" and r.violations)
                                    else ("⚠️" if r.passed else "❌"), axis=1)
    st.dataframe(checks[["status", "name", "severity", "violations", "description"]],
                 hide_index=True, width="stretch")

    st.subheader("Power BI measures reconciled with SQL")
    try:
        from retail.reconcile import reconcile

        rec = pd.DataFrame(reconcile())
        st.metric("Values matching", f"{int(rec.match.sum())}/{len(rec)}")
        st.dataframe(rec, hide_index=True, width="stretch")
        note("DAX values come from the live Power BI model (reports/powerbi_dax_results.json); SQL "
             "values are recomputed here against the warehouse.")
    except Exception as exc:  # e.g. promotions skipped on a small machine
        st.info(f"Reconciliation unavailable: {exc}")


def audit_page() -> None:
    events = audit.read_recent(200)
    if not events:
        st.info("No questions asked yet.")
        return
    df = pd.DataFrame(events)
    a, b, c = st.columns(3)
    a.metric("Questions", len(df))
    b.metric("Median latency", f"{int(df.latency_ms.median())} ms")
    c.metric("Errors", int(df.error.notna().sum()))
    st.dataframe(df, hide_index=True, width="stretch")


def page(render, title: str, url: str, icon: str, default: bool = False):
    def body():
        st.title(title)
        note("1.46M real grocery transactions from 2,469 households (84.51° / dunnhumby), 2017. "
             "Merchandise only: fuel and gift cards excluded.")
        render()
    return st.Page(body, title=title, url_path=url, icon=icon, default=default)


navigation = st.navigation({
    "Analysis": [
        page(overview, "Overview", "overview", "📊", default=True),
        page(customers, "Customers", "customers", "👥"),
        page(campaigns, "Campaigns & coupons", "campaigns", "🎯"),
        page(promotions, "Promotions & pricing", "promotions", "🏷️"),
    ],
    "Tools": [
        page(ask_page, "Ask the data", "ask", "💬"),
        page(sql_runner, "SQL runner", "sql", "🧮"),
    ],
    "Governance": [
        page(quality, "Data quality", "quality", "✅"),
        page(audit_page, "Audit log", "audit", "📜"),
    ],
})
navigation.run()
