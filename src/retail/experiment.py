"""Campaign experiment design: can a 10% holdout detect the smallest effect worth acting on? (R1-09)

The difference-in-differences comparison (src/retail/stats.py) fails its placebo
test for every campaign type: targeted households were already on a different
spending path from never-targeted ones, so the comparison group is not like for
like. A randomised holdout fixes that by drawing the comparison group from the
target lists themselves. This module sizes that test.

Design assumed
--------------
* Unit: household. Before the test period, 10% of households are drawn at random
  and removed from every campaign target list (a persistent holdout), so a
  held-out household is never contacted and carries nothing over from another
  campaign.
* Outcome: weekly merchandise spend in the campaign window.
* Estimator: exposed minus held-out spend, adjusted for each household's weekly
  spend in the 8 weeks before launch (ANCOVA, also called CUPED), with campaign
  fixed effects when campaigns are pooled; standard errors clustered by household.
* Test: two-sided, 5% significance, 80% power.

Inputs are the targeted households of fct_campaign_spend_panel: list size, the
spread of campaign-window spend and its correlation with pre-launch spend.
Campaigns whose window the end of the data cuts below 2 weeks are left out
(campaign 23 has 4 days, so its spread does not represent a full campaign).

Single campaign, closed form:

    MDE = (z_0.975 + z_0.80) * sd * sqrt(1 - rho^2) * sqrt(1/n_exposed + 1/n_held_out)

Pooled campaigns: a household sits on several lists, so the closed form would be
too optimistic. The standard error is taken from the randomisation itself:
the holdout is redrawn 1,000 times on the real panel with no effect added. The
power at the resulting MDE is then checked by adding that effect to the exposed
households' spend and counting how often the test rejects.

Minimum effect worth acting on: campaign costs are not in the data, so it cannot
be set from break-even, and no return on investment is claimed. The brief uses
the +$3.12 per household per week the published analysis showed for Type C
(reports/stats_results.json): the size of effect stakeholders have been shown.
The tables give the detectable effect for any other threshold.

Writes reports/experiment_power.json and docs/experiment_design.md.

    python -m retail.experiment
"""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
from scipy.stats import norm

from retail.config import PROJECT_ROOT, REPORTS_DIR
from retail.transform import connect

JSON_PATH = REPORTS_DIR / "experiment_power.json"
DOC_PATH = PROJECT_ROOT / "docs" / "experiment_design.md"
STATS_PATH = REPORTS_DIR / "stats_results.json"

ALPHA = 0.05
POWER = 0.80
HOLDOUT = 0.10
HOLDOUT_GRID = (0.10, 0.20, 0.30, 0.40, 0.50)
MIN_POST_WEEKS = 2.0
SIMULATIONS = 1000
SEED = 20261216


# --------------------------------------------------------------------------- closed form

def multiplier(alpha: float = ALPHA, power: float = POWER) -> float:
    """z_(1-alpha/2) + z_power: 2.80 at 5% significance and 80% power."""
    return float(norm.ppf(1 - alpha / 2) + norm.ppf(power))


def residual_sd(sd: float, rho: float) -> float:
    """Spread left after adjusting for pre-launch spend."""
    return sd * math.sqrt(1 - rho**2)


def mde(sd: float, rho: float, n: int, holdout: float = HOLDOUT,
        alpha: float = ALPHA, power: float = POWER) -> float:
    """Minimum detectable effect, in $ per household per week, for one campaign of n households."""
    return multiplier(alpha, power) * residual_sd(sd, rho) * math.sqrt(
        1 / ((1 - holdout) * n) + 1 / (holdout * n))


def households_needed(effect: float, sd: float, rho: float, holdout: float = HOLDOUT,
                      alpha: float = ALPHA, power: float = POWER) -> int:
    """Target-list size at which one campaign detects `effect`."""
    k = multiplier(alpha, power) * residual_sd(sd, rho) / effect
    return math.ceil(k**2 * (1 / (1 - holdout) + 1 / holdout))


# --------------------------------------------------------------------------- data

