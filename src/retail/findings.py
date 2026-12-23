"""Evidence-backed findings: claim, evidence, recommendation, caveat, confidence.

Every number is computed from the SQL library, reports/stats_results.json,
reports/sensitivity.json (coupon and promotion sensitivity) or
reports/event_study.json (campaign event study). No financial savings or ROI are
estimated: the data has no costs or margins, and campaign effects are not
identified (see finding 3).

Writes reports/findings.json (read by Power BI and the app) and reports/findings.md.

    python -m retail.findings
"""

from __future__ import annotations

import json

from retail.analytics import load_stats, run_analysis
from retail.config import REPORTS_DIR

JSON_PATH = REPORTS_DIR / "findings.json"
MD_PATH = REPORTS_DIR / "findings.md"
SENSITIVITY_PATH = REPORTS_DIR / "sensitivity.json"
EXPERIMENT_PATH = REPORTS_DIR / "experiment_power.json"
EVENT_STUDY_CHART = "docs/images/campaign_event_study.svg"


def _load(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def holdout_recommendation(exp: dict) -> str:
    """Campaign recommendation, sized by the power calculation (R1-09, src/retail/experiment.py)."""
    base = ("Hold out a random set of households from every campaign's target list, so future "
            "campaigns have a valid comparison group")
    allp = exp.get("pooled", {}).get("All types")
    if not allp:
        return base + " (power calculation in docs/experiment_design.md)."
    text = (f"{base}, and analyse the campaigns together. A 10% holdout across the "
            f"{allp['campaigns']} campaigns detects ${allp['mde']:.2f} per household per week at 5% "
            f"significance and 80% power, not the ${exp['minimum_effect']:.2f} Type C showed")
    smallest = allp.get("smallest_holdout_that_detects")
    if smallest:
        text += (f"; a {smallest:.0%} holdout detects "
                 f"${allp['mde_by_holdout'][f'{smallest:.0%}']:.2f}")
    return text + " (docs/experiment_design.md)."


def holdout_card(exp: dict) -> str:
    """Short campaign recommendation for the Power BI card (same numbers as holdout_recommendation)."""
    allp = exp.get("pooled", {}).get("All types")
    if not allp:
        return "Hold out a random set of households from every target list (docs/experiment_design.md)."
    text = ("Hold out a random set of households from every target list and analyse campaigns together: "
            f"a 10% holdout detects ${allp['mde']:.2f} per household per week")
    smallest = allp.get("smallest_holdout_that_detects")
    if smallest:
        text += f", a {smallest:.0%} holdout ${allp['mde_by_holdout'][f'{smallest:.0%}']:.2f}"
    return text + " (docs/experiment_design.md)."


def _money(v: float) -> str:
    return f"{'+' if v >= 0 else '-'}${abs(v):.2f}"


def _ci(ci: list[float], unit: str = "%") -> str:
    if unit == "$":
        return f"95% CI {_money(ci[0])} to {_money(ci[1])}"
    return f"95% CI {ci[0]:.1f}-{ci[1]:.1f}%"

# How much weight a finding can bear, stated in plain terms.
CONFIDENCE = {
    "descriptive": "High: a direct measurement of what happened",
    "association": "Moderate: an association, not proven cause and effect",
    "proxy": "Moderate: a proxy measure, not a direct test",
    "not_identified": "Cannot conclude: the data cannot isolate the effect",
}


def build() -> list[dict]:
    stats = load_stats()
    findings: list[dict] = []

    # 1. Customer value concentration (descriptive)
    conc = run_analysis("customer_concentration")
    rfm = run_analysis("rfm_segments").set_index("segment")
    champ, risk = rfm.loc["1. Champions"], rfm.loc["3. At risk"]
    total_hh = int(rfm.households.sum())
    findings.append({
        "id": "customer_value",
        "title": "A small group of households drives most of the sales",
        "evidence": (
            f"The top 10% of households generate {conc.sales_share_pct.iloc[0]:.1f}% of merchandise sales. "
            f"RFM 'Champions' ({int(champ.households)} households, "
            f"{100 * champ.households / total_hh:.0f}% of shoppers) generate {champ.sales_share_pct:.1f}%. "
            f"{int(risk.households)} 'At risk' households (frequent shoppers, no visit for about "
            f"{risk.avg_recency_days:.0f} days) still hold {risk.sales_share_pct:.1f}% of annual sales."),
        "recommendation": "Make retention the priority: protect Champions and run win-back offers for "
                          "At-risk households before they lapse.",
        "caveat": "One year of data from a loyalty panel. RFM describes past behaviour and does not "
                  "predict who will leave. Segment boundaries are quintiles, not business thresholds.",
        "confidence": CONFIDENCE["descriptive"],
        "sources": ["analyses/06_rfm_segments.sql", "analyses/07_customer_concentration.sql"],
    })

    sens = _load(SENSITIVITY_PATH)

    # 2. Coupons and existing buyers (proxy)
    c = sens.get("coupons", {})
    if c:
        pub, w56 = c["published"], c["by_window"]["56"]
        same, broad = w56["same_product"], c["by_breadth"].get("5. Over 200 products", {})
        cohort = c["cohort"]
        findings.append({
            "id": "coupon_habitual",
            "title": "Half of coupon redemptions follow a purchase of something the coupon covers; "
                     "for the redeemed product itself it is about a quarter",
            "evidence": (
                f"{pub['pct']:.1f}% of {pub['redemptions']:,} redemptions by {pub['households']:,} households, "
                "redeemed from 2017-02-26 (each with 56 days of history), "
                f"({_ci(pub['ci95_clustered'])}, households resampled) came from households that bought any "
                "product the coupon covers in the previous 56 days. Counting only the product actually "
                f"redeemed, it is {same['pct']:.1f}% ({_ci(same['ci95_clustered'])}; {same['redemptions']:,} "
                f"of the {cohort['redemptions']:,} redemptions from {cohort['first_redemption']} to "
                f"{cohort['last_redemption']} where that product can be identified). The broad definition "
                "is driven by broad coupons: for coupons covering more than 200 products, "
                f"{broad.get('any_product', {}).get('pct', float('nan')):.1f}% count as habitual under it, "
                f"against {broad.get('same_product', {}).get('pct', float('nan')):.1f}% for the redeemed "
                "product."),
            "recommendation": "Before excluding recent buyers from coupon mailings, define 'recent buyer' "
                              "by the product redeemed, not by everything the coupon covers, and test the "
                              "exclusion with a holdout.",
            "caveat": "A habitual redemption shows an earlier purchase, not that the coupon changed nothing: "
                      "it may still have raised quantity or brought the purchase forward. The redeemed "
                      "product is identified only through same-day coupon-discounted lines, and those "
                      "redemptions are not a random subset. The 28- and 84-day windows are in "
                      "reports/sensitivity.md.",
            "confidence": CONFIDENCE["proxy"],
            # Shorter text for the fixed-size Power BI card; same numbers.
            "card": {
                "evidence": f"{pub['pct']:.1f}% of {pub['redemptions']:,} redemptions "
                            f"({_ci(pub['ci95_clustered'])}, households resampled) followed a purchase of any "
                            "covered product in the previous 56 days; for the redeemed product itself, "
                            f"{same['pct']:.1f}% ({_ci(same['ci95_clustered'])}).",
                "recommendation": "Define 'recent buyer' by the product redeemed before excluding anyone from "
                                  "a coupon mailing, and test the exclusion with a holdout.",
                "caveat": "A proxy: an earlier purchase does not show that the coupon changed nothing.",
            },
            "sources": ["models/marts/analytics/mart_coupon_redemption_lookbacks.sql", "reports/sensitivity.md",
                        "reports/sensitivity.json"],
        })

    # 3. Campaign effect not identifiable (not identified)
    d = stats.get("campaign_did", {})
    if d:
        failed = [t for t, r in d.items() if r["placebo"]["p_value"] < 0.05]
        reach = run_analysis("campaign_reach").set_index("campaign_type")
        pos = max(d, key=lambda t: d[t]["did"]["effect_per_household_week"])
        best, plc = d[pos]["did"], d[pos]["placebo"]
        others = "; ".join(
            f"{t}: {_money(r['did']['effect_per_household_week'])} at launch ({_ci(r['did']['ci95'], '$')}), "
            f"{_money(r['placebo']['effect_per_household_week'])} before launch "
            f"({_ci(r['placebo']['ci95'], '$')})" for t, r in d.items() if t != pos)
        findings.append({
            "id": "campaign_effect",
            "title": f"Campaign effects cannot be measured with this data: {len(failed)} of {len(d)} campaign "
                     "types fail the pre-launch check",
            "evidence": (
                f"{pos} shows {_money(best['effect_per_household_week'])} per household per week at launch "
                f"({_ci(best['ci95'], '$')}) beside {_money(plc['effect_per_household_week'])} before launch "
                f"({_ci(plc['ci95'], '$')}), against the {best['control_households']} never-targeted "
                f"households ({sum(r['did']['campaigns'] for r in d.values())} campaigns launched in 2017 "
                "with 16 weeks of history): targeted households' spend was already moving differently before any campaign "
                f"ran, so the launch figure cannot be read as a campaign effect. {others}. Every type fails "
                "the placebo test, so all are unsuitable for causal claims. Redemption rates differ by type "
                f"(Type A {reach.loc['Type A', 'household_redemption_rate_pct']:.1f}%, Type B "
                f"{reach.loc['Type B', 'household_redemption_rate_pct']:.1f}%), but redemption is not the "
                "same as extra spend."),
            "recommendation": holdout_recommendation(_load(EXPERIMENT_PATH)),
            "caveat": "This does not say campaigns fail. It says targeting picks households whose spending "
                      "was already changing, so their effect cannot be separated from that trend. The "
                      "week-by-week chart shows the gap moving before launch.",
            "confidence": CONFIDENCE["not_identified"],
            "card": {
                "evidence": f"All {len(d)} campaign types fail the pre-launch (placebo) check against the "
                            f"{best['control_households']} never-targeted households. {pos}: "
                            f"{_money(best['effect_per_household_week'])} per household per week at launch "
                            f"({_ci(best['ci95'], '$')}) beside {_money(plc['effect_per_household_week'])} "
                            f"before launch ({_ci(plc['ci95'], '$')})." if len(failed) == len(d) else
                            f"{len(failed)} of {len(d)} campaign types fail the pre-launch (placebo) check.",
                "recommendation": holdout_card(_load(EXPERIMENT_PATH)),
                "caveat": "This does not say campaigns fail: targeting picks households whose spending was "
                          "already changing.",
            },
            "chart": EVENT_STUDY_CHART,
            "sources": ["src/retail/stats.py", "src/retail/event_study.py", "reports/stats_results.json",
                        "reports/event_study.json", "docs/methodology.md", "docs/experiment_design.md",
                        "reports/experiment_power.json"],
        })

    # 4. Promotions (observed association)
    pr = sens.get("promotions", {})
    if pr:
        pub = pr["published_population"]
        common = {k: v["0"] for k, v in pr["common_pairs"].items()}
        both, both_c = pub["display_mailer"], common["display_mailer"]
        findings.append({
            "id": "promotion_lift",
            "title": "Promoted weeks are associated with higher sales, most with a display and a mailer together",
            "evidence": (
                "Against the same product in the same store in unpromoted weeks, panel-household sales were "
                f"{both['difference_pct']:.1f}% higher in weeks with both a display and a mailer "
                f"({_ci(both['ci95_products_resampled'])}, {both['pairs']:,} product x store pairs), "
                f"{pub['display_only']['difference_pct']:.1f}% with a display only and "
                f"{pub['mailer_only']['difference_pct']:.1f}% with a mailer only. These compare different "
                f"pairs; on the {pr['common']['pairs']:,} pairs that had all three, the figures are "
                f"{both_c['difference_pct']:.1f}%, {common['display_only']['difference_pct']:.1f}% and "
                f"{common['mailer_only']['difference_pct']:.1f}%. Retail weeks 2-52 of 2017."),
            "recommendation": "Before giving mailer items an in-store display as a rule, test display + "
                              "mailer against mailer only in randomly chosen stores.",
            "caveat": "An observed association, not a causal effect: the retailer chooses what and when to "
                      "promote, and sales stay higher in the weeks around promotions too (no post-promotion "
                      "dip), which fits promotions timed to demand. Sales are the panel households' only.",
            "confidence": CONFIDENCE["association"],
            "card": {
                "evidence": "Against the same product and store in unpromoted weeks, sales were "
                            f"{both['difference_pct']:.1f}% higher with a display and a mailer "
                            f"({_ci(both['ci95_products_resampled'])}), "
                            f"{pub['display_only']['difference_pct']:.1f}% with a display only and "
                            f"{pub['mailer_only']['difference_pct']:.1f}% with a mailer only; "
                            f"{both_c['difference_pct']:.1f}%, {common['display_only']['difference_pct']:.1f}% "
                            f"and {common['mailer_only']['difference_pct']:.1f}% on the "
                            f"{pr['common']['pairs']:,} pairs that had all three.",
                "recommendation": "Before giving mailer items an in-store display as a rule, test display + "
                                  "mailer against mailer only in randomly chosen stores.",
                "caveat": "An observed association, not a causal effect: the retailer chooses what and when "
                          "to promote.",
            },
            "sources": ["analyses/11_promotion_lift.sql", "models/marts/analytics/mart_promotion_pairs.sql",
                        "reports/sensitivity.md", "reports/sensitivity.json"],
        })

    # 5. Basket affinity (descriptive)
    mb = run_analysis("market_basket").head(3)
    pairs = "; ".join(f"{r.category_a.title()} + {r.category_b.title()} (lift {r.lift:.1f})"
                      for r in mb.itertuples())
    findings.append({
        "id": "basket_affinity",
        "title": "Fresh-produce and meal-ingredient categories are bought together",
        "evidence": f"The strongest category pairs are {pairs}. Lift is how many times more often a pair "
                    "shares a basket than chance would predict.",
        "recommendation": "Place these categories near each other or bundle them in meal-solution "
                          "promotions, and track whether basket size rises.",
        "caveat": "This shows the categories are bought together, not that one causes the other. "
                  "Results are at category level, not for individual products.",
        "confidence": CONFIDENCE["descriptive"],
        "sources": ["models/marts/analytics/mart_basket_affinity.sql", "analyses/12_market_basket.sql"],
    })
    return findings


def write() -> list[dict]:
    findings = build()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(findings, indent=2), encoding="utf-8")
    lines = ["# Findings and recommendations", "",
             "_Generated by `python -m retail.findings`. Each finding states its evidence, the "
             "recommended action, the caveat and how much weight it can bear. No financial savings or "
             "ROI are claimed: the data has no costs and campaign effects are not identified._", ""]
    for i, f in enumerate(findings, 1):
        lines += [f"## {i}. {f['title']}", "", f"**Evidence.** {f['evidence']}", "",
                  f"**Recommendation.** {f['recommendation']}", "", f"**Caveat.** {f['caveat']}", "",
                  f"**Confidence.** {f['confidence']}", "",
                  *([f"![{f['title']}](../{f['chart']})", ""] if f.get("chart") else []),
                  "**Sources.** " + ", ".join(f"`{s}`" for s in f["sources"]), ""]
    MD_PATH.write_text("\n".join(lines), encoding="utf-8")
    return findings


def main() -> None:
    for f in write():
        print(f"- {f['title']}\n  {f['evidence']}\n")
    print(f"Wrote {JSON_PATH} and {MD_PATH}")


if __name__ == "__main__":
    main()
