"""Coupon sensitivity analysis (R1-06): the household-clustered bootstrap and shares."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from conftest import requires_warehouse

from retail import sensitivity
from retail.stats import wilson


def test_bootstrap_is_deterministic():
    k, n = np.array([1, 2, 3, 0, 5]), np.array([2, 4, 3, 1, 9])
    assert sensitivity.clustered_bootstrap_ci(k, n) == sensitivity.clustered_bootstrap_ci(k, n)


def test_bootstrap_collapses_when_every_household_has_the_same_rate():
    k, n = np.full(50, 2), np.full(50, 4)
    assert sensitivity.clustered_bootstrap_ci(k, n) == [50.0, 50.0]


def test_clustered_interval_is_wider_than_wilson_for_clustered_data():
    # 40 households, 10 redemptions each, all-or-nothing within a household: the
    # effective sample is 40 households, not 400 independent redemptions.
    k = np.array([10] * 20 + [0] * 20)
    n = np.full(40, 10)
    lo, hi = sensitivity.clustered_bootstrap_ci(k, n)
    w_lo, w_hi = wilson(200, 400)
    assert hi - lo > 1.5 * (w_hi - w_lo)


def test_share_counts_households_and_ignores_nulls():
    df = pd.DataFrame({
        "household_id": ["a", "a", "b", "c", "c"],
        "flag": [True, False, True, None, None],
    })
    s = sensitivity.share(df, "flag")
    assert (s.successes, s.redemptions, s.households, s.pct) == (2, 3, 2, 66.7)


@requires_warehouse
def test_report_reproduces_the_published_coupon_figure():
    from retail import sql_guard
    from retail.transform import connect

    # DuckDB allows one configuration per file per process: release the governed
    # read-only connection other tests may have opened, as the pipeline does.
    sql_guard.reset_connection()
    con = connect(read_only=True)
    try:
        result = sensitivity.coupon_sensitivity(sensitivity.load_coupons(con))
        published = con.execute(
            "SELECT count(*) FILTER (WHERE is_habitual), count(*) FROM mart_coupon_redemptions WHERE is_scored"
        ).fetchone()
        cohort = con.execute(
            "SELECT count(*) FROM mart_coupon_redemption_lookbacks WHERE in_common_cohort").fetchone()[0]
    finally:
        con.close()
    assert (result["published"]["successes"], result["published"]["redemptions"]) == published
    assert result["cohort"]["redemptions"] == cohort
    # Every window is measured on the same cohort.
    assert {result["by_window"][w]["any_product"]["redemptions"] for w in sensitivity.WINDOWS} == {cohort}
    # Nested windows can only add habitual redemptions.
    shares = [result["by_window"][w]["any_product"]["pct"] for w in sensitivity.WINDOWS]
    assert shares == sorted(shares)
    assert result["published"]["pct"] == pytest.approx(100 * published[0] / published[1], abs=0.05)


@requires_warehouse
def test_report_reproduces_the_published_promotion_figures():
    import json

    from retail import sql_guard
    from retail.config import REPORTS_DIR
    from retail.transform import connect

    sql_guard.reset_connection()
    con = connect(read_only=True)
    try:
        pairs = sensitivity.load_promotion_pairs(con)
    finally:
        con.close()
    if pairs.empty:
        pytest.skip("promotions were skipped in this warehouse")
    published = json.loads((REPORTS_DIR / "stats_results.json").read_text(encoding="utf-8"))["promotion_lift"]
    for state, label in sensitivity.PROMO_STATES.items():
        d = sensitivity.promotion_difference(pairs, state, 0)
        assert (d["pairs"], d["difference_pct"]) == (published[label]["pairs"], published[label]["lift_pct"])


def _pairs() -> pd.DataFrame:
    # Two products; product 1 in two stores. 51 weeks per pair.
    rows = [
        # product, store, dm_w, dm_s, d_w, d_s, m_w, m_s, b0_w, b0_s, b1_w, b1_s, b2_w, b2_s, b4_w, b4_s
        (1, 10, 1, 30.0, 1, 20.0, 1, 20.0, 48, 480.0, 46, 470.0, 45, 465.0, 44, 460.0),
        (1, 11, 1, 40.0, 0, 0.0, 2, 60.0, 48, 960.0, 46, 900.0, 45, 880.0, 44, 870.0),
        (2, 10, 2, 50.0, 1, 10.0, 1, 10.0, 47, 235.0, 45, 220.0, 44, 215.0, 43, 210.0),
    ]
    cols = ["product_id", "store_id"]
    for st in ("display_mailer", "display_only", "mailer_only"):
        cols += [f"{st}_weeks", f"{st}_sales"]
    for k in sensitivity.POST_WEEKS:
        cols += [f"baseline_post{k}_weeks", f"baseline_post{k}_sales"]
    return pd.DataFrame(rows, columns=cols)


def test_promotion_difference_matches_the_published_formula():
    pairs = _pairs()
    d = sensitivity.promotion_difference(pairs, "display_mailer", 0)
    promoted = 30 / 1 + 40 / 1 + 50 / 2
    baseline = 480 / 48 + 960 / 48 + 235 / 47
    assert d["pairs"] == 3 and d["products"] == 2
    assert d["difference_pct"] == round(100 * (promoted / baseline - 1), 1)


def test_common_pairs_need_every_promotion_type():
    r = sensitivity.promotion_sensitivity(_pairs())
    assert r["common"]["pairs"] == 2  # store 11 never had a display-only week
    assert r["overlap"]["display_only"]["published_pairs"] == 2
    assert r["overlap"]["display_mailer"]["pairs_covered_pct"] == 66.7
