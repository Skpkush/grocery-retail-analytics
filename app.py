"""Streamlit app: four analysis pages, two tools and two governance pages."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))

st.set_page_config(page_title="Grocery Retail Analytics", page_icon="🛒", layout="wide")


def forget_old_code() -> tuple:
    """Let a running app pick up updated files in src/retail without a reboot.

    Streamlit reads app.py on every run but keeps imported modules in memory, and it notices a change in
    them only while someone has the app open. After an update with nobody there, the new app.py would run
    with the old modules. Returns the state of the files, to compare with on the next run.
    """
    files = tuple(sorted((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in (HERE / "src/retail").glob("*.py")))
    if getattr(sys.modules.get("retail"), "_files", files) != files:
        guard = sys.modules.get("retail.sql_guard")
        if guard:
            guard.reset_connection()
        for name in [n for n in sys.modules if n == "retail" or n.startswith("retail.")]:
            sys.modules.pop(name, None)
        st.cache_data.clear()  # results the old code worked out
    return files


code_files = forget_old_code()
import retail  # noqa: E402

retail._files = code_files
from retail import analytics, audit, ui  # noqa: E402
from retail.config import QUALITY_REPORT_PATH, WAREHOUSE_PATH  # noqa: E402
from retail.findings import holdout_recommendation  # noqa: E402
from retail.sql_guard import SQLValidationError, execute_readonly_query  # noqa: E402
from retail.ui import AMBER, GREY, INK, PALE, SLATE, TEAL, TEAL_SCALE  # noqa: E402

REPO = "https://github.com/Skpkush/grocery-retail-analytics"
ui.style()


@st.cache_resource(show_spinner=False)
def ensure_warehouse() -> None:
    """Get the warehouse on first start (e.g. a Streamlit Cloud app that wakes up).

    GitHub Actions keeps a tested copy for the current code; without one, build it here.

    The 20.9M-row promotions file needs more memory than a small host has, so it is
    skipped; the promotion results come from the committed reports instead.
    """
    if WAREHOUSE_PATH.exists():
        return
    os.environ.setdefault("RETAIL_SKIP_TABLES", "promotions")
    from retail import pipeline, prebuilt

    try:
        if not prebuilt.fetch():
            pipeline.build_warehouse()
    except BaseException:
        WAREHOUSE_PATH.unlink(missing_ok=True)  # never leave a half-built warehouse behind
        raise


if not WAREHOUSE_PATH.exists():
    with st.spinner("The app was asleep. Loading the data takes under a minute, or 2-3 minutes "
                    "just after an update..."):
        try:
            ensure_warehouse()
        except BaseException as exc:
            ensure_warehouse.clear()
            st.error(f"Could not build the warehouse: {exc}. Run `python -m retail.pipeline` "
                     "locally to see the full log.")
            st.stop()


# --- data -----------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def run(key: str) -> pd.DataFrame:
    return analytics.run_analysis(key)


@st.cache_data(show_spinner=False)
def kpis(quarter: str) -> dict:
    return analytics.kpi_summary(quarter)


@st.cache_data(show_spinner=False)
def stats() -> dict:
    return analytics.load_stats()


@st.cache_data(show_spinner=False)
def report_json(name: str) -> dict | list:
    """A committed results file in reports/ (sensitivity.json, event_study.json, findings.json)."""
    path = HERE / "reports" / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@st.cache_data(show_spinner=False)
def department_change(quarter: int) -> pd.DataFrame:
    """Each department's change in net sales from the quarter before, largest moves first."""
    result = execute_readonly_query(f"""
        SELECT p.department, SUM(CASE WHEN d.quarter_number = {int(quarter)} THEN s.sales_value
                                      ELSE -s.sales_value END) AS change
        FROM fct_sales s JOIN dim_product p USING (product_id) JOIN dim_date d ON d.date_key = s.business_date
        WHERE s.is_merch AND d.quarter_number IN ({int(quarter) - 1}, {int(quarter)})
        GROUP BY 1 ORDER BY ABS(change) DESC LIMIT 6""")
    return pd.DataFrame(result.rows, columns=result.columns)


# --- analysis pages -------------------------------------------------------------