def load_panel(con) -> pd.DataFrame:
    """Targeted households, one row per campaign x household: pre and campaign-window spend."""
    return con.execute("""
        SELECT campaign_id, campaign_type, household_id,
               max(CASE WHEN period = 'pre' THEN weekly_spend END)  AS pre,
               max(CASE WHEN period = 'post' THEN weekly_spend END) AS post,
               max(CASE WHEN period = 'post' THEN weeks END)        AS post_weeks
        FROM fct_campaign_spend_panel
        WHERE treated = 1
        GROUP BY campaign_id, campaign_type, household_id
        ORDER BY campaign_id, household_id""").df()


def campaign_inputs(panel: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (cid, ctype), g in panel.groupby(["campaign_id", "campaign_type"]):
        sd, rho = float(g.post.std()), float(np.corrcoef(g.pre, g.post)[0, 1])
        rows.append({
            "campaign_id": int(cid), "campaign_type": ctype, "households": len(g),
            "post_weeks": round(float(g.post_weeks.iloc[0]), 2),
            "pre_mean": round(float(g.pre.mean()), 2),
            "post_sd": round(sd, 2), "rho": round(rho, 3),
            "mde_10pct": round(mde(sd, rho, len(g)), 2),
        })
    return pd.DataFrame(rows).sort_values("campaign_id", ignore_index=True)


# --------------------------------------------------------------------------- simulation

class Panel:
    """Arrays for fast re-estimation under many random holdouts."""

    def __init__(self, panel: pd.DataFrame):
        self.post = panel.post.to_numpy(float)
        self.pre = panel.pre.to_numpy(float)
        self.camp = pd.factorize(panel.campaign_id)[0]
        self.hh, households = pd.factorize(panel.household_id)
        self.n_households = len(households)
        self.counts = np.bincount(self.camp)

    def demean(self, x: np.ndarray) -> np.ndarray:
        return x - (np.bincount(self.camp, weights=x) / self.counts)[self.camp]


def estimate(p: Panel, y: np.ndarray, arm: np.ndarray) -> tuple[float, float]:
    """Exposed-vs-held-out effect, adjusted for pre-launch spend, campaign fixed effects.

    Fixed effects are removed by demeaning within campaign; the standard error is
    clustered by household (one household can be on several lists).
    """
    x = np.column_stack([p.demean(arm), p.demean(p.pre)])
    yd = p.demean(y)
    inv = np.linalg.inv(x.T @ x)
    beta = inv @ (x.T @ yd)
    scores = x * (yd - x @ beta)[:, None]
    by_household = np.column_stack(
        [np.bincount(p.hh, weights=scores[:, j], minlength=p.n_households) for j in range(2)])
    clusters = p.n_households
    cov = inv @ (by_household.T @ by_household) @ inv * clusters / (clusters - 1)
    return float(beta[0]), float(math.sqrt(cov[0, 0]))


def simulate(p: Panel, effect: float, holdout: float = HOLDOUT,
             sims: int = SIMULATIONS, seed: int = SEED) -> dict:
    """Redraw the holdout `sims` times; add `effect` to exposed spend; test at ALPHA."""
    rng = np.random.default_rng(seed)
    crit = norm.ppf(1 - ALPHA / 2)
    held_count = round(holdout * p.n_households)
    estimates, rejections = np.empty(sims), 0
    for i in range(sims):
        held = np.zeros(p.n_households, bool)
        held[rng.choice(p.n_households, held_count, replace=False)] = True
        arm = (~held[p.hh]).astype(float)
        est, se = estimate(p, p.post + effect * arm, arm)
        estimates[i] = est
        rejections += abs(est / se) > crit
    return {"mean_estimate": float(estimates.mean()), "sd_estimate": float(estimates.std(ddof=1)),
            "rejection_rate": rejections / sims}


def pooled(panel: pd.DataFrame, min_effect: float, sims: int = SIMULATIONS) -> dict:
    """MDE for pooling every campaign in `panel`, from the randomisation distribution."""
    p = Panel(panel)
    by_holdout = {}
    for h in HOLDOUT_GRID:
        null = simulate(p, 0.0, h, sims, SEED)
        by_holdout[h] = {"se": null["sd_estimate"], "mde": multiplier() * null["sd_estimate"],
                         "false_positive_rate": null["rejection_rate"]}
    base = by_holdout[HOLDOUT]
    at_mde = simulate(p, base["mde"], HOLDOUT, sims, SEED + 1)
    at_min = simulate(p, min_effect, HOLDOUT, sims, SEED + 2)
    enough = [h for h in HOLDOUT_GRID if by_holdout[h]["mde"] <= min_effect]
    return {
        "campaigns": int(panel.campaign_id.nunique()),
        "list_entries": len(panel),
        "households": int(panel.household_id.nunique()),
        "pre_mean": round(float(panel.pre.mean()), 2),
        "mde": round(base["mde"], 2),
        "mde_pct_of_pre_spend": round(100 * base["mde"] / float(panel.pre.mean()), 1),
        "false_positive_rate": round(base["false_positive_rate"], 3),
        "power_at_mde": round(at_mde["rejection_rate"], 3),
        "power_at_min_effect": round(at_min["rejection_rate"], 3),
        "detects_min_effect": base["mde"] <= min_effect,
        "smallest_holdout_that_detects": min(enough) if enough else None,
        # The standard error shrinks with the square root of the list entries, so this many
        # entries (same mix of households and campaigns) would bring the 10% MDE to min_effect.
        "list_entries_needed_10pct": math.ceil(len(panel) * (base["mde"] / min_effect) ** 2),
        "mde_by_holdout": {f"{h:.0%}": round(v["mde"], 2) for h, v in by_holdout.items()},
    }


def closed_form_check(panel: pd.DataFrame, sims: int = SIMULATIONS) -> dict:
    """On the largest list, simulated power at the closed-form MDE should be about 80%."""
    largest = panel.campaign_id.value_counts().idxmax()
    g = panel[panel.campaign_id == largest]
    sd, rho = float(g.post.std()), float(np.corrcoef(g.pre, g.post)[0, 1])
    effect = mde(sd, rho, len(g))
    p = Panel(g)
    return {"campaign_id": int(largest), "households": len(g),
            "closed_form_mde": round(effect, 2),
            "simulated_power": round(simulate(p, effect, HOLDOUT, sims, SEED + 3)["rejection_rate"], 3),
            "false_positive_rate": round(simulate(p, 0.0, HOLDOUT, sims, SEED + 4)["rejection_rate"], 3)}


# --------------------------------------------------------------------------- results

def minimum_effect() -> float:
    stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    return float(stats["campaign_did"]["Type C"]["did"]["effect_per_household_week"])


def run(con=None, sims: int = SIMULATIONS) -> dict:
    own = con is None
    con = con or connect(read_only=True)
    try:
        everything = load_panel(con)
    finally:
        if own:
            con.close()
    panel = everything[everything.post_weeks >= MIN_POST_WEEKS]
    excluded = sorted(set(everything.campaign_id) - set(panel.campaign_id))
    min_effect = minimum_effect()
    inputs = campaign_inputs(panel)

    typical = {}
    for ctype, g in inputs.groupby("campaign_type"):
        n, sd, rho = int(g.households.median()), float(g.post_sd.median()), float(g.rho.median())
        effect = mde(sd, rho, n)
        typical[ctype] = {
            "campaigns": len(g), "households": n, "post_sd": round(sd, 2), "rho": round(rho, 3),
            "residual_sd": round(residual_sd(sd, rho), 2), "pre_mean": round(float(g.pre_mean.median()), 2),
            "mde": round(effect, 2), "detects_min_effect": effect <= min_effect,
            "mde_by_holdout": {f"{h:.0%}": round(mde(sd, rho, n, h), 2) for h in HOLDOUT_GRID},
            "households_needed_10pct": households_needed(min_effect, sd, rho),
            "households_needed_50pct": households_needed(min_effect, sd, rho, 0.5),
        }

    scopes = {ctype: g for ctype, g in panel.groupby("campaign_type")}
    scopes["All types"] = panel
    return {
        "alpha": ALPHA, "power": POWER, "holdout": HOLDOUT, "multiplier": round(multiplier(), 4),
        "simulations": sims, "seed": SEED,
        "minimum_effect": min_effect,
        "minimum_effect_source": "reports/stats_results.json: campaign_did, Type C, did",
        "excluded_campaigns": [int(c) for c in excluded],
        "campaigns": inputs.to_dict(orient="records"),
        "typical_campaign": typical,
        "pooled": {name: pooled(g, min_effect, sims) for name, g in scopes.items()},
        "closed_form_check": closed_form_check(panel, sims),
    }


def _usd(x: float) -> str:
    return f"${x:,.2f}"


def _pct(h: float) -> str:
    return f"{h:.0%}"


def markdown(r: dict) -> str:
    me = r["minimum_effect"]
    allp = r["pooled"]["All types"]
    typ = r["typical_campaign"]
    chk = r["closed_form_check"]
    grid = list(allp["mde_by_holdout"])
    single = ", ".join(f"{_usd(v['mde'])} for a typical {t} campaign ({v['households']:,} households)"
                       for t, v in typ.items())
    verdict = "Yes" if allp["detects_min_effect"] else "No"
    smallest = allp["smallest_holdout_that_detects"]
    fpr = [v["false_positive_rate"] for v in r["pooled"].values()]
    lines = [
        "# Campaign experiment design: a randomised holdout",
        "",
        "_Generated by `src/retail/experiment.py` from `fct_campaign_spend_panel`; every number is in "
        "`reports/experiment_power.json` and is checked by `tests/test_experiment.py`._",
        "",
        "## Answer",
        "",
        f"**{verdict}: a 10% holdout cannot detect the minimum effect worth acting on "
        f"({_usd(me)} per household per week) at 5% significance and 80% power.**" if verdict == "No" else
        f"**Yes: a 10% holdout detects the minimum effect worth acting on ({_usd(me)} per household "
        "per week) at 5% significance and 80% power.**",
        "",
        f"- **One campaign:** the smallest detectable effect is {single}. Detecting {_usd(me)} on one "
        f"campaign with a 10% holdout needs about {typ['Type A']['households_needed_10pct']:,} targeted "
        "households for a Type A-like list, more than the "
        f"{allp['households']:,} households targeted across all {allp['campaigns']} campaigns.",
        f"- **All {allp['campaigns']} campaigns analysed together** with one persistent 10% holdout: "
        f"{_usd(allp['mde'])} per household per week ({allp['mde_pct_of_pre_spend']}% of pre-launch "
        f"spend). The chance of detecting a true {_usd(me)} effect is {allp['power_at_min_effect']:.0%}, "
        "not 80%.",
        (f"- **What would work:** the same pooled test with a {_pct(smallest)} holdout detects "
         f"{_usd(allp['mde_by_holdout'][_pct(smallest)])}, or a 10% holdout over about "
         f"{allp['list_entries_needed_10pct']:,} list entries, roughly "
         f"{allp['list_entries_needed_10pct'] / allp['list_entries']:.1f} times the "
         f"{allp['list_entries']:,} in the data." if smallest else
         "- **No holdout share up to 50% reaches it** in the pooled programme."),
        "",
        "## Why an experiment",
        "",
        "The difference-in-differences comparison against never-targeted households fails its placebo "
        "test for all three campaign types (`docs/methodology.md`, "
        "`docs/images/campaign_event_study.svg`): targeted households were already spending "
        "differently before launch, so no launch figure is a campaign effect. Randomly holding out "
        "households from the target lists makes the comparison group like the targeted group by "
        "design, so the difference after launch can be read as the campaign's effect.",
        "",
        "## Design",
        "",
        "| Element | Choice |",
        "|---|---|",
        "| Question | Does receiving a campaign change a targeted household's weekly merchandise spend? |",
        "| Unit | Household |",
        f"| Assignment | Before the test period, draw {_pct(r['holdout'])} of households at random and remove "
        "them from every target list for the whole period (a persistent holdout). A held-out household "
        "is never contacted, so nothing carries over from another campaign. |",
        "| Comparison | Targeted and contacted vs targeted and held out, within each campaign |",
        "| Primary outcome | Weekly merchandise spend in the campaign window (fuel and gift cards excluded) |",
        "| Estimator | Difference in means adjusted for each household's weekly spend in the 8 weeks "
        "before launch (ANCOVA / CUPED), campaign fixed effects, standard errors clustered by household |",
        f"| Test | Two-sided, {r['alpha']:.0%} significance, {r['power']:.0%} power; primary p-value from "
        "a randomisation test (redraw the holdout, see Checks) |",
        "| Hypotheses | H0: no difference in weekly spend; H1: a difference in either direction |",
        "| Decision rule | Act when the 95% interval excludes zero and the estimate is at least the "
        "minimum effect; report the estimate and interval either way |",
        "| Checks before reading results | Held-out share matches the plan (sample-ratio check, "
        "chi-square); no held-out household received a mailing; pre-launch spend balanced between arms |",
        "",
        "## Minimum effect worth acting on",
        "",
        f"{_usd(me)} per household per week: the launch figure the published analysis showed for "
        "Type C (`reports/stats_results.json`), the size of effect stakeholders have been shown. "
        "Campaign costs are not in the data, so the threshold cannot be set from break-even, and no "
        "return on investment is claimed. If the business sets a different threshold, the tables "
        "below give the detectable effect for each design.",
        "",
        "## Inputs from the data",
        "",
        "Targeted households in `fct_campaign_spend_panel`: their weekly spend in the campaign window "
        "(spread `sd`) and its correlation with the 8 weeks before launch (`rho`). Adjusting for "
        "pre-launch spend cuts the spread to sd x sqrt(1 - rho^2). "
        f"Campaign{'s' if len(r['excluded_campaigns']) > 1 else ''} "
        f"{', '.join(map(str, r['excluded_campaigns']))} "
        f"{'are' if len(r['excluded_campaigns']) > 1 else 'is'} left out: the end of the data cuts the "
        f"window below {MIN_POST_WEEKS:.0f} weeks, so its spread does not represent a full campaign.",
        "",
        "| Campaign | Type | Households | Window (weeks) | Pre-launch $/week | sd | rho | MDE, 10% holdout |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in r["campaigns"]:
        lines.append(f"| {c['campaign_id']} | {c['campaign_type']} | {c['households']:,} | "
                     f"{c['post_weeks']} | {_usd(c['pre_mean'])} | {c['post_sd']:.2f} | {c['rho']:.3f} | "
                     f"{_usd(c['mde_10pct'])} |")
    lines += [
        "",
        "## One campaign (closed form)",
        "",
        "MDE = (z_0.975 + z_0.80) x sd x sqrt(1 - rho^2) x sqrt(1/n_contacted + 1/n_held_out), with "
        f"z_0.975 + z_0.80 = {r['multiplier']:.2f}. A typical campaign uses each type's median list "
        "size, sd and rho.",
        "",
        "| Type | Campaigns | Households | sd | rho | Adjusted sd | "
        + " | ".join(f"MDE {g}" for g in grid) + f" | Households for {_usd(me)}, 10% | "
        f"Households for {_usd(me)}, 50% |",
        "|---|---|---|---|---|---|" + "---|" * len(grid) + "---|---|",
    ]
    for t, v in typ.items():
        lines.append(f"| {t} | {v['campaigns']} | {v['households']:,} | {v['post_sd']:.2f} | "
                     f"{v['rho']:.3f} | {v['residual_sd']:.2f} | "
                     + " | ".join(_usd(v["mde_by_holdout"][g]) for g in grid)
                     + f" | {v['households_needed_10pct']:,} | {v['households_needed_50pct']:,} |")
    lines += [
        "",
        "## Campaigns analysed together (simulation)",
        "",
        "A list entry is one household on one campaign's list. One household is on several lists, "
        "so the closed form would overstate precision. Instead the "
        f"holdout is redrawn {r['simulations']:,} times on the real panel with no effect added; the "
        "spread of the estimates is the standard error, and MDE = "
        f"{r['multiplier']:.2f} x that spread. The power at that MDE is then checked by adding the "
        "effect to contacted households' spend.",
        "",
        "| Scope | Campaigns | List entries | Households | " + " | ".join(f"MDE {g}" for g in grid)
        + f" | MDE as % of pre-launch spend (10%) | Power at {_usd(me)} (10%) | Power at the MDE (10%) |",
        "|---|---|---|---|" + "---|" * len(grid) + "---|---|---|",
    ]
    for name, v in r["pooled"].items():
        lines.append(f"| {name} | {v['campaigns']} | {v['list_entries']:,} | {v['households']:,} | "
                     + " | ".join(_usd(v["mde_by_holdout"][g]) for g in grid)
                     + f" | {v['mde_pct_of_pre_spend']}% | {v['power_at_min_effect']:.0%} | "
                     f"{v['power_at_mde']:.0%} |")
    lines += [
        "",
        f"Each simulated MDE carries about {100 / math.sqrt(2 * (r['simulations'] - 1)):.0f}% "
        f"simulation error ({r['simulations']:,} draws), so neighbouring holdout shares that differ by "
        "less than that are not distinguishable; with equal groups the MDE is "
        "lowest at 50%.",
        "",
        "## Checks",
        "",
        f"- **Closed form against simulation:** on the largest list (campaign {chk['campaign_id']}, "
        f"{chk['households']:,} households) the closed-form MDE is {_usd(chk['closed_form_mde'])}; "
        f"adding that effect and redrawing the holdout {r['simulations']:,} times, the test detects it "
        f"{chk['simulated_power']:.0%} of the time (target 80%).",
        f"- **False positives:** with no effect added, the clustered test rejects {min(fpr):.1%} to "
        f"{max(fpr):.1%} of the time across the pooled scopes, slightly above 5%, because the held-out "
        "group is small and spend is skewed. The MDEs above use the randomisation spread, not the "
        "clustered standard error, and the primary analysis should use a randomisation test "
        "(redraw the holdout many times and compare), whose false-positive rate is 5% by design.",
        "",
        "## Recommendation",
        "",
        (f"Run one persistent holdout across the whole campaign programme and analyse the campaigns "
         f"together. With 10% held out, plan on detecting {_usd(allp['mde'])} per household per week, "
         f"not {_usd(me)}. If {_usd(me)} is the smallest effect worth acting on, hold out "
         f"{_pct(smallest)} for one programme cycle (detects "
         f"{_usd(allp['mde_by_holdout'][_pct(smallest)])}), then return to a smaller holdout once the "
         "effect is known. Type C alone cannot reach it at any holdout share up to 50% "
         f"({_usd(r['pooled']['Type C']['mde_by_holdout']['50%'])} at 50%)."
         if smallest else
         "No holdout share up to 50% reaches the minimum effect; extend the test over more campaigns."),
        "",
        "## Limitations",
        "",
        "- The inputs come from past campaigns; future lists may differ in size and in how spend varies.",
        "- The effect is assumed to add the same dollar amount to each contacted household; a few "
        "heavy spenders can dominate the spread.",
        "- Campaign windows differ in length; longer windows average out weekly noise and lower the MDE.",
        "- Holding households out forgoes any effect on them during the test; campaign costs and "
        "margins are not in the data, so the cost of the test is not estimated.",
        "",
    ]
    return "\n".join(lines)


def write(results: dict | None = None) -> dict:
    results = results or run()
    JSON_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    DOC_PATH.write_text(markdown(results), encoding="utf-8")
    return results


def main() -> None:
    results = write()
    print(json.dumps({k: v for k, v in results.items() if k != "campaigns"}, indent=1))


if __name__ == "__main__":
    main()
