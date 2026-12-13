"""Empty-target recovery (R1-02, failure scenario F01) on disposable data.

Each test builds a disposable warehouse from the committed CI sample (see
dbt_sandbox.py). The real data/ folder and warehouse are never touched.

F01 as reproduced on 13 Dec 2026: a run with an empty promotions file built
fct_promotions with 0 rows; when real data arrived, the incremental filter
compared every week with max(week) of an empty table (NULL), selected nothing,
and dbt build still passed.
"""

from __future__ import annotations

from dbt_sandbox import TABLES, Sandbox, requires_dbt, requires_full_data

pytestmark = requires_dbt


def test_f01_promotions_recover_after_an_empty_build(sandbox):
    # Run 1: promotions skipped, as on the CI data pipeline. Legitimately empty.
    sandbox.land("promotions", empty=True)
    first = sandbox.dbt("build", "--select", "+fct_promotions", skip="promotions")
    assert first.returncode == 0, first.stdout
    assert sandbox.scalar("SELECT count(*) FROM fct_promotions") == 0

    # Run 2: real promotions arrive. The incremental run must load all of them.
    sandbox.land("promotions")
    second = sandbox.dbt("build", "--select", "+fct_promotions")
    assert second.returncode == 0, second.stdout

    expected_keys = sandbox.source_scalar(
        "SELECT count(*) FROM (SELECT DISTINCT product_id, store_id, week "
        "FROM read_parquet('{landing}/promotions.parquet'))")
    expected_listings = sandbox.source_scalar("SELECT count(*) FROM read_parquet('{landing}/promotions.parquet')")
    assert expected_keys > 0
    assert sandbox.scalar("SELECT count(*) FROM fct_promotions") == expected_keys
    assert sandbox.scalar("SELECT sum(source_rows) FROM fct_promotions") == expected_listings


def test_f01_sales_recover_after_an_empty_target(sandbox):
    # An empty required source now blocks dbt build instead of passing silently.
    sandbox.land("transactions", empty=True)
    blocked = sandbox.dbt("build")
    assert blocked.returncode != 0
    assert "assert_required_sources_not_empty" in blocked.stdout

    # Even if an empty fct_sales gets built (dbt run skips tests), the next
    # incremental run after real data arrives must recover every line.
    ran = sandbox.dbt("run", "--select", "+fct_sales +quarantine_transactions")
    assert ran.returncode == 0, ran.stdout
    assert sandbox.scalar("SELECT count(*) FROM fct_sales") == 0

    # The next scheduled run is a full `dbt build`: the dimensions are rebuilt,
    # while fct_sales already exists and so goes through its incremental path.
    sandbox.land("transactions")
    recovered = sandbox.dbt("build")
    assert recovered.returncode == 0, recovered.stdout
    assert "incremental model main.fct_sales" in recovered.stdout

    source_lines = sandbox.source_scalar("SELECT count(*) FROM read_parquet('{landing}/transactions.parquet')")
    fact = sandbox.scalar("SELECT count(*) FROM fct_sales")
    quarantine = sandbox.scalar("SELECT count(*) FROM quarantine_transactions")
    assert fact > 0
    assert fact + quarantine == source_lines


def test_f01_empty_promotions_without_a_skip_flag_block_the_build(sandbox):
    """An empty promotions file is only acceptable when the run said it skipped promotions."""
    sandbox.land("promotions", empty=True)
    result = sandbox.dbt("build", "--select", "+fct_promotions")
    assert result.returncode != 0
    assert "assert_required_sources_not_empty" in result.stdout


FULL_PROMOTION_KEYS = 20_927_744  # control total, verified on the full data on 13 Dec 2026


@requires_full_data
def test_f01_full_data_promotions_recover_to_the_control_total(tmp_path):
    """F01 acceptance test on the full data: empty build, then real data, gives every key."""
    box = Sandbox(tmp_path)
    for name in TABLES:
        box.land(name, full=True)
    box.land("promotions", empty=True)
    first = box.dbt("build", "--select", "+fct_promotions", skip="promotions")
    assert first.returncode == 0, first.stdout
    assert box.scalar("SELECT count(*) FROM fct_promotions") == 0

    box.land("promotions", full=True)
    second = box.dbt("build", "--select", "+fct_promotions")
    assert second.returncode == 0, second.stdout
    assert "incremental model main.fct_promotions" in second.stdout
    assert box.scalar("SELECT count(*) FROM fct_promotions") == FULL_PROMOTION_KEYS
    print(f"dbt output: {box.log}")