def quarter_answer(quarter: str, kpi: dict) -> str:
    sales, trips, spend = (kpi[k] for k in ("net_sales", "baskets", "avg_basket_value"))
    total = f"${sales['current'] / 1e6:,.2f}M"
    if sales["delta"] is None:
        return (f"Sales were {total} in {quarter}, the first quarter in the data, "
                "so there is nothing earlier to compare it with.")
    more = "more" if trips["delta"] >= 0 else "fewer"
    joiner = "and" if (trips["delta"] >= 0) == (spend["delta"] >= 0) else "but"
    return (f"Sales {'rose' if sales['delta'] >= 0 else 'fell'} {abs(sales['delta']):.1f}% to {total} in {quarter}. "
            f"Shoppers made {abs(trips['delta']):.1f}% {more} trips {joiner} spent {abs(spend['delta']):.1f}% "
            f"{'more' if spend['delta'] >= 0 else 'less'} on each.")


def quarter_tags(quarter: str, kpi: dict) -> list[str]:
    before = f"Q{int(quarter[1]) - 1}"

    def money(v: float) -> tuple[str, str, str]:
        whole, cents = f"{v:,.2f}".split(".")
        return "$", whole, cents

    def percent(v: float) -> tuple[str, str, str]:
        return "", f"{v:.1f}", "%"

    def number(v: float) -> tuple[str, str, str]:
        return "", f"{v:,.0f}", ""

    def was(parts: tuple[str, str, str]) -> str:
        return parts[0] + parts[1] + ("." if parts[0] and parts[2].isdigit() else "") + parts[2]

    tags = []
    for name, key, split, unit, up_is_good in [
            ("Net sales", "net_sales", lambda v: ("$", f"{v / 1e6:,.2f}", "M"), "%", True),
            ("Trips", "baskets", number, "%", True),
            ("Spend per trip", "avg_basket_value", money, "%", True),
            ("Households", "households", number, "%", True),
            ("Discount rate", "discount_rate_pct", percent, " pts", False),
            ("Own brand", "private_label_share_pct", percent, " pts", True)]:
        item = kpi[key]
        if item["delta"] is None:
            tags.append(ui.tag(name, *split(item["current"]), "", "flat", "no earlier quarter"))
            continue
        move = f"{item['delta']:+.1f}{unit}".replace("-", "−")
        flat = float(f"{item['delta']:.1f}") == 0
        tone = "flat" if flat else "good" if (item["delta"] > 0) == up_is_good else "bad"
        tags.append(ui.tag(name, *split(item["current"]), move, tone, f"was {was(split(item['prior']))} in {before}"))
    return tags


