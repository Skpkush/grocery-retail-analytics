"""Replay safety (R1-03): failure scenarios F03 and F05, and full vs incremental parity.

F03  The same batch delivered twice, with two identical scans inside it: the
     second delivery adds 0 rows and both legitimate scans remain.
F05  A whole day (or promotion week) withdrawn in a replacement delivery: the
     next incremental run clears it, so the table matches a full rebuild.

Every comparison uses EXCEPT ALL in both directions, so duplicate rows count:
(0, 0) means the two tables hold exactly the same rows, the same number of times.
"""

from __future__ import annotations

import datetime as dt

from dbt_sandbox import BUSINESS_DATE_SQL, TABLES, Sandbox, requires_dbt, requires_full_data

pytestmark = requires_dbt


def _withdrawn_day(box: Sandbox) -> dt.date:
    """A trading day inside the reload window, preferring one with a later day after it."""
    return box.scalar("""
        WITH bounds AS (SELECT max(business_date) AS last_day FROM fct_sales)
        SELECT coalesce(
            (SELECT max(business_date) FROM fct_sales, bounds
             WHERE business_date < last_day AND business_date >= last_day - INTERVAL 3 DAY),
            (SELECT last_day FROM bounds))
    """)


def test_f03_same_batch_twice_keeps_identical_scans_and_adds_nothing(sandbox):
    source = sandbox.source_sql("transactions")
    products = sandbox.source_sql("products")
    # One known-product line from the latest trading day, scanned twice in the delivery.
    pick = f"""
        SELECT * FROM ({source})
        WHERE product_id IN (SELECT product_id FROM ({products}))
        ORDER BY transaction_timestamp DESC, basket_id, product_id
        LIMIT 1
    """
    sandbox.land_sql("transactions", f"SELECT * FROM ({source}) UNION ALL SELECT * FROM ({pick})")
    basket, product = sandbox.source_scalar(f"SELECT [basket_id::VARCHAR, product_id::VARCHAR] FROM ({pick})")
    line = f"basket_id = '{basket}' AND product_id = '{product}'"
    copies = sandbox.source_scalar(
        f"SELECT count(*) FROM read_parquet('{{landing}}/transactions.parquet') "
        f"WHERE basket_id::VARCHAR = '{basket}' AND product_id::VARCHAR = '{product}'")
    assert copies >= 2

    first = sandbox.dbt("build")
    assert first.returncode == 0, first.stdout
    rows_after_first = sandbox.scalar("SELECT count(*) FROM fct_sales")
    assert sandbox.scalar(f"SELECT count(*) FROM fct_sales WHERE {line}") == copies
    sales, promotions = sandbox.snapshot("fct_sales"), sandbox.snapshot("fct_promotions")

    # The same delivery again: an incremental run that must change nothing.
    second = sandbox.dbt("build")
    assert second.returncode == 0, second.stdout
    assert "incremental model main.fct_sales" in second.stdout
    assert sandbox.scalar("SELECT count(*) FROM fct_sales") == rows_after_first
    assert sandbox.scalar(f"SELECT count(*) FROM fct_sales WHERE {line}") == copies
    assert sandbox.except_all("fct_sales", sales) == (0, 0)
    assert sandbox.except_all("fct_promotions", promotions) == (0, 0)


def test_f05_a_day_withdrawn_from_a_replacement_is_cleared(sandbox):
    first = sandbox.dbt("build")
    assert first.returncode == 0, first.stdout
    day = _withdrawn_day(sandbox)
    assert sandbox.scalar(f"SELECT count(*) FROM fct_sales WHERE business_date = DATE '{day}'") > 0

    # The replacement delivery no longer contains that day at all.
    sandbox.land_sql("transactions", f"""
        SELECT * FROM ({sandbox.source_sql('transactions')})
        WHERE {BUSINESS_DATE_SQL} <> DATE '{day}'
    """)
    second = sandbox.dbt("build")
    assert second.returncode == 0, second.stdout
    assert "incremental model main.fct_sales" in second.stdout
    assert sandbox.scalar(f"SELECT count(*) FROM fct_sales WHERE business_date = DATE '{day}'") == 0

    rebuilt = sandbox.twin("full_refresh.duckdb")
    full = rebuilt.dbt("build", "--full-refresh")
    assert full.returncode == 0, full.stdout
    assert sandbox.except_all("fct_sales", rebuilt) == (0, 0)


def test_f05_a_promotion_week_withdrawn_from_a_replacement_is_cleared(sandbox):
    first = sandbox.dbt("build", "--select", "+fct_promotions")
    assert first.returncode == 0, first.stdout
    week = sandbox.scalar("SELECT max(week) FROM fct_promotions")

    sandbox.land_sql("promotions", f"SELECT * FROM ({sandbox.source_sql('promotions')}) WHERE week <> {week}")
    second = sandbox.dbt("build", "--select", "+fct_promotions")
    assert second.returncode == 0, second.stdout
    assert "incremental model main.fct_promotions" in second.stdout
    assert sandbox.scalar(f"SELECT count(*) FROM fct_promotions WHERE week = {week}") == 0

    rebuilt = sandbox.twin("full_refresh.duckdb")
    full = rebuilt.dbt("build", "--select", "+fct_promotions", "--full-refresh")
    assert full.returncode == 0, full.stdout
    assert sandbox.except_all("fct_promotions", rebuilt) == (0, 0)


@requires_full_data
def test_full_and_incremental_builds_match_on_the_full_data(tmp_path):
    """R1-03 acceptance on the full data: rerun, then a replacement, against full rebuilds."""
    box = Sandbox(tmp_path)
    for name in TABLES:
        box.land(name, full=True)
    select = ("--select", "+fct_sales +fct_promotions +quarantine_transactions",
              "--indirect-selection", "cautious")
    facts = ("fct_sales", "fct_promotions")

    assert box.dbt("build", *select).returncode == 0
    snapshots = {table: box.snapshot(table) for table in facts}

    # F03 on the full data: the same delivery twice changes nothing.
    rerun = box.dbt("build", *select)
    assert rerun.returncode == 0, rerun.stdout
    for table in facts:
        result = box.except_all(table, snapshots[table])
        print(f"F03 rerun, {table}: EXCEPT ALL both ways = {result}")
        assert result == (0, 0)

    # F05 on the full data: the latest trading day and promotion week are withdrawn.
    day = _withdrawn_day(box)
    week = box.scalar("SELECT max(week) FROM fct_promotions")
    box.land_sql("transactions", f"SELECT * FROM ({box.source_sql('transactions', full=True)}) "
                                 f"WHERE {BUSINESS_DATE_SQL} <> DATE '{day}'")
    box.land_sql("promotions", f"SELECT * FROM ({box.source_sql('promotions', full=True)}) WHERE week <> {week}")
    replaced = box.dbt("build", *select)
    assert replaced.returncode == 0, replaced.stdout
    assert box.scalar(f"SELECT count(*) FROM fct_sales WHERE business_date = DATE '{day}'") == 0
    assert box.scalar(f"SELECT count(*) FROM fct_promotions WHERE week = {week}") == 0

    rebuilt = box.twin("full_refresh.duckdb")
    assert rebuilt.dbt("build", *select, "--full-refresh").returncode == 0
    for table in facts:
        result = box.except_all(table, rebuilt)
        rows = box.scalar(f"SELECT count(*) FROM {table}")
        print(f"F05 replacement (day {day}, week {week}), {table}: {rows:,} rows; "
              f"incremental vs full rebuild EXCEPT ALL both ways = {result}")
        assert result == (0, 0)
    print(f"dbt output: {box.log}")
