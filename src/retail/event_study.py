"""Campaign event study: the DiD comparison week by week around launch (R1-08).

For each campaign type and each week k from 16 weeks before launch to 8 full
weeks after it, the estimate is how much targeted households' weekly spend in
week k moved against never-targeted households, relative to the 8-week
pre-launch window. It is the published difference-in-differences model
(src/retail/stats.py) with week k in place of the campaign window:

    weekly_spend ~ treated * post + C(campaign_id)    (post = week k, else the pre window)

OLS with household-clustered standard errors, on the households and campaigns of
fct_campaign_spend_panel (weeks from fct_campaign_event_weeks). With the 8
placebo weeks as "post", the model gives exactly the published placebo estimate
with the sign reversed, which tests/test_event_study.py checks.

Robustness: the published model lets each campaign have its own spending level
but one shared change over time. Allowing each campaign its own change
(household change in spend ~ treated + C(campaign_id)) is also reported, for the
launch and placebo windows.

Writes reports/event_study.json and docs/images/campaign_event_study.svg.

    python -m retail.event_study
"""

from __future__ import annotations

import json
from html import escape

import pandas as pd
import statsmodels.formula.api as smf

from retail.config import PROJECT_ROOT, REPORTS_DIR
from retail.transform import connect

JSON_PATH = REPORTS_DIR / "event_study.json"
SVG_PATH = PROJECT_ROOT / "docs" / "images" / "campaign_event_study.svg"
STATS_PATH = REPORTS_DIR / "stats_results.json"


def load_event_weeks(con) -> pd.DataFrame:
    return con.execute(
        "SELECT campaign_id, campaign_type, household_id, treated, event_week, period, weekly_spend "
        "FROM fct_campaign_event_weeks ORDER BY campaign_id, household_id, event_week").df()


def _did(rows: pd.DataFrame) -> tuple[float, float, float]:
    """treated:post from the published DiD specification, household-clustered."""
    model = smf.ols("weekly_spend ~ treated * post + C(campaign_id)", data=rows).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(rows.household_id)[0]})
    lo, hi = model.conf_int().loc["treated:post"]
    return float(model.params["treated:post"]), float(lo), float(hi)


def _campaign_trends(changes: pd.DataFrame) -> dict:
    """Robustness: each campaign its own change over time (household change ~ treated + campaign)."""
    model = smf.ols("change ~ treated + C(campaign_id)", data=changes).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(changes.household_id)[0]})
    lo, hi = model.conf_int().loc["treated"]
    return {"estimate": round(float(model.params["treated"]), 2), "ci95": [round(float(lo), 2), round(float(hi), 2)]}


def _window(weeks: pd.DataFrame, keep) -> pd.DataFrame:
    return (weeks[keep].groupby(["campaign_id", "campaign_type", "household_id", "treated"], as_index=False)
            .weekly_spend.mean())


def event_study(weeks: pd.DataFrame, panel: pd.DataFrame | None = None) -> dict:
    pre = _window(weeks, weeks.period == "pre").assign(post=0)
    out = {}
    for ctype, g in weeks.groupby("campaign_type", sort=True):
        base = pre[pre.campaign_type == ctype]
        points = []
        for k, wk in g.groupby("event_week", sort=True):
            rows = pd.concat([base[base.campaign_id.isin(wk.campaign_id.unique())],
                              wk.assign(post=1)[base.columns]], ignore_index=True)
            est, lo, hi = _did(rows)
            points.append({
                "event_week": int(k),
                "period": wk.period.iloc[0],
                "estimate": round(est, 2),
                "ci95": [round(lo, 2), round(hi, 2)],
                "campaigns": int(wk.campaign_id.nunique()),
                "treated_households": int(wk[wk.treated == 1].household_id.nunique()),
                "control_households": int(wk[wk.treated == 0].household_id.nunique()),
            })
        placebo = _window(g, g.period == "placebo_pre").assign(post=1)
        est, lo, hi = _did(pd.concat([base, placebo], ignore_index=True))
        result = {
            "points": points,
            # The 8 placebo weeks against the pre window. The published placebo test is
            # the same comparison the other way round, so it is this estimate negated.
            "placebo_window_vs_pre": {"estimate": round(est, 2), "ci95": [round(lo, 2), round(hi, 2)]},
        }
        if panel is not None:
            wide = (panel[panel.campaign_type == ctype]
                    .pivot_table(index=["campaign_id", "household_id", "treated"], columns="period",
                                 values="weekly_spend").reset_index())
            result["campaign_specific_trends"] = {
                "launch": _campaign_trends(wide.assign(change=wide["post"] - wide["pre"])),
                "placebo": _campaign_trends(wide.assign(change=wide["pre"] - wide["placebo_pre"])),
            }
        out[ctype] = result
    return out


# --- chart -----------------------------------------------------------------

W, H = 1000, 420
PANEL_W, GAP, TOP, BOTTOM, LEFT = 280, 45, 80, 270, 45
RED = "#b91c1c"
TEAL, AMBER, SLATE, GREY = "#0f766e", "#b45309", "#334155", "#cbd5e1"