def overview() -> None:
    left, right = st.columns([3, 1], vertical_alignment="top")
    with right:
        picked = st.segmented_control("Quarter of 2017", ["Q1", "Q2", "Q3", "Q4"], default="Q4",
                                      key="quarter") or "Q4"
    quarter = f"{picked} 2017"
    kpi = kpis(quarter)
    with left:
        ui.heading("How is the business doing?", quarter_answer(quarter, kpi))
    ui.shelf(quarter_tags(quarter, kpi))

    left, right = st.columns([3, 2], gap="large")
    with left:
        ui.section("Sales week by week", f"Full weeks of 2017, with the weeks of {picked} in teal.")
        weekly = run("weekly_trend")
        weekly = weekly[weekly.retail_week.between(2, 52)]
        middle = pd.to_datetime(weekly.week_start) + pd.Timedelta(days=3)  # the quarter most of the week falls in
        inside = middle.dt.quarter == int(picked[1])
        fig = go.Figure()
        for mask, name, colour in [(inside, picked, TEAL), (~inside, "Other weeks", PALE)]:
            part = weekly[mask]
            fig.add_bar(x=part.week_start, y=part.net_sales, name=name, marker_color=colour,
                        customdata=part.holidays.fillna("").map(lambda h: f"<br>{h}" if h else ""),
                        hovertemplate="Week of %{x|%d %b}<br>$%{y:,.0f}%{customdata}<extra></extra>")
        fig.add_scatter(x=weekly.week_start, y=weekly.rolling_4w_sales, name="4-week average", mode="lines",
                        line=dict(color=AMBER, width=2.5), hovertemplate="4-week average $%{y:,.0f}<extra></extra>")
        fig.update_layout(barmode="overlay")
        fig.update_yaxes(tickprefix="$", tickformat="~s")
        fig.update_xaxes(showgrid=False, tickformat="%b")
        ui.show(fig, height=380)
    with right, st.container(key="moved"):
        ui.section("What moved sales", "Change from the quarter before. The six departments that moved most.")
        if picked == "Q1":
            st.info("Q1 is the first quarter in the data. Pick a later quarter to see what changed.")
        else:
            moved = department_change(int(picked[1])).iloc[::-1]
            fig = go.Figure(go.Bar(
                x=moved.change, y=moved.department.map(ui.product_name), orientation="h",
                marker_color=[TEAL if c >= 0 else AMBER for c in moved.change],
                customdata=[f"{'+' if c >= 0 else '−'}${abs(c) / 1e3:,.1f}K" for c in moved.change],
                hovertemplate="%{y}: %{customdata}<extra></extra>"))
            low, high = min(float(moved.change.min()), 0), max(float(moved.change.max()), 0)
            for name, change, text in zip(fig.data[0].y, moved.change, fig.data[0].customdata, strict=True):
                # Always right of the bar, so a fall never covers its department's name.
                fig.add_annotation(x=max(change, 0), y=name, text=text, showarrow=False, xanchor="left", xshift=5,
                                   font=dict(color=INK, size=14))
            fig.update_yaxes(showgrid=False)
            fig.update_xaxes(visible=False, range=[low * 1.02, high * 1.02])
            ui.show(fig, height=380, legend=False, right=68)

    ui.section("What to do about it",
               "Findings from the whole year. No savings are claimed: the data has no costs, and campaign "
               "effects cannot be measured with it.")
    for f in report_json("findings.json"):
        left, right = st.columns([5, 7], gap="large")
        left.html(f'<div class="finding"><b>{f["title"]}</b><span>Confidence: {f["confidence"].lower()}</span></div>')
        with right:
            st.html(f'<div class="finding action">{f["recommendation"]}</div>')
            with st.expander("Evidence, caveat and sources"):
                st.markdown(ui.md(f["evidence"]))
                st.markdown(ui.md(f"**Caveat.** {f['caveat']}"))
                st.caption("Sources: " + ", ".join(f["sources"]))

    ui.section("Departments", "The whole of 2017. Reach is the share of households that bought from the department.")
    dept = run("department_performance").head(10).assign(name=lambda d: d.department.map(ui.product_name))
    ui.table(dept, {
        "name": "Department",
        "net_sales": st.column_config.NumberColumn("Net sales", format="$%,.0f"),
        "sales_share_pct": st.column_config.ProgressColumn("Share of sales", format="%.1f%%", min_value=0, max_value=60),
        "penetration_pct": st.column_config.NumberColumn("Reach", format="%.1f%%"),
        "discount_rate_pct": st.column_config.NumberColumn("Discount rate", format="%.1f%%"),
        "private_label_share_pct": st.column_config.NumberColumn("Own-brand share", format="%.1f%%")})


def share_pairs(df: pd.DataFrame, names: str, height: int) -> None:
    """Share of households beside share of sales: how much more (or less) a group is worth than its size."""
    df = df.iloc[::-1]
    households = 100 * df.households / df.households.sum()
    fig = go.Figure()
    for values, name, colour in [(df.sales_share_pct, "Share of sales", TEAL), (households, "Share of households", GREY)]:
        fig.add_bar(x=values, y=df[names].map(ui.segment_name), orientation="h", name=name, marker_color=colour,
                    text=[f"{v:.1f}%" for v in values], textposition="outside", cliponaxis=False,
                    textfont=dict(color=INK, size=13), customdata=df.households,
                    hovertemplate="%{y}<br>" + name + ": %{x:.1f}%<br>%{customdata:,} households<extra></extra>")
    fig.update_xaxes(visible=False, range=[0, 1.18 * max(df.sales_share_pct.max(), households.max())])
    fig.update_layout(legend_traceorder="reversed")
    ui.show(fig, height=height)


def heat(z: pd.DataFrame, text: str, hover: str, extra: pd.DataFrame, height: int) -> None:
    low, high = float(z.min().min()), float(z.max().max())
    fig = go.Figure(go.Heatmap(z=z.values, x=list(z.columns), y=list(z.index), colorscale=TEAL_SCALE, showscale=False,
                               customdata=extra.values, texttemplate=text, hovertemplate=hover, xgap=3, ygap=3,
                               zmin=low, zmax=high, textfont=dict(size=15, color=INK)))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=False, side="top")
    ui.show(fig, height=height, legend=False)


