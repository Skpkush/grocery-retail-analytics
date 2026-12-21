"""Release gating (R2-05, failure scenario F09) on disposable data.

F09: a run that fails after staging, or a test that fails, must leave the last
good release live, and the retry must not duplicate rows. Each test builds a
disposable warehouse from the committed CI sample (dbt_sandbox.py) and runs
`python -m retail.release` against it, as the schedule would.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import duckdb
from dbt_sandbox import Sandbox, requires_dbt

from retail.config import PROJECT_ROOT

pytestmark = requires_dbt

LIVE_TABLES = ("fct_sales", "dim_product", "mart_revenue_bridge", "mart_rfm_segments", "fct_promotions")


def release(box: Sandbox, *args: str) -> tuple[subprocess.CompletedProcess, dict]:
    env = {**os.environ,
           "RETAIL_LANDING_DIR": box.landing.as_posix(),
           "RETAIL_WAREHOUSE": box.warehouse.as_posix(),
           "RETAIL_SKIP_TABLES": "",
           "PYTHONPATH": str(PROJECT_ROOT / "src")}
    result = subprocess.run(
        [sys.executable, "-m", "retail.release", *args, "--",
         "--target-path", str(box.root / "target"), "--log-path", str(box.root / "logs")],
        cwd=PROJECT_ROOT, env=env, capture_output=True, text=True, check=False)
    with box.log.open("a", encoding="utf-8") as handle:
        handle.write(f"$ python -m retail.release {' '.join(args)}\n{result.stdout}{result.stderr}"
                     f"exit code {result.returncode}\n\n")
    return result, json.loads((box.root / "target" / "release.json").read_text(encoding="utf-8"))


def release_log(box: Sandbox) -> list[tuple]:
    con = duckdb.connect(str(box.warehouse), read_only=True)
    try:
        return con.execute("select status, tables_promoted, detail from main.release_log "
                           "order by logged_at").fetchall()
    finally:
        con.close()


def differing_rows(box: Sandbox, table: str, other: Sandbox) -> int:
    """Rows in one warehouse's table but not the other's, both ways (EXCEPT ALL).

    DOUBLE columns are compared at 6 decimal places: DuckDB adds doubles in
    parallel, so the last bit of a sum can differ between two builds of the same
    data (the same rule as the R2-01 parity check).
    """
    con = duckdb.connect(str(box.warehouse), read_only=True)
    try:
        con.execute(f"attach '{other.warehouse.as_posix()}' as other (read_only)")
        columns = ", ".join(f"round({name}, 6)" if kind == "DOUBLE" else name
                            for name, kind, *_ in con.execute(f"describe main.{table}").fetchall())
        ours, theirs = f"select {columns} from main.{table}", f"select {columns} from other.main.{table}"
        return sum(con.execute(f"select count(*) from ({a} except all {b})").fetchone()[0]
                   for a, b in ((ours, theirs), (theirs, ours)))
    finally:
        con.close()


def snapshot_live(box: Sandbox) -> dict:
    return {table: box.snapshot(table) for table in LIVE_TABLES}


def assert_live_unchanged(box: Sandbox, before: dict) -> None:
    for table, path in before.items():
        assert box.except_all(table, path) == (0, 0), table


def land_bad_products(box: Sandbox) -> None:
    """A bad delivery: every product listed twice, one copy moved to another department.

    If it reached the live schema, dim_product and the department splits would change.
    The unique test on stg_completejourney__products.product_id catches it.
    """
    sample = box.source_sql("products")
    box.land_sql("products", f"{sample} UNION ALL SELECT * REPLACE ('BAD DELIVERY' AS department) FROM ({sample})")


def land_moved_product(box: Sandbox) -> None:
    """A good delivery that changes the numbers: one product moves department. Passes every test."""
    sample = box.source_sql("products")
    box.land_sql("products", f"SELECT * REPLACE (CASE WHEN product_id = (SELECT min(product_id) "
                             f"FROM ({sample})) THEN 'MOVED' ELSE department END AS department) FROM ({sample})")


def moved(box: Sandbox, schema: str = "main") -> int:
    return box.scalar(f"select count(*) from {schema}.dim_product where department = 'MOVED'")


def test_f09_release_gating_end_to_end(sandbox):
    """Four releases in a row on one warehouse, as the schedule would run them."""
    # 1. A good release: built and tested in main_staging, then promoted to main.
    result, outcome = release(sandbox)
    assert result.returncode == 0 and outcome["status"] == "promoted", result.stdout[-4000:]
    con = duckdb.connect(str(sandbox.warehouse), read_only=True)
    try:
        live = dict(con.execute("select table_name, table_type from information_schema.tables "
                                "where table_schema = 'main'").fetchall())
        staged = dict(con.execute("select table_name, table_type from information_schema.tables "
                                  "where table_schema = 'main_staging'").fetchall())
        for table in LIVE_TABLES:
            assert live[table] == staged[table] == "BASE TABLE", table
            assert con.execute(f"select count(*) from (select * from main.{table} except all "
                               f"select * from main_staging.{table})").fetchone()[0] == 0, table
    finally:
        con.close()
    # Views read the sources directly; they stay build-time objects in staging.
    assert staged["stg_completejourney__transactions"] == "VIEW"
    assert "stg_completejourney__transactions" not in live
    [(status, tables, _)] = release_log(sandbox)
    assert status == "promoted" and tables == sum(kind == "BASE TABLE" for kind in staged.values())
    good = snapshot_live(sandbox)
    sales = sandbox.scalar("select count(*) from main.fct_sales")

    # 2. F09, a failed test: a bad products delivery. The unique test catches it in
    #    staging, dbt skips everything downstream, and nothing is promoted.
    land_bad_products(sandbox)
    result, outcome = release(sandbox)
    assert result.returncode == 1 and outcome["status"] == "blocked", outcome
    assert "unique_stg_completejourney__products_product_id" in outcome["failed_nodes"]
    assert outcome["skipped"] > 0
    assert sandbox.scalar("select count(*) from main_staging.stg_completejourney__products "
                          "where department = 'BAD DELIVERY'") > 0
    assert_live_unchanged(sandbox, good)

    # 3. F09, a run that fails after staging: a corrected delivery (one product moves
    #    department) passes every test, but the promotion stops after 5 of the tables.
    #    The transaction rolls back: the 5 replaced tables are the last good release again.
    land_moved_product(sandbox)
    result, outcome = release(sandbox, "--rehearse-fault-after", "5")
    assert result.returncode == 1 and outcome["status"] == "failed", outcome
    assert "release_fault_after" in outcome["detail"]
    assert moved(sandbox, "main_staging") == 1
    assert moved(sandbox) == 0
    assert_live_unchanged(sandbox, good)

    # 4. The retry is the same command. It promotes the corrected delivery, and adds
    #    no duplicates: the live schema equals a clean build from scratch on the same data.
    result, outcome = release(sandbox)
    assert result.returncode == 0 and outcome["status"] == "promoted", outcome
    assert moved(sandbox) == 1
    assert sandbox.scalar("select count(*) from main.fct_sales") == sales
    fresh = sandbox.twin("fresh.duckdb")
    assert fresh.dbt("build").returncode == 0
    for table in LIVE_TABLES:
        assert differing_rows(sandbox, table, fresh) == 0, table

    assert [s for s, _, _ in release_log(sandbox)] == ["promoted", "blocked", "failed", "promoted"]


def test_release_gating_is_off_for_a_plain_dbt_build(sandbox):
    """Without release_stage, dbt builds straight into the live schema as before (R1 behaviour)."""
    assert sandbox.dbt("run", "--select", "dim_date").returncode == 0
    assert sandbox.scalar("select count(*) from information_schema.tables "
                          "where table_schema = 'main_staging'") == 0
