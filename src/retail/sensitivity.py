"""Sensitivity analysis behind the coupon (and later promotion) claims.

Writes reports/sensitivity.md and reports/sensitivity.json from the warehouse.
Every number states its population, period, sample size and a 95% interval.

Coupons (R1-06): how often a redemption goes to a household that was already
buying, under two definitions and three look-back windows, all on one cohort
(redemptions with at least 84 days of history), with coupon breadth and a
household-clustered bootstrap. Rows come from mart_coupon_redemption_lookbacks.

Why clustered: 398 households made the 2,010 cohort redemptions and the ten
most active made 12% of them. A household's redemptions are not independent,
so the interval resamples households, not redemptions. The Wilson interval,
which treats every redemption as independent, is shown beside it for contrast.

Promotions (R1-07): sales of a product x store pair in promoted weeks against
its unpromoted weeks, by promotion type. The published figures compare each type
on a different set of pairs; here all three are also compared on the common
pairs that had every type, with baselines that leave out the weeks after a
promotion. Intervals resample products (a product appears in many stores).
These are observed associations, not causal effects. Rows come from
mart_promotion_pairs.

    python -m retail.sensitivity
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from retail.config import REPORTS_DIR
from retail.stats import wilson
from retail.transform import connect

MD_PATH = REPORTS_DIR / "sensitivity.md"
JSON_PATH = REPORTS_DIR / "sensitivity.json"
RESAMPLES = 2000
SEED = 20261216
WINDOWS = (28, 56, 84)
PUBLISHED_WINDOW = 56
DATA_START = pd.Timestamp("2017-01-01")  # dbt var data_start_date


@dataclass
class Share:
    """A proportion with its population and two 95% intervals (in percent)."""

    successes: int
    redemptions: int
    households: int
    pct: float
    ci95_clustered: list[float]
    ci95_wilson: list[float]

    def text(self) -> str:
        lo, hi = self.ci95_clustered
        return (f"{self.pct:.1f}% ({self.successes:,} of {self.redemptions:,} redemptions, "
                f"{self.households:,} households; 95% CI {lo:.1f}-{hi:.1f}%)")


def clustered_bootstrap_ci(successes: np.ndarray, trials: np.ndarray, resamples: int = RESAMPLES,
                           seed: int = SEED) -> list[float]:
    """Percentile 95% interval for sum(successes) / sum(trials), resampling clusters.

    One entry per cluster (household): its successes and trials. Each resample
    draws as many households as there are, with replacement.
    """
    n = len(trials)
    if n == 0 or trials.sum() == 0:
        return [math.nan, math.nan]
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n, size=(resamples, n))
    ratios = successes[draws].sum(axis=1) / trials[draws].sum(axis=1)
    lo, hi = np.percentile(ratios, [2.5, 97.5])
    return [round(100 * float(lo), 1), round(100 * float(hi), 1)]


def share(df: pd.DataFrame, flag: str) -> Share:
    """Share of rows where `flag` is true, ignoring rows where it is null."""
    rows = df[df[flag].notna()]
    per_household = (rows.assign(hit=rows[flag].astype(int))
                     .groupby("household_id", sort=True)
                     .agg(successes=("hit", "sum"), trials=("hit", "size")))
    k, n = int(per_household.successes.sum()), int(per_household.trials.sum())
    return Share(
        successes=k,
        redemptions=n,
        households=len(per_household),
        pct=round(100 * k / n, 1) if n else math.nan,
        ci95_clustered=clustered_bootstrap_ci(per_household.successes.to_numpy(),
                                              per_household.trials.to_numpy()),
        ci95_wilson=wilson(k, n),
    )


def load_coupons(con) -> pd.DataFrame:
    return con.execute(
        "SELECT * FROM mart_coupon_redemption_lookbacks ORDER BY redemption_id").df()


def coupon_sensitivity(df: pd.DataFrame) -> dict:
    df = df.assign(redemption_date=pd.to_datetime(df.redemption_date))
    cohort = df[df.in_common_cohort]
    # Redemptions with the published window of history (mart_coupon_redemptions.is_scored).
    published_rows = df[df.redemption_date >= DATA_START + pd.Timedelta(days=PUBLISHED_WINDOW)]
    out = {
        "cohort": {
            "redemptions": len(cohort),
            "households": int(cohort.household_id.nunique()),
            "first_redemption": str(cohort.redemption_date.min().date()),
            "last_redemption": str(cohort.redemption_date.max().date()),
            "matched_redemptions": int((cohort.product_match != "no match").sum()),
        },
        # The published figure: 56 days, any covered product, redemptions with 56 days of history.
        "published": asdict(share(published_rows, f"any_product_prior_{PUBLISHED_WINDOW}d")),
        "by_window": {},
        "by_breadth": {},
        "by_match": {},
        "by_campaign_type": {},
    }
    for w in WINDOWS:
        out["by_window"][w] = {
            "any_product": asdict(share(cohort, f"any_product_prior_{w}d")),
            "same_product": asdict(share(cohort, f"same_product_prior_{w}d")),
        }
    for band, g in cohort.groupby("breadth_band", sort=True):
        out["by_breadth"][band] = {
            "any_product": asdict(share(g, "any_product_prior_56d")),
            "same_product": asdict(share(g, "same_product_prior_56d")),
        }
    for match, g in cohort.groupby("product_match", sort=True):
        out["by_match"][match] = {"any_product": asdict(share(g, "any_product_prior_56d"))}
    for ctype, g in cohort.groupby("campaign_type", sort=True):
        out["by_campaign_type"][ctype] = {
            "any_product": asdict(share(g, "any_product_prior_56d")),
            "same_product": asdict(share(g, "same_product_prior_56d")),
        }
    return out


MIN_CELL = 30  # below this many redemptions a share is shown without an interval


def _ci(s: dict, key: str = "ci95_clustered") -> str:
    lo, hi = s[key]
    if s["redemptions"] < MIN_CELL:
        return f"too few (n < {MIN_CELL})"
    return "n/a" if math.isnan(lo) else f"{lo:.1f}-{hi:.1f}%"


def _row(label: str, s: dict) -> str:
    return (f"| {label} | {s['redemptions']:,} | {s['households']:,} | {s['successes']:,} | "
            f"{s['pct']:.1f}% | {_ci(s)} | {_ci(s, 'ci95_wilson')} |")


def _txt(s: dict) -> str:
    return Share(**s).text()


def coupon_markdown(r: dict) -> str:
    c = r["cohort"]
    period = f"{c['first_redemption']} to {c['last_redemption']}"
    head = ("| Population | Redemptions | Households | Habitual | Share | 95% CI (households resampled) "
            "| 95% CI (Wilson, independent) |\n|---|---:|---:|---:|---:|---:|---:|")
    w56 = r["by_window"][56]
    broad = r["by_breadth"].get("5. Over 200 products")
    lines = [
        "## Coupons: how often does a redemption go to a household already buying?",
        "",
        "A redemption is **habitual** when the household bought before, within a",
        "look-back window ending the day before it redeemed. Two definitions:",
        "",
        "- **Any covered product**: the household bought any product the coupon covers.",
        "  This is the published definition (56 days).",
        "- **Same product**: the household bought the product it redeemed the coupon on.",
        "  The redemption record does not name a product, so the redeemed product is a",
        "  covered product the household bought that day with a manufacturer coupon",
        "  discount. This identifies it for "
        f"{c['matched_redemptions']:,} of {c['redemptions']:,} cohort redemptions; the rest have no",
        "  same-product result.",
        "",
        f"**Common cohort.** Every window is compared on the same {c['redemptions']:,} redemptions by "
        f"{c['households']:,} households, redeemed {period}: those with at least 84 days of",
        "history inside the data. Intervals resample households (2,000 resamples, fixed",
        "seed), because one household's redemptions are not independent.",
        "",
        "### Published figure, for reference",
        "",
        head,
        _row("Any covered product, 56 days, redemptions from 2017-02-26 (published)", r["published"]),
        "",
        "### By look-back window and definition (common cohort)",
        "",
        head,
    ]
    for w in WINDOWS:
        lines.append(_row(f"Any covered product, {w} days", r["by_window"][w]["any_product"]))
    for w in WINDOWS:
        lines.append(_row(f"Same product, {w} days (identified product only)", r["by_window"][w]["same_product"]))
    lines += [
        "",
        "### By coupon breadth (common cohort, 56 days)",
        "",
        "Breadth is the number of distinct products a coupon covers. The broader the",
        "coupon, the more likely a household bought *something* it covers.",
        "",
        "| Coupon covers | Redemptions | Any covered product | 95% CI | Identified product | Same product | 95% CI |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for band, v in r["by_breadth"].items():
        a, s = v["any_product"], v["same_product"]
        same = f"{s['pct']:.1f}%" if s["redemptions"] else "n/a"
        lines.append(f"| {band[3:]} | {a['redemptions']:,} | {a['pct']:.1f}% | {_ci(a)} | "
                     f"{s['redemptions']:,} | {same} | {_ci(s) if s['redemptions'] else 'n/a'} |")
    lines += [
        "",
        "### Is the identified-product subset representative? (common cohort, 56 days, any covered product)",
        "",
        head,
    ]
    for match, v in r["by_match"].items():
        lines.append(_row(f"Product match: {match}", v["any_product"]))
    lines += [
        "",
        "### By campaign type (common cohort, 56 days)",
        "",
        "| Campaign type | Redemptions | Any covered product | 95% CI | Identified product | Same product | 95% CI |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for ctype, v in r["by_campaign_type"].items():
        a, s = v["any_product"], v["same_product"]
        lines.append(f"| {ctype} | {a['redemptions']:,} | {a['pct']:.1f}% | {_ci(a)} | "
                     f"{s['redemptions']:,} | {s['pct']:.1f}% | {_ci(s)} |")
    matched = r["by_match"]
    no_match = matched.get("no match", {}).get("any_product")
    lines += [
        "",
        "### Claims",
        "",
        f"Population: coupon redemptions by loyalty-card households, redeemed {period}, each with",
        "84 days of purchase history; intervals are 95%, households resampled.",
        "",
        f"1. Under the published definition (any covered product, 56 days), {_txt(w56['any_product'])} "
        "were habitual.",
        f"2. The share depends on the window: {_txt(r['by_window'][28]['any_product'])} at 28 days and "
        f"{_txt(r['by_window'][84]['any_product'])} at 84 days.",
        "3. Counting only the product actually redeemed, among redemptions where it can be identified, "
        f"{_txt(w56['same_product'])} were habitual at 56 days.",
    ]
    if broad:
        lines.append(
            "4. Most of the gap between the definitions sits in broad coupons: for coupons covering "
            "more than 200 products, "
            f"{_txt(broad['any_product'])} count as habitual under the any-product definition, against "
            f"{_txt(broad['same_product'])} under the same-product definition.")
    if no_match:
        lines.append(
            "5. The identified-product subset is not a random sample: redemptions with no identified "
            f"product were habitual under the any-product definition at {no_match['pct']:.1f}% "
            "(see the table above), so the same-product share describes that subset only.")
    lines += [
        "",
        "### What this does and does not show",
        "",
        "- A habitual redemption shows the household had bought before. It does not show the",
        "  coupon changed nothing: it could still have raised quantity or brought the purchase",
        "  forward. Incrementality needs a holdout (see docs/experiment_design.md, R1-09).",
        "- The same-product definition needs the redeemed product, which the data identifies",
        "  only through same-day coupon-discounted lines.",
        "- The published 56-day, any-product figure is kept in mart_coupon_redemptions and the",
        "  control totals; this report shows how much it moves when the definition changes.",
        "",
    ]
    return "\n".join(lines)


PROMO_STATES = {"display_mailer": "Display + mailer", "display_only": "Display only",
                "mailer_only": "Mailer only"}
POST_WEEKS = (0, 1, 2, 4)  # dbt var promotion_post_weeks
PROMO_RESAMPLES = 1000


def load_promotion_pairs(con) -> pd.DataFrame:
    return con.execute("SELECT * FROM mart_promotion_pairs ORDER BY product_id, store_id").df()


def product_bootstrap_ci(num: np.ndarray, den: np.ndarray, resamples: int = PROMO_RESAMPLES,
                         seed: int = SEED, chunk: int = 100) -> list[float]:
    """Percentile 95% interval for sum(num) / sum(den) - 1, in percent, resampling products."""
    n = len(num)
    rng = np.random.default_rng(seed)
    draws = []
    for start in range(0, resamples, chunk):
        idx = rng.integers(0, n, size=(min(chunk, resamples - start), n), dtype=np.int32)
        draws.append(num[idx].sum(axis=1) / den[idx].sum(axis=1) - 1)
    lo, hi = np.percentile(np.concatenate(draws), [2.5, 97.5])
    return [round(100 * float(lo), 1), round(100 * float(hi), 1)]


def promotion_difference(pairs: pd.DataFrame, state: str, post: int) -> dict:
    """Average weekly sales in `state` weeks against baseline weeks, summed over pairs.

    The same ratio as analyses/11_promotion_lift.sql: sum over pairs of the pair's
    average promoted-week sales, over the sum of its average baseline-week sales.
    """
    rows = pairs[(pairs[f"{state}_weeks"] > 0) & (pairs[f"baseline_post{post}_weeks"] > 0)]
    promoted = rows[f"{state}_sales"] / rows[f"{state}_weeks"]
    baseline = rows[f"baseline_post{post}_sales"] / rows[f"baseline_post{post}_weeks"]
    by_product = (pd.DataFrame({"product_id": rows.product_id, "p": promoted, "b": baseline})
                  .groupby("product_id", sort=True)[["p", "b"]].sum())
    return {
        "pairs": len(rows),
        "products": len(by_product),
        "stores": int(rows.store_id.nunique()),
        "promoted_weeks": int(rows[f"{state}_weeks"].sum()),
        "avg_promoted_weekly_sales": round(float(promoted.mean()), 2),
        "avg_baseline_weekly_sales": round(float(baseline.mean()), 2),
        "difference_pct": round(100 * (promoted.sum() / baseline.sum() - 1), 1),
        "ci95_products_resampled": product_bootstrap_ci(by_product.p.to_numpy(), by_product.b.to_numpy()),
    }


def promotion_sensitivity(pairs: pd.DataFrame) -> dict:
    has_all = pairs[[f"{s}_weeks" for s in PROMO_STATES]].gt(0).all(axis=1)
    common = pairs[has_all & (pairs[f"baseline_post{max(POST_WEEKS)}_weeks"] > 0)]
    out = {
        "pairs": len(pairs),
        "products": int(pairs.product_id.nunique()),
        "stores": int(pairs.store_id.nunique()),
        "pairs_with_all_three": int(has_all.sum()),
        "common": {"pairs": len(common), "products": int(common.product_id.nunique()),
                   "stores": int(common.store_id.nunique())},
        "overlap": {},
        "published_population": {},
        "common_pairs": {},
    }
    for state in PROMO_STATES:
        published = pairs[(pairs[f"{state}_weeks"] > 0) & (pairs.baseline_post0_weeks > 0)]
        in_common = published[published.set_index(["product_id", "store_id"]).index.isin(
            common.set_index(["product_id", "store_id"]).index)]
        out["overlap"][state] = {
            "published_pairs": len(published),
            "common_pairs": len(in_common),
            "pairs_covered_pct": round(100 * len(in_common) / len(published), 1),
            "promoted_weeks_covered_pct": round(
                100 * in_common[f"{state}_weeks"].sum() / published[f"{state}_weeks"].sum(), 1),
            "promoted_sales_covered_pct": round(
                100 * in_common[f"{state}_sales"].sum() / published[f"{state}_sales"].sum(), 1),
        }
        out["published_population"][state] = promotion_difference(pairs, state, 0)
        out["common_pairs"][state] = {post: promotion_difference(common, state, post) for post in POST_WEEKS}
    return out


def promotion_markdown(r: dict) -> str:
    c = r["common"]
    population = ("product x store pairs promoted in at least one of retail weeks 2-52 of 2017 and sold "
                  "at least once in them; sales are the 2,467 loyalty-card panel households' only")
    lines = [
        "## Promotions: sales in promoted weeks against the same pair's unpromoted weeks",
        "",
        "For each product x store pair, average weekly sales in weeks with a given promotion",
        "are compared with its average weekly sales in weeks with no promotion; the ratio is",
        "summed over pairs (`analyses/11_promotion_lift.sql`). A week with no sale counts as",
        "$0. **These are observed associations, not causal effects**: the retailer chooses",
        "what and when to promote, often items already in season or trending, and the panel",
        "households' purchases are only part of each store's sales.",
        "",
        f"Population: {population}: {r['pairs']:,} pairs ({r['products']:,} products, {r['stores']:,} stores).",
        "Intervals are 95%, resampling products (1,000 resamples, fixed seed), because a",
        "product's pairs across stores are not independent.",
        "",
        "### Overlap: the published figures compare different pairs",
        "",
        "Each published figure uses the pairs that had that promotion type. The common pairs",
        f"had all three types and baseline weeks under every variant below: {c['pairs']:,} pairs "
        f"({c['products']:,} products, {c['stores']:,} stores).",
        "",
        "| Promotion | Pairs in the published figure | Of which common pairs | Pairs covered | Promoted weeks covered | Promoted-week sales covered |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for state, label in PROMO_STATES.items():
        o = r["overlap"][state]
        lines.append(f"| {label} | {o['published_pairs']:,} | {o['common_pairs']:,} | {o['pairs_covered_pct']:.1f}% | "
                     f"{o['promoted_weeks_covered_pct']:.1f}% | {o['promoted_sales_covered_pct']:.1f}% |")
    lines += [
        "",
        "### Change from the published figures (every unpromoted week as baseline)",
        "",
        "| Promotion | Published: pairs | Published: difference | 95% CI | Common pairs: difference | 95% CI | Change |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for state, label in PROMO_STATES.items():
        pub, com = r["published_population"][state], r["common_pairs"][state][0]
        lo, hi = pub["ci95_products_resampled"]
        clo, chi = com["ci95_products_resampled"]
        lines.append(f"| {label} | {pub['pairs']:,} | +{pub['difference_pct']:.1f}% | {lo:.1f}-{hi:.1f}% | "
                     f"+{com['difference_pct']:.1f}% | {clo:.1f}-{chi:.1f}% | "
                     f"{com['difference_pct'] - pub['difference_pct']:+.1f} points |")
    lines += [
        "",
        "The published intervals in `reports/stats_results.json` resample pairs. Resampling",
        "products, as here, gives wider intervals and allows for a product's stores moving together.",
        "",
        "### Post-promotion sensitivity (common pairs)",
        "",
        "If shoppers stock up during a promotion, the weeks just after it dip, which lowers the",
        "baseline and inflates the comparison. Each column leaves out unpromoted weeks within k",
        "weeks after the pair's latest promotion.",
        "",
        "| Promotion | " + " | ".join(
            "Every unpromoted week" if k == 0 else f"Excluding {k} week{'s' if k > 1 else ''} after" for k in POST_WEEKS)
        + " |",
        "|---|" + "---:|" * len(POST_WEEKS),
    ]
    for state, label in PROMO_STATES.items():
        cells = []
        for k in POST_WEEKS:
            v = r["common_pairs"][state][k]
            lo, hi = v["ci95_products_resampled"]
            cells.append(f"+{v['difference_pct']:.1f}% ({lo:.1f}-{hi:.1f}%)")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    dm_pub = r["published_population"]["display_mailer"]
    dm = r["common_pairs"]["display_mailer"]
    k_max = max(POST_WEEKS)
    rises = all(r["common_pairs"][s][k_max]["difference_pct"] > r["common_pairs"][s][0]["difference_pct"]
                for s in PROMO_STATES)
    lines += ["", (
        "Leaving out the weeks after a promotion makes every difference larger, not smaller: those "
        "weeks sold more than other unpromoted weeks. There is no sign of a post-promotion dip "
        "inflating the published comparison; sales stay higher around promotions, which fits "
        "promotions being timed to periods of higher demand.") if rises else (
        "Leaving out the weeks after a promotion does not make every difference larger; see the "
        "table for each promotion type.")]

    def says(v: dict) -> str:
        lo, hi = v["ci95_products_resampled"]
        return (f"{v['difference_pct']:.1f}% higher (95% CI {lo:.1f}-{hi:.1f}%; {v['pairs']:,} pairs, "
                f"{v['products']:,} products)")

    lines += [
        "",
        "### Claims",
        "",
        f"Population: {population}. Period: retail weeks 2-52 of 2017. All are observed associations.",
        "",
        "1. In weeks with both an in-store display and a mailer, panel-household sales of a product in a store "
        f"were {says(dm_pub)} than in the same pair's unpromoted weeks. This is the published 224.8%, "
        "with products resampled.",
        "2. On the common pairs that had all three promotion types, the same comparison gives: "
        + "; ".join(f"{label.lower()} {says(r['common_pairs'][s][0])}" for s, label in PROMO_STATES.items())
        + ".",
        f"3. Leaving out the {k_max} weeks after each promotion from the baseline, display + mailer weeks were "
        f"{says(dm[k_max])} than baseline, against {dm[0]['difference_pct']:.1f}% with every unpromoted week.",
        "",
        "### What this does and does not show",
        "",
        "- It shows how much higher sales were when a product was promoted than when the same",
        "  product in the same store was not. It does not show what the promotion caused:",
        "  promotions are timed to demand, so part of the difference would have happened anyway.",
        "- A causal estimate needs a test with randomly chosen stores or weeks held out",
        "  (docs/experiment_design.md, R1-09).",
        "",
    ]
    return "\n".join(lines)


def write() -> dict:
    con = connect(read_only=True)
    try:
        coupons = coupon_sensitivity(load_coupons(con))
        pairs = load_promotion_pairs(con)
    finally:
        con.close()
    # Empty when promotions were skipped (RETAIL_SKIP_TABLES), as on the CI data pipeline.
    promotions = promotion_sensitivity(pairs) if len(pairs) else {}
    results = {"coupons": coupons, "promotions": promotions}
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    md = "\n".join([
        "# Sensitivity analysis",
        "",
        "Generated by `python -m retail.sensitivity` from the warehouse (full data,",
        "calendar year 2017). Every claim states its population, period, sample size and a",
        "95% interval. Numbers are also in `reports/sensitivity.json`.",
        "",
        coupon_markdown(coupons),
        promotion_markdown(promotions) if promotions else
        "## Promotions\n\nNot run: the promotions source was skipped (RETAIL_SKIP_TABLES).\n",
    ])
    MD_PATH.write_text(md, encoding="utf-8")
    return results


def main() -> None:
    write()
    print(MD_PATH.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