def customers() -> None:
    rfm, conc = run("rfm_segments"), run("customer_concentration")
    top, best = conc.iloc[0], rfm.iloc[0]
    ui.heading("Which customers matter most?",
               f"The top 10% of households bring in {top.sales_share_pct:.1f}% of sales. The {best.households:,} Champions are "
               f"{100 * best.households / rfm.households.sum():.0f}% of shoppers and spend {best.sales_share_pct:.1f}% of the money.")
    left, right = st.columns(2, gap="large")
    with left:
        ui.section("What each group is worth", "Groups by how recently, how often and how much a household buys.")
        share_pairs(rfm, "segment", 440)
    with right:
        ui.section("How concentrated sales are", "Households ranked by spend, highest first.")
        x = [0, *(100 * conc.households.cumsum() / conc.households.sum())]
        fig = go.Figure()
        fig.add_scatter(x=[0, 100], y=[0, 100], mode="lines", name="If every household spent the same",
                        line=dict(color=GREY, width=1.5, dash="dot"), hoverinfo="skip")
        fig.add_scatter(x=x, y=[0, *conc.cumulative_share_pct], mode="lines+markers", name="Actual sales",
                        line=dict(color=TEAL, width=3), marker_size=8, fill="tonexty", fillcolor="rgba(15,118,110,.10)",
                        hovertemplate="Top %{x:.0f}% of households<br>%{y:.1f}% of sales<extra></extra>")
        fig.add_annotation(x=x[1], y=top.sales_share_pct, text=f"Top 10%: {top.sales_share_pct:.1f}% of sales",
                           showarrow=True, ax=125, ay=72, bgcolor="#FFFFFF", arrowcolor=SLATE, font=dict(color=INK, size=14))
        fig.update_xaxes(title_text="Share of households", ticksuffix="%", range=[0, 102])
        fig.update_yaxes(title_text="Share of sales", ticksuffix="%", range=[0, 104])
        ui.show(fig, height=440)

    ui.section("Who buys on deal", "Households by the share of their spend bought at a loyalty discount.")
    share_pairs(run("discount_dependency"), "deal_segment", 330)

    demo = run("demographic_spend")
    ui.section("Spend by income and household type",
               f"Average spend per household in 2017, for the {demo.households.sum():,} households that answered the "
               "survey. Some groups are small, so point at a cell to see how many it holds.")
    bands = ["Under 35K", "35-74K", "75-124K", "125K+"]
    pivot, size = (demo.pivot(index="income_band", columns="household_comp", values=v).reindex(bands)
                   for v in ("avg_annual_sales", "households"))
    heat(pivot, "$%{z:,.0f}", "%{y}, %{x}<br>$%{z:,.0f} a year<br>%{customdata} households<extra></extra>", size, 300)

    ui.section("When the big baskets happen", "Average spend per trip by day and store-local time.")
    pat = run("shopping_patterns").assign(daypart=lambda d: d.daypart.map(ui.segment_name))
    days, parts = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], ["Morning (before 12)", "Afternoon (12-17)", "Evening (17+)"]
    value, trips = (pat.pivot(index="daypart", columns="day_name", values=v).loc[parts, days]
                    for v in ("avg_basket_value", "baskets"))
    heat(value, "$%{z:.2f}", "%{x}, %{y}<br>$%{z:.2f} a trip<br>%{customdata:,} trips<extra></extra>", trips, 250)

    ui.section("What goes in the same basket",
               "How often two categories are bought together, as a multiple of what chance would predict.")
    pairs = run("market_basket").head(8).iloc[::-1]
    fig = go.Figure(go.Bar(
        x=pairs.lift, y=[f"{ui.product_name(a)} + {ui.product_name(b).lower()}" for a, b in
                         zip(pairs.category_a, pairs.category_b, strict=True)],
        orientation="h", marker_color=TEAL, text=[f"{v:.1f}×" for v in pairs.lift], textposition="outside",
        cliponaxis=False, textfont=dict(color=INK), customdata=pairs.baskets_together,
        hovertemplate="%{y}<br>%{x:.2f} times chance<br>%{customdata:,} baskets<extra></extra>"))
    fig.update_xaxes(visible=False)
    ui.show(fig, height=360, legend=False)


