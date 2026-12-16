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
