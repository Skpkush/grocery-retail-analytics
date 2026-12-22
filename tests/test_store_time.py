"""Daylight saving and New Year timestamps: failure scenario F07.

F07  Business date and retail week match the source. Every build already checks
     that each sale falls in the retailer's own week
     (assert_derived_week_matches_source_week). These tests check the moments the
     data may not contain. The same check runs on Fabric with
     `python scripts/store_time_check.py --target fabric`.
"""

from __future__ import annotations

import sys

from dbt_sandbox import ensure_dbt_packages, requires_dbt

from retail.config import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import store_time_check as check  # noqa: E402

pytestmark = requires_dbt


def test_f07_duckdb_store_time_is_right_at_every_midnight_and_clock_change():
    ensure_dbt_packages()
    checked, wrong = check.wrong_answers(check.render("dev"), check.runner("dev"))
    assert checked > 2_500
    assert wrong == []


def test_f07_the_check_notices_a_fixed_offset():
    """Always 5 hours behind UTC: right in winter, one hour out for the whole of daylight saving."""
    _, wrong = check.wrong_answers("(cast(v.moment as timestamp) - interval 5 hour)", check.runner("dev"))
    assert any(line.startswith("2017-03-13 04:00:00 UTC: got 2017-03-12 23:00:00 / 2017-03-12") for line in wrong)
    assert not any(line.startswith(("2017-01", "2017-02", "2017-12", "2018-01")) for line in wrong)


def test_f07_a_sale_after_the_last_store_midnight_of_the_year_blocks_the_build(sandbox):
    """04:59:59 UTC on 1 Jan 2018 is still 31 Dec 2017 in the store; one second later is outside the calendar."""
    sales = sandbox.source_sql("transactions")
    last = f"SELECT * FROM ({sales}) ORDER BY transaction_timestamp DESC, basket_id, product_id LIMIT 1"
    week_53 = "'NEW YEAR' AS basket_id, 53 AS week"

    def land(moment: str) -> None:
        sandbox.land_sql("transactions", f"""
            SELECT * REPLACE (basket_id::VARCHAR AS basket_id) FROM ({sales}) UNION ALL
            SELECT * REPLACE ({week_53}, TIMESTAMP '{moment}' AS transaction_timestamp) FROM ({last})""")

    land("2018-01-01 04:59:59")
    result = sandbox.dbt("build")
    assert result.returncode == 0, result.stdout[-4000:]
    assert str(sandbox.scalar("SELECT business_date FROM fct_sales WHERE basket_id = 'NEW YEAR'")) == "2017-12-31"

    land("2018-01-01 05:00:00")
    result = sandbox.dbt("build")
    assert result.returncode != 0
    assert "relationships_fct_sales_business_date" in result.stdout