def campaigns() -> None:
    did = stats().get("campaign_did", {})
    failed = sum(r["placebo"]["p_value"] < 0.05 for r in did.values())
    ui.heading("Do coupons and campaigns work?",
               f"This data cannot prove it. {failed} of {len(did)} campaign types fail the check made before launch: the "
               "households chosen for campaigns were already changing how much they spent.")

    ui.section("Launch effect beside the check that should be zero",
               "Change in weekly spend per household against households never sent a campaign, with 95% intervals. "
               "Before launch nothing had happened yet, so those amber points should sit on zero.")
    fig = go.Figure()
    rows = []
    for key, name, colour, shift in [("placebo", "Before launch (check)", AMBER, 0.14), ("did", "At launch", TEAL, -0.14)]:
        points = [(i + shift, r[key]) for i, r in enumerate(did.values())]
        fig.add_scatter(
            x=[p["effect_per_household_week"] for _, p in points], y=[y for y, _ in points], mode="markers", name=name,
            marker=dict(size=12, color=colour), customdata=[p["ci95"] for _, p in points],
            error_x=dict(array=[p["ci95"][1] - p["effect_per_household_week"] for _, p in points],
                         arrayminus=[p["effect_per_household_week"] - p["ci95"][0] for _, p in points],
                         color=colour, thickness=2.5, width=6),
            hovertemplate=name + ": %{x:+.2f} dollars<br>95% interval %{customdata[0]:+.2f} to %{customdata[1]:+.2f}<extra></extra>")
        rows += [{"campaign_type": t, "test": name, "effect": r[key]["effect_per_household_week"],
                  "interval": f"{r[key]['ci95'][0]:+.2f} to {r[key]['ci95'][1]:+.2f}",
                  "p": "<0.0001" if r[key]["p_value"] < 0.0001 else f"{r[key]['p_value']:.4f}",
                  "verdict": "No: fails the check" if r["placebo"]["p_value"] < 0.05 else "Passes the check"}
                 for t, r in did.items()]
    fig.add_vline(x=0, line_color=SLATE, line_width=1.5)
    fig.update_yaxes(tickvals=list(range(len(did))), ticktext=list(did), autorange="reversed", showgrid=False)
    fig.update_xaxes(tickformat="$.0f", title_text="Change in weekly spend per household")
    ui.show(fig, height=340)
    with st.expander("The same results as a table"):
        ui.table(pd.DataFrame(rows).sort_values("campaign_type"), {
            "campaign_type": "Campaign", "test": "Test",
            "effect": st.column_config.NumberColumn("Change per week", format="$%+.2f"),
            "interval": "95% interval", "p": "p-value", "verdict": "Can it be read as an effect?"})

    events = report_json("event_study.json")
    if events:
        ui.section("The gap was moving before launch",
                   "Weekly spend of targeted households minus never-targeted ones, compared with the 8 weeks before "
                   "launch. The line marks the launch.")
        pts = pd.DataFrame([{**p, "campaign": t, "low": p["estimate"] - p["ci95"][0], "high": p["ci95"][1] - p["estimate"],
                             "when": "After launch" if p["period"] == "post" else "Before launch"}
                            for t, r in events.items() for p in r["points"]])
        fig = px.scatter(pts, x="event_week", y="estimate", facet_col="campaign", color="when", error_y="high",
                         error_y_minus="low", color_discrete_map={"Before launch": AMBER, "After launch": TEAL},
                         labels={"event_week": "Weeks from launch", "estimate": "Change in weekly spend", "when": ""})
        fig.for_each_annotation(lambda a: a.update(text=f"<b>{a.text.split('=')[-1]}</b>", font=dict(size=15, color=INK)))
        fig.update_traces(marker_size=7, error_y=dict(thickness=1.5, width=0))
        fig.add_vline(x=-0.5, line_color=SLATE, line_width=1.5)
        fig.add_hline(y=0, line_color=GREY, line_width=1)
        fig.update_yaxes(tickformat="$.0f")
        ui.show(fig, height=400, top=66)

    ui.section("What would answer the question")
    st.markdown(ui.md(holdout_recommendation(report_json("experiment_power.json"))))

    coupons = report_json("sensitivity.json").get("coupons", {})
    if coupons:
        cohort = coupons["cohort"]
        ui.section("Coupons often reach people who already buy",
                   f"Share of redemptions that follow an earlier purchase, for {cohort['redemptions']:,} redemptions from "
                   f"{pd.Timestamp(cohort['first_redemption']):%d %B} to {pd.Timestamp(cohort['last_redemption']):%d %B %Y}. "
                   "Lines show 95% intervals, resampling households.")
        fig = go.Figure()
        windows = coupons["by_window"]
        for key, name, colour in [("any_product", "Bought anything the coupon covers", GREY),
                                  ("same_product", "Bought the redeemed product itself", TEAL)]:
            v = [windows[w][key] for w in windows]
            fig.add_bar(x=[f"In the {w} days before" for w in windows], y=[p["pct"] for p in v], name=name, marker_color=colour,
                        text=[f"{p['pct']:.1f}%" for p in v], textposition="inside", insidetextanchor="start",
                        textfont=dict(color=INK if colour == GREY else "#FFFFFF", size=14),
                        error_y=dict(array=[p["ci95_clustered"][1] - p["pct"] for p in v],
                                     arrayminus=[p["pct"] - p["ci95_clustered"][0] for p in v], color=INK, thickness=1.5),
                        hovertemplate="%{x}<br>" + name + ": %{y:.1f}%<extra></extra>")
        fig.update_yaxes(ticksuffix="%")
        fig.update_xaxes(showgrid=False)
        ui.show(fig, height=360)
        ui.note("The redeemed product can be identified for about half the redemptions. Neither measure shows whether the "
                "coupon changed what people bought.")

    ui.section("Campaigns run in 2017", "Length and coupons offered are averages per campaign. The last column is the share of "
                                        "targeted households that redeemed at least one coupon.")
    ui.table(run("campaign_reach"), {
        "campaign_type": "Type", "campaigns": "Campaigns",
        "avg_duration_days": st.column_config.NumberColumn("Length", format="%d days"),
        "households_targeted": st.column_config.NumberColumn("Households", format="%,d"),
        "avg_coupons_offered": st.column_config.NumberColumn("Coupons offered", format="%d"),
        "redemptions": st.column_config.NumberColumn("Redemptions", format="%,d"),
        "household_redemption_rate_pct": st.column_config.NumberColumn("Redeemed any", format="%.1f%%")})


