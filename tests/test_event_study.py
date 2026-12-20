"""Campaign event study (R1-08): it must agree with the published DiD and placebo."""

from __future__ import annotations

import json

import pytest
from conftest import promotions_loaded, requires_warehouse

from retail import event_study


@pytest.fixture(scope="module")
def results():
    from retail import sql_guard
    from retail.stats import campaign_panel
    from retail.transform import connect

    sql_guard.reset_connection()
    con = connect(read_only=True)
    try:
        weeks = event_study.load_event_weeks(con)
        panel = campaign_panel(con)
    finally:
        con.close()
    return event_study.event_study(weeks, panel), panel


@requires_warehouse
def test_placebo_window_reproduces_the_published_placebo(results):
    from retail.stats import campaign_did
    from retail.transform import connect

    res, _ = results
    con = connect(read_only=True)
    try:
        published = campaign_did(con)
    finally:
        con.close()
    for ctype, r in res.items():
        placebo = published[ctype]["placebo"]
        assert r["placebo_window_vs_pre"]["estimate"] == pytest.approx(-placebo["effect_per_household_week"], abs=0.006)
        lo, hi = placebo["ci95"]
        assert r["placebo_window_vs_pre"]["ci95"] == pytest.approx([-hi, -lo], abs=0.006)


@requires_warehouse
def test_event_weeks_cover_the_placebo_and_pre_windows(results):
    res, panel = results
    for ctype, r in res.items():
        weeks = {p["event_week"] for p in r["points"]}
        assert set(range(-16, 0)) <= weeks
        assert {p["campaigns"] for p in r["points"] if p["event_week"] < 0} == {
            panel[panel.campaign_type == ctype].campaign_id.nunique()}


def test_chart_flags_every_type_that_fails_its_placebo():
    stats = {t: {"did": {"effect_per_household_week": d, "ci95": [d - 1, d + 1], "p_value": 0.03,
                         "campaigns": 3, "treated_households": 100},
                 "placebo": {"effect_per_household_week": p, "ci95": [p - 1, p + 1], "p_value": pv}}
             for t, d, p, pv in (("Type A", -0.18, -2.75, 1e-9), ("Type C", 3.12, -5.26, 0.00015),
                                 ("Type X", 1.0, 0.1, 0.6))}
    points = {t: {"points": [{"event_week": k, "estimate": 0.0, "ci95": [-1.0, 1.0]} for k in range(-16, 8)]}
              for t in stats}
    svg = event_study.svg(points, stats)
    assert svg.count("Unsuitable for causal claims") == 2
    assert "+$3.12/week" in svg and "-$5.26/week" in svg


def test_committed_findings_state_the_type_c_comparison():
    from retail.config import REPORTS_DIR

    findings = {f["id"]: f for f in json.loads((REPORTS_DIR / "findings.json").read_text(encoding="utf-8"))}
    campaign = findings["campaign_effect"]
    assert "+$3.12" in campaign["evidence"] and "-$5.26" in campaign["evidence"]
    assert "all are unsuitable for causal claims" in campaign["evidence"]
    if promotions_loaded():
        assert "observed association" in findings["promotion_lift"]["caveat"].lower()
