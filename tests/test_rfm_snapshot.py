"""Monthly RFM snapshot and migration (R1-05), failure scenario F08.

F08  A December trip is added: every earlier monthly snapshot and migration
     month is unchanged, the new household appears only from December, and the
     incomplete months (January, February) stay unscored.

The dbt tests assert_household_snapshot_starts_at_first_trip and
assert_rfm_migration_balances run inside every build below, so each build also
checks "no household before its first trip" and "every month balances".
"""

from __future__ import annotations

from dbt_sandbox import TABLES, Sandbox, requires_dbt, requires_full_data

pytestmark = requires_dbt

NEW_HOUSEHOLD = 999_999_999
BEFORE_DECEMBER = "snapshot_date < DATE '2017-12-01'"


def test_f08_a_december_trip_leaves_earlier_months_unchanged(sandbox):
    run_f08(sandbox, full=False)


@requires_full_data
def test_f08_on_the_full_data(tmp_path):
    box = Sandbox(tmp_path)
    for name in TABLES:
        box.land(name, full=True)
    run_f08(box, full=True)
    print(f"dbt output: {box.log}")


def run_f08(sandbox: Sandbox, full: bool) -> None:
    first = sandbox.dbt("build")
    assert first.returncode == 0, first.stdout
    snapshot = sandbox.snapshot("fct_household_rfm_monthly")
    migration = sandbox.snapshot("mart_rfm_migration")
    december_rows = sandbox.scalar(
        "SELECT count(*) FROM fct_household_rfm_monthly WHERE snapshot_date = DATE '2017-12-31'")

    # Two new December trips (30 Dec, 13:00 store time, inside the reload window):
    # one by a household already shopping, one by a household never seen before.
    source = sandbox.source_sql("transactions", full=full)
    template = f"SELECT * FROM ({source}) ORDER BY transaction_timestamp DESC, basket_id, product_id LIMIT 1"
    existing = sandbox.source_scalar(f"SELECT household_id FROM ({template})")
    sandbox.land_sql("transactions", f"""
        SELECT * FROM ({source})
        UNION ALL
        SELECT * REPLACE (99999999901 AS basket_id, 53 AS week,
                          TIMESTAMP '2017-12-30 18:00:00' AS transaction_timestamp)
        FROM ({template})
        UNION ALL
        SELECT * REPLACE ({NEW_HOUSEHOLD} AS household_id, 99999999902 AS basket_id, 53 AS week,
                          TIMESTAMP '2017-12-30 18:05:00' AS transaction_timestamp)
        FROM ({template})
    """)

    second = sandbox.dbt("build")
    assert second.returncode == 0, second.stdout

    # Earlier months are untouched, in the snapshot and in the migration.
    assert sandbox.except_all("fct_household_rfm_monthly", snapshot, where=BEFORE_DECEMBER) == (0, 0)
    assert sandbox.except_all("mart_rfm_migration", migration, where=BEFORE_DECEMBER) == (0, 0)

    # The new household exists from its first trip only: one row, December.
    assert sandbox.scalar(f"""
        SELECT list(snapshot_date ORDER BY snapshot_date)::VARCHAR FROM fct_household_rfm_monthly
        WHERE household_id = '{NEW_HOUSEHOLD}'""") == "[2017-12-31]"
    assert sandbox.scalar(
        "SELECT count(*) FROM fct_household_rfm_monthly WHERE snapshot_date = DATE '2017-12-31'"
    ) == december_rows + 1
    assert sandbox.scalar(f"""
        SELECT window_trips FROM fct_household_rfm_monthly
        WHERE household_id = '{existing}' AND snapshot_date = DATE '2017-12-31'""") == sandbox.scalar(f"""
        SELECT window_trips FROM read_parquet('{snapshot.as_posix()}')
        WHERE household_id = '{existing}' AND snapshot_date = DATE '2017-12-31'""") + 1

    # Incomplete windows stay unscored.
    assert sandbox.scalar("""
        SELECT count(*) FROM fct_household_rfm_monthly
        WHERE snapshot_date < DATE '2017-03-01' AND (is_scored OR rfm_segment IS NOT NULL)""") == 0
    assert sandbox.scalar("""
        SELECT count(*) FROM fct_household_rfm_monthly
        WHERE snapshot_date >= DATE '2017-03-01' AND NOT is_scored""") == 0

    # The December migration counts the newcomer as an entrant.
    assert sandbox.scalar("""
        SELECT sum(households) FROM mart_rfm_migration
        WHERE snapshot_date = DATE '2017-12-31' AND from_segment = '0. First trip this month'""") >= 1
    print("F08: earlier months EXCEPT ALL (0, 0) in fct_household_rfm_monthly and mart_rfm_migration; "
          f"December rows {december_rows:,} -> {december_rows + 1:,}")