def promotions() -> None:
    promo = report_json("sensitivity.json").get("promotions", {})
    both = promo["published_population"]["display_mailer"]["difference_pct"] if promo else None
    ui.heading("What happens when products are promoted?",
               (f"Sales are {both:.1f}% higher in weeks with both a display and a mailer, the strongest of the three "
                "promotion types. " if both else "")
               + "That is a pattern, not proof: the retailer picks what to promote, and when.")
    if promo:
        ui.section("Promoted weeks against ordinary weeks",
                   "Difference in sales for the same product in the same store. Lines show 95% intervals, resampling products.")
        states = {"display_mailer": "Display + mailer", "display_only": "Display only", "mailer_only": "Mailer only"}
        fig = go.Figure()
        for name, colour, pick in [
                ("All product and store pairs", TEAL, lambda s: promo["published_population"][s]),
                ("Only pairs that had all three types", GREY, lambda s: promo["common_pairs"][s]["0"])]:
            v = [pick(s) for s in states]
            fig.add_bar(x=list(states.values()), y=[p["difference_pct"] for p in v], name=name, marker_color=colour,
                        # At the foot of the bar, where the interval does not cover the number.
                        text=[f"+{p['difference_pct']:.1f}%" for p in v], textposition="inside", insidetextanchor="start",
                        textfont=dict(color=INK if colour == GREY else "#FFFFFF", size=15),
                        error_y=dict(array=[p["ci95_products_resampled"][1] - p["difference_pct"] for p in v],
                                     arrayminus=[p["difference_pct"] - p["ci95_products_resampled"][0] for p in v],
                                     color=INK, thickness=1.5),
                        customdata=[p["pairs"] for p in v],
                        hovertemplate="%{x}<br>%{y:.1f}% higher sales<br>%{customdata:,} pairs<extra></extra>")
        fig.update_yaxes(ticksuffix="%")
        fig.update_xaxes(showgrid=False, tickfont=dict(size=15, color=INK))
        ui.show(fig, height=400)

    gap = run("private_label_gap").assign(name=lambda d: d.product_category.map(ui.product_name))
    shown = gap[gap.private_price_gap_pct.notna()]
    chance = (shown.private_label_share_pct < 15) & (shown.private_price_gap_pct > 30)
    ui.section("Where own brand has room to grow",
               f"The {len(gap)} largest categories. In the {int(chance.sum())} named in teal, own brand costs over 30% less than "
               "national brands but has under 15% of sales.")
    fig = go.Figure()
    spots = {"Soft drinks": "bottom center", "Frozen pizza": "top right"}
    for mask, name, colour in [(~chance, "Other categories", GREY), (chance, "Low share, much cheaper", TEAL)]:
        part = shown[mask]
        fig.add_scatter(x=part.private_label_share_pct, y=part.private_price_gap_pct, name=name,
                        mode="markers+text" if name != "Other categories" else "markers", text=part.name,
                        textposition=[spots.get(n, "middle right") for n in part.name], textfont=dict(color=INK, size=14),
                        marker=dict(size=(part.net_sales / 180).pow(0.5), color=colour, opacity=0.85,
                                    line=dict(color="#FFFFFF", width=1.5)),
                        customdata=part.net_sales, cliponaxis=False,
                        hovertemplate="%{text}<br>Own-brand share %{x:.1f}%<br>Own brand %{y:.1f}% cheaper"
                                      "<br>Sales $%{customdata:,.0f}<extra></extra>")
    fig.add_hline(y=0, line_color=GREY, line_width=1)
    fig.update_xaxes(title_text="Own-brand share of category sales", ticksuffix="%", rangemode="tozero")
    fig.update_yaxes(title_text="Own brand cheaper by", ticksuffix="%")
    fig.update_layout(legend_itemsizing="constant")
    ui.show(fig, height=460)
    ui.note(f"A bigger circle means more sales. {len(gap) - len(shown)} categories with no own-brand price are not on the chart.")
    with st.expander("All categories as a table"):
        ui.table(gap, {
            "name": "Category", "net_sales": st.column_config.NumberColumn("Net sales", format="$%,.0f"),
            "private_label_share_pct": st.column_config.NumberColumn("Own-brand share", format="%.1f%%"),
            "private_unit_price": st.column_config.NumberColumn("Own-brand price", format="$%.2f"),
            "national_unit_price": st.column_config.NumberColumn("National-brand price", format="$%.2f"),
            "private_price_gap_pct": st.column_config.NumberColumn("Own brand cheaper by", format="%.1f%%")})


