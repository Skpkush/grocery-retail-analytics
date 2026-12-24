"""Backfill of old corrections: failure scenario F04 on disposable data.

F04  The source corrects something older than the reload window (3 days for
     fct_sales, the latest week for fct_promotions). An incremental run never
     reads those rows again, so it keeps the old ones. A full refresh must equal
     a clean rebuild. It is the default on Fabric, --full-refresh on DuckDB.
"""

from __future__ import annotations

import subprocess

import pytest
from dbt_sandbox import TABLES, Sandbox, requires_dbt, requires_full_data
from test_release import LIVE_TABLES, differing_rows, release, release_log

import retail.release as runner

pytestmark = requires_dbt


@pytest.mark.parametrize("arguments, full", [
    ([], False), (["--full-refresh"], True), (["--incremental"], False), (["--target", "dev"], False),
    (["--target", "fabric"], True), (["--target", "fabric", "--stage-only"], True),
    (["--target", "fabric", "--full-refresh"], True), (["--target", "fabric", "--incremental"], False)])
def test_f04_fabric_releases_rebuild_history_unless_told_not_to(monkeypatch, tmp_path, arguments, full):
    """Only the build gets the flag: dbt run-operation (promotion, log) does not know it."""
    calls = []
    monkeypatch.setattr(runner, "_dbt", lambda args, target, extra: (
        calls.append(args), subprocess.CompletedProcess(args, 0, "", ""))[1])
    monkeypatch.setattr(runner, "_results", lambda release, extra: None)
    monkeypatch.setattr("sys.argv", ["release", *arguments, "--", "--target-path", str(tmp_path)])
    with pytest.raises(SystemExit) as stopped:
        runner.main()
    assert stopped.value.code == 0
    assert [("--full-refresh" in call) for call in calls if call[0] == "build"] == [full]
    assert not any("--full-refresh" in call for call in calls if call[0] != "build")
    assert f'"full_refresh": {str(full).lower()}' in (tmp_path / "release.json").read_text(encoding="utf-8")


def test_full_refresh_and_incremental_cannot_be_combined(monkeypatch):
    monkeypatch.setattr("sys.argv", ["release", "--full-refresh", "--incremental"])
    with pytest.raises(SystemExit) as stopped:
        runner.main()
    assert stopped.value.code == 2


def _oldest_line(box: Sandbox, full: bool) -> str:
    """SQL condition matching one of the oldest sales lines: a known product, worth over $1."""
    sales, products = box.source_sql("transactions", full), box.source_sql("products", full)
    return f"""(transaction_timestamp, basket_id, product_id) IN (
        SELECT (transaction_timestamp, basket_id, product_id) FROM ({sales})
        WHERE sales_value > 1 AND product_id IN (SELECT product_id FROM ({products}))
        ORDER BY transaction_timestamp, basket_id, product_id LIMIT 1)"""


def land_old_correction(box: Sandbox, full: bool = False, extra_dollar: bool = False) -> None:
    """The oldest sale belongs to another product, and the first promotion week had other mailers.

    Row counts and dollar totals stay the same, so no reconciliation test can notice.
    With extra_dollar the sale's value changes too, which the reconciliation does notice.
    """
    sales, promotions = box.source_sql("transactions", full), box.source_sql("promotions", full)
    line = _oldest_line(box, full)
    value = f", CASE WHEN {line} THEN sales_value + 1 ELSE sales_value END AS sales_value" if extra_dollar else ""
    box.land_sql("transactions", f"""
        SELECT * REPLACE (CASE WHEN {line} THEN (SELECT max(product_id) FROM ({box.source_sql('products', full)}))
                               ELSE product_id END AS product_id{value})
        FROM ({sales})""")
    box.land_sql("promotions", f"""
        SELECT * REPLACE (CASE WHEN week = (SELECT min(week) FROM ({promotions})) THEN 'A'
                               ELSE mailer_location END AS mailer_location)
        FROM ({promotions})""")


def test_f04_an_old_correction_needs_the_backfill_and_the_backfill_equals_a_clean_rebuild(sandbox):
    result, outcome = release(sandbox)
    assert outcome["status"] == "promoted", result.stdout[-4000:]

    # 1. The gap. Totals still agree, so a normal release passes every test and publishes stale rows.
    land_old_correction(sandbox)
    clean = sandbox.twin("clean.duckdb")
    assert clean.dbt("run", "--select", "+fct_sales +fct_promotions").returncode == 0
    _, outcome = release(sandbox)
    assert outcome["status"] == "promoted" and outcome["full_refresh"] is False
    assert sandbox.except_all("fct_sales", clean) == (1, 1)
    assert min(sandbox.except_all("fct_promotions", clean)) > 0

    # 2. An old correction that changes a total is noticed, and blocks the release.
    land_old_correction(sandbox, extra_dollar=True)
    _, outcome = release(sandbox)
    assert outcome["status"] == "blocked"
    assert "assert_sales_value_reconciles_to_the_cent" in outcome["failed_nodes"]

    # 3. The backfill: same gate and promotion, but every row is read again.
    result, outcome = release(sandbox, "--full-refresh")
    assert outcome["status"] == "promoted" and outcome["full_refresh"] is True, result.stdout[-4000:]
    rebuilt = sandbox.twin("rebuilt.duckdb")
    assert rebuilt.dbt("build").returncode == 0
    for table in (*LIVE_TABLES, "fct_household_rfm_monthly"):
        assert differing_rows(sandbox, table, rebuilt) == 0, table

    assert [status for status, *_ in release_log(sandbox)] == ["promoted", "promoted", "blocked", "promoted"]


@requires_full_data
def test_f04_on_the_full_data(tmp_path):
    """The same correction on all 1.47M sales lines and 20.9M promotion rows."""
    box = Sandbox(tmp_path)
    for name in TABLES:
        box.land(name, full=True)
    select = ("--select", "+fct_sales +fct_promotions +quarantine_transactions",
              "--indirect-selection", "cautious")
    assert box.dbt("build", *select).returncode == 0

    land_old_correction(box, full=True)
    clean = box.twin("clean.duckdb")
    assert clean.dbt("build", *select).returncode == 0
    for label, options in (("normal run", ()), ("backfill", ("--full-refresh",))):
        result = box.dbt("build", *select, *options)
        assert result.returncode == 0, result.stdout
        for table in ("fct_sales", "fct_promotions"):
            stale = box.except_all(table, clean)
            print(f"F04 {label}, {table}: EXCEPT ALL against a clean rebuild, both ways = {stale}")
            assert (stale == (0, 0)) == bool(options)