def svg(results: dict, stats: dict) -> str:
    types = list(results)
    all_vals = [v for r in results.values() for p in r["points"] for v in p["ci95"]]
    y_min, y_max = min(all_vals + [0]) - 1, max(all_vals + [0]) + 1
    weeks = [p["event_week"] for r in results.values() for p in r["points"]]
    x_min, x_max = min(weeks) - 0.5, max(weeks) + 0.5
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        'font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="11" fill="#1e293b">',
        f'<rect width="{W}" height="{H}" fill="white"/>',
        '<text x="16" y="22" font-size="14" font-weight="600">Targeted minus never-targeted households: '
        'change in weekly spend ($) against the 8 weeks before launch</text>',
        '<text x="16" y="40" fill="#475569">Each point is one week (95% CI, households clustered). Shaded: '
        'placebo window, 16 to 9 weeks before launch. Dotted line: launch.</text>',
    ]
    for i, ctype in enumerate(types):
        x0 = LEFT + i * (PANEL_W + GAP)

        def sx(k, x0=x0):
            return x0 + (k - x_min) / (x_max - x_min) * PANEL_W

        def sy(v):
            return BOTTOM - (v - y_min) / (y_max - y_min) * (BOTTOM - TOP)

        r = results[ctype]
        did, plc = stats[ctype]["did"], stats[ctype]["placebo"]
        parts += [
            f'<rect x="{sx(-16.5):.1f}" y="{TOP}" width="{sx(-8.5) - sx(-16.5):.1f}" height="{BOTTOM - TOP}" '
            'fill="#fef3c7"/>',
            f'<line x1="{x0}" x2="{x0 + PANEL_W}" y1="{sy(0):.1f}" y2="{sy(0):.1f}" stroke="{SLATE}"/>',
            f'<line x1="{sx(-0.5):.1f}" x2="{sx(-0.5):.1f}" y1="{TOP}" y2="{BOTTOM}" stroke="{SLATE}" '
            'stroke-dasharray="3,3"/>',
            f'<text x="{x0}" y="{TOP - 12}" font-size="13" font-weight="600">{escape(ctype)} '
            f'({did["campaigns"]} campaigns, {did["treated_households"]:,} targeted households)</text>',
        ]
        for v in range(int(y_min) + 1, int(y_max) + 1):
            if v % 5 == 0:
                parts.append(f'<text x="{x0 - 6}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="#64748b">{v}</text>')
                parts.append(f'<line x1="{x0}" x2="{x0 + PANEL_W}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" '
                             f'stroke="{GREY}" stroke-width="0.5"/>')
        for k in (-16, -8, 0, 7):
            parts.append(f'<text x="{sx(k):.1f}" y="{BOTTOM + 14}" text-anchor="middle" fill="#64748b">{k}</text>')
        line = []
        for p in r["points"]:
            colour = TEAL if p["event_week"] >= 0 else AMBER
            parts.append(f'<line x1="{sx(p["event_week"]):.1f}" x2="{sx(p["event_week"]):.1f}" '
                         f'y1="{sy(p["ci95"][0]):.1f}" y2="{sy(p["ci95"][1]):.1f}" stroke="{colour}" '
                         'stroke-opacity="0.5"/>')
            parts.append(f'<circle cx="{sx(p["event_week"]):.1f}" cy="{sy(p["estimate"]):.1f}" r="2.8" '
                         f'fill="{colour}"/>')
            line.append(f'{sx(p["event_week"]):.1f},{sy(p["estimate"]):.1f}')
        parts.append(f'<polyline points="{" ".join(line)}" fill="none" stroke="{SLATE}" stroke-width="0.8"/>')
        def money(v):
            return f"{'+' if v >= 0 else '-'}${abs(v):.2f}"

        parts += [
            f'<text x="{x0}" y="{BOTTOM + 34}" fill="{AMBER}" font-weight="600">Before launch (placebo test): '
            f'{money(plc["effect_per_household_week"])}/week</text>',
            f'<text x="{x0}" y="{BOTTOM + 48}" fill="{AMBER}">95% CI {money(plc["ci95"][0])} to '
            f'{money(plc["ci95"][1])}, p = {plc["p_value"]:.2g}</text>',
            f'<text x="{x0}" y="{BOTTOM + 68}" fill="{TEAL}" font-weight="600">At launch (DiD): '
            f'{money(did["effect_per_household_week"])}/week</text>',
            f'<text x="{x0}" y="{BOTTOM + 82}" fill="{TEAL}">95% CI {money(did["ci95"][0])} to '
            f'{money(did["ci95"][1])}, p = {did["p_value"]:.2g}</text>',
            f'<text x="{x0}" y="{BOTTOM + 104}" fill="{RED}" font-weight="600">'
            + ("Unsuitable for causal claims: placebo fails" if plc["p_value"] < 0.05
               else "Placebo passes") + '</text>',
        ]
    parts.append(f'<text x="{W - 16}" y="{H - 8}" text-anchor="end" fill="#64748b">x axis: weeks from launch. '
                 'Source: fct_campaign_event_weeks, reports/stats_results.json, reports/event_study.json</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def write() -> dict:
    from retail.stats import campaign_panel

    con = connect(read_only=True)
    try:
        weeks = load_event_weeks(con)
        panel = campaign_panel(con)
    finally:
        con.close()
    results = event_study(weeks, panel)
    stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))["campaign_did"]
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    SVG_PATH.parent.mkdir(parents=True, exist_ok=True)
    SVG_PATH.write_text(svg(results, stats), encoding="utf-8")
    return results


def main() -> None:
    for ctype, r in write().items():
        print(ctype, "placebo window vs pre:", r["placebo_window_vs_pre"],
              "campaign-specific trends:", r.get("campaign_specific_trends"))
        print("  ", [(p["event_week"], p["estimate"]) for p in r["points"]])
    print(f"Wrote {JSON_PATH} and {SVG_PATH}")


if __name__ == "__main__":
    main()