# --- tools ----------------------------------------------------------------------

EXAMPLES = ["Are coupons incremental?", "Top 10 products in Q4", "Which categories are bought together?",
            "Do campaigns have an impact on spend?", "How is gross sales defined?", "Sales in the MEAT department in Q3"]


def use_example() -> None:
    if st.session_state.example:
        st.session_state.question = st.session_state.example


def ask_page() -> None:
    from retail.copilot import ask

    ui.heading("Ask the data", "Type a question in plain English. Each answer comes from checked SQL, the metric definitions "
                               "or the documentation, and names its sources.")
    question = st.text_input("Your question", key="question", placeholder="For example: Top 10 products in Q4")
    st.pills("Or try one of these", EXAMPLES, key="example", on_change=use_example)
    if question:
        with st.spinner("Looking it up"):
            result = ask(question)
        st.divider()
        st.markdown(ui.md(result.answer))
        if result.sql:
            with st.expander("The SQL behind this answer"):
                st.code(result.sql, language="sql")
        st.caption(f"Answered in {result.latency_ms} ms (source: {ROUTES.get(result.route, result.route).lower()}). Saved to the audit log.")


def sql_runner() -> None:
    ui.heading("Query the warehouse", "Start from one of the project's own analyses or write your own SELECT. Queries can only "
                                      "read, cannot open files, and return up to 1,000 rows.")
    library = {a.title: a.sql for a in analytics.list_analyses()}
    pick = st.selectbox("Start from an analysis", list(library))
    sql = st.text_area("SQL", library[pick], height=320, key=f"sql-{pick}")
    if st.button("Run query", type="primary", icon=":material/play_arrow:"):
        try:
            res = execute_readonly_query(sql, max_rows=1000)
            df = pd.DataFrame(res.rows, columns=res.columns)
            st.caption(f"{res.row_count:,} rows" + (" (cut at the limit)" if res.truncated else ""))
            st.dataframe(df, hide_index=True, width="stretch")
            st.download_button("Download CSV", df.to_csv(index=False), "query.csv", "text/csv", icon=":material/download:")
        except SQLValidationError as exc:
            st.error(f"This query is not allowed: {exc}")
        except Exception as exc:
            st.error(f"The query failed: {exc}")


# --- governance -----------------------------------------------------------------

