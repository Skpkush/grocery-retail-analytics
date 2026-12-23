"""Experiment brief (R1-09): the power calculation is right, and the brief states what it found."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from conftest import requires_warehouse

from retail import experiment


def test_closed_form_matches_the_textbook_formula():
    # Equal groups, no pre-period adjustment: MDE = (z_0.975 + z_0.80) * sd * sqrt(4 / n).
    assert experiment.multiplier() == pytest.approx(1.959964 + 0.841621, abs=1e-5)
    assert experiment.mde(10.0, 0.0, 400, holdout=0.5) == pytest.approx(2.801585 * 10 * math.sqrt(4 / 400),
                                                                         rel=1e-5)
    # Adjusting for pre-launch spend shrinks the spread by sqrt(1 - rho^2).
    assert experiment.residual_sd(10.0, 0.8) == pytest.approx(6.0)
    # A 10% holdout needs (1/0.9 + 1/0.1) / 4 = 2.78 times the households of a 50/50 split.
    ratio = experiment.mde(10.0, 0.5, 1000, 0.10) / experiment.mde(10.0, 0.5, 1000, 0.50)
    assert ratio == pytest.approx(math.sqrt((1 / 0.9 + 1 / 0.1) / 4))


def test_households_needed_inverts_the_mde():
    n = experiment.households_needed(3.12, 41.5, 0.79)
    assert experiment.mde(41.5, 0.79, n) <= 3.12 < experiment.mde(41.5, 0.79, n - 1)


def _synthetic(households: int, campaigns: int, seed: int = 1) -> pd.DataFrame:
    """Households on several lists; campaign-window spend correlated 0.8 with pre-launch spend."""
    rng = np.random.default_rng(seed)
    rows = []
    for c in range(campaigns):
        members = rng.choice(households, size=households // 2, replace=False)
        pre = rng.normal(60, 40, len(members))
        post = 60 + 0.8 * (pre - 60) + rng.normal(0, 40 * 0.6, len(members))
        rows.append(pd.DataFrame({"campaign_id": c, "campaign_type": "T", "household_id": members,
                                  "pre": pre, "post": post, "post_weeks": 6.0}))
    return pd.concat(rows, ignore_index=True)


def test_estimator_recovers_an_added_effect_with_correct_power():
    one = _synthetic(4000, 1)
    effect = experiment.mde(40.0, 0.8, len(one))
    sim = experiment.simulate(experiment.Panel(one), effect, sims=400, seed=3)
    assert sim["mean_estimate"] == pytest.approx(effect, abs=0.15 * effect)
    assert 0.72 <= sim["rejection_rate"] <= 0.88
    null = experiment.simulate(experiment.Panel(one), 0.0, sims=400, seed=4)
    assert null["rejection_rate"] <= 0.09


def test_pooled_scope_reports_a_consistent_mde():
    panel = _synthetic(1500, 4)
    out = experiment.pooled(panel, min_effect=3.0, sims=200)
    assert out["campaigns"] == 4 and out["list_entries"] == len(panel)
    assert 0.70 <= out["power_at_mde"] <= 0.90
    # More held out, smaller detectable effect (up to 50%, allowing for simulation noise).
    assert out["mde_by_holdout"]["10%"] > out["mde_by_holdout"]["30%"]
    assert out["detects_min_effect"] == (out["mde"] <= 3.0)


@requires_warehouse
def test_closed_form_agrees_with_simulation_on_the_real_panel():
    from retail import sql_guard
    from retail.transform import connect

    sql_guard.reset_connection()
    con = connect(read_only=True)
    try:
        panel = experiment.load_panel(con)
    finally:
        con.close()
    panel = panel[panel.post_weeks >= experiment.MIN_POST_WEEKS]
    check = experiment.closed_form_check(panel, sims=400)
    assert 0.70 <= check["simulated_power"] <= 0.90


def test_committed_brief_matches_the_committed_results():
    results = json.loads(experiment.JSON_PATH.read_text(encoding="utf-8"))
    doc = experiment.DOC_PATH.read_text(encoding="utf-8")
    assert doc == experiment.markdown(results), "re-run python -m retail.experiment"
    stats = json.loads(experiment.STATS_PATH.read_text(encoding="utf-8"))
    assert results["minimum_effect"] == stats["campaign_did"]["Type C"]["did"]["effect_per_household_week"]
    assert (results["alpha"], results["power"], results["holdout"]) == (0.05, 0.80, 0.10)
    # The brief must answer the question in its first lines.
    answer = doc.split("## Answer", 1)[1].split("##", 1)[0]
    verdict = "Yes" if results["pooled"]["All types"]["detects_min_effect"] else "No"
    assert f"**{verdict}: a 10% holdout" in answer
    assert "5% significance and 80% power" in answer
