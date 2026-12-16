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


def write() -> dict:
    con = connect(read_only=True)
    try:
        coupons = coupon_sensitivity(load_coupons(con))
    finally:
        con.close()
    results = {"coupons": coupons}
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
    ])
    MD_PATH.write_text(md, encoding="utf-8")
    return results


def main() -> None:
    write()
    print(MD_PATH.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