def quality() -> None:
    report = json.loads(QUALITY_REPORT_PATH.read_text(encoding="utf-8"))
    checks = pd.DataFrame(report["checks"])
    blocks = checks.severity == "error"
    known = ~blocks & (checks.violations > 0)
    rec, problem = None, ""
    try:
        from retail.reconcile import reconcile

        rec = pd.DataFrame(reconcile())
    except Exception as exc:  # e.g. promotions skipped on a small machine
        problem = str(exc)
    ui.heading("Can you trust these numbers?",
               f"{report['passed']} of {report['total']} data checks pass"
               + (f", and {int(rec.match.sum())} of {len(rec)} Power BI values match the same figures recomputed in SQL."
                  if rec is not None else "."))

    ui.section("Data checks", f"{int(blocks.sum())} of them stop the build if they fail. {int(known.sum())} flag known quirks in "
                              "the source data, which are documented and kept.")
    checks["result"] = [("Known quirk" if k else "Pass") if p else "Fail" for p, k in zip(checks.passed, known, strict=True)]
    checks["stops"] = blocks
    ui.table(checks.assign(known=known).sort_values("known", ascending=False, kind="stable"), {
        "result": "Result", "name": st.column_config.TextColumn("Check", width=275),
        "description": st.column_config.TextColumn("What it protects", width=315),
        "violations": st.column_config.NumberColumn("Rows", format="%,d", width="small"),
        "stops": st.column_config.CheckboxColumn("Stops build", width="small")}, height=420)

    ui.section("Power BI against SQL", "The report's values, read from the Power BI model, beside the same figures recomputed "
                                       "here from the warehouse.")
    if rec is None:
        st.info(f"The comparison could not run: {problem}")
        return
    ui.table(rec, {"check": st.column_config.TextColumn("Value", width="large"),
                   "dax": st.column_config.NumberColumn("Power BI", format="%,.4f"),
                   "sql": st.column_config.NumberColumn("SQL", format="%,.4f"),
                   "match": st.column_config.CheckboxColumn("Match")}, height=420)


ROUTES = {"sql": "SQL", "docs": "Documentation", "both": "SQL and documentation", "blocked": "Refused",
          "unsupported": "Not covered by the data", "none": "No question found"}


def audit_page() -> None:
    events = audit.read_recent(200)
    if not events:
        ui.heading("What has been asked?", "Nothing yet. Ask a question on the Ask the data page and it will be listed here.")
        return
    df = pd.DataFrame(events)
    errors = int(df.error.notna().sum())
    speed = int(df.latency_ms.median())
    if len(df) == 1:
        answer = f"One question so far, {'which ended in an error' if errors else f'answered in {speed} ms'}."
    else:
        answer = (f"The last {len(df)} questions had a median answer time of {speed} ms, and "
                  f"{errors or 'none'} ended in an error.")
    ui.heading("What has been asked?", answer)
    df["route"] = df.route.map(lambda r: ROUTES.get(r, r))
    ui.table(df, {c: heading for c, heading in {
        "ts": st.column_config.DatetimeColumn("Asked", format="D MMM YYYY, HH:mm"),
        "question": st.column_config.TextColumn("Question", width="large"), "route": "Answered from",
        "rows": st.column_config.NumberColumn("Rows", format="%,d"),
        "latency_ms": st.column_config.NumberColumn("Time", format="%d ms"),
        "error": "Error"}.items() if c in df and (c != "error" or errors)}, height=560)


# --- navigation -----------------------------------------------------------------

def page(render, title: str, url: str, icon: str, default: bool = False):
    return st.Page(render, title=title, url_path=url, icon=f":material/{icon}:", default=default)


navigation = st.navigation({
    "Analysis": [
        page(overview, "Overview", "overview", "storefront", default=True),
        page(customers, "Customers", "customers", "group"),
        page(campaigns, "Campaigns and coupons", "campaigns", "local_activity"),
        page(promotions, "Promotions and own brand", "promotions", "sell"),
    ],
    "Tools": [
        page(ask_page, "Ask the data", "ask", "forum"),
        page(sql_runner, "SQL runner", "sql", "terminal"),
    ],
    "Governance": [
        page(quality, "Data quality", "quality", "verified"),
        page(audit_page, "Audit log", "audit", "history"),
    ],
}, expanded=True)
st.logo(str(HERE / "assets" / "logo.svg"), size="large", icon_image=str(HERE / "assets" / "mark.svg"))
st.sidebar.html(f"""<div class="scope">1.46 million purchase lines from 2,469 loyalty households in 2017
(84.51° / dunnhumby). Fuel and gift cards are left out.<br><a href="{REPO}">Code and methods on GitHub</a></div>""")
navigation.run()
