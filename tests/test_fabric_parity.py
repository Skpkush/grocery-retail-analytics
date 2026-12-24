"""The R2-07 parity check (scripts/fabric_parity.py), without Fabric.

A stand-in connection answers the script's T-SQL from a DuckDB file, so these
tests prove the comparison logic: it passes on identical data and fails on a
changed value, a missing table, a changed column or a wrong control total. The
driver, the sign-in and the T-SQL types are first exercised by the real run.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import duckdb
import pytest

from retail import release
from retail.config import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import control_totals  # noqa: E402
import fabric_parity  # noqa: E402


class FakeCursor:
    """[schema].[table] becomes live.main."table"; [lakehouse].[dbo].[table] becomes lake.main."table"."""

    def __init__(self, con):
        self.con = con.cursor()
        self.result = None

    def execute(self, sql: str):
        sql = re.sub(r"\[\w+\]\.\[dbo\]\.\[(\w+)\]", r'lake.main."\1"', sql)
        sql = re.sub(r"\[retail\]\.\[(\w+)\]", r'live.main."\1"', sql)
        sql = re.sub(r"\[(\w+)\]", r'"\1"', sql).replace("count_big(", "count(").replace("datalength(", "strlen(")
        # The Warehouse's collation is case-sensitive, so only the capital spelling exists (R2-07).
        assert "information_schema" not in sql, "Invalid object name 'information_schema.columns'"
        sql = sql.replace("TABLE_SCHEMA = 'retail'", "table_catalog = 'live' and table_schema = 'main'")
        self.result = self.con.execute(sql)

    def fetchall(self):
        return self.result.fetchall()

    def fetchone(self):
        return self.result.fetchone()

    def arrow_reader(self, batch_size: int):
        return self.result.to_arrow_reader(batch_size)

    def close(self):
        self.con.close()


class FakeWarehouse:
    def __init__(self, live: Path, lake: Path):
        self.con = duckdb.connect()
        self.con.execute(f"attach '{live.as_posix()}' as live (read_only)")
        self.con.execute(f"attach '{lake.as_posix()}' as lake (read_only)")

    def cursor(self) -> FakeCursor:
        return FakeCursor(self.con)

    def close(self) -> None:
        self.con.close()


CHECKS = [
    ("Raw transaction lines", 5, "SELECT count(*) FROM read_parquet('{landing}/transactions.parquet')"),
    ("Net sales", 6.0, "SELECT round(sum(sales), 2) FROM fct_sales"),
]


def build(path: Path, sales: str = "(1, 1.5, true), (2, 4.5, false), (2, 0.0, false)") -> Path:
    con = duckdb.connect(str(path))
    con.execute("create table fct_sales (id integer, sales double, is_merch boolean)")
    con.execute(f"insert into fct_sales values {sales}")
    con.execute("create table dim_date (date_key date, stamped timestamp, label varchar)")
    con.execute("insert into dim_date values ('2017-01-01', '2017-01-01 10:00:00.123456', 'Jan'), "
                "('2017-01-02', null, null)")
    con.execute("create table type2_demo_household_changes (id integer)")  # demo: never released
    con.execute("create view stg_sales as select * from fct_sales")  # not published: not compared
    con.close()
    return path


@pytest.fixture
def parity(tmp_path, monkeypatch):
    monkeypatch.setattr(control_totals, "CHECKS", CHECKS)
    baseline = build(tmp_path / "baseline.duckdb")
    lake = tmp_path / "lake.duckdb"
    con = duckdb.connect(str(lake))
    con.execute("create table transactions as select * from range(5)")
    con.close()

    def check(live: Path, only=None):
        connection = FakeWarehouse(live, lake)
        try:
            return fabric_parity.run(connection, baseline, tmp_path / "copy.duckdb", "retail",
                                     "retail_lakehouse", only)
        finally:
            connection.close()
    return check


def status(rows: list[dict]) -> dict[str, str]:
    return {r["relation"]: r["status"] for r in rows}


def test_identical_warehouses_pass(parity, tmp_path):
    rows, checks = parity(build(tmp_path / "live.duckdb"))
    assert status(rows) == {"dim_date": "identical", "fct_sales": "identical"}
    assert [c["ok"] for c in checks] == [True, True]
    report = fabric_parity.to_markdown(rows, checks)
    assert "2 of 2 identical" in report and "2 of 2 match" in report


def test_a_changed_value_fails_the_table_and_the_control_total(parity, tmp_path):
    rows, checks = parity(build(tmp_path / "live.duckdb", "(1, 1.5, true), (2, 4.51, false), (2, 0.0, false)"))
    assert status(rows) == {"dim_date": "identical", "fct_sales": "differs"}
    assert [c["ok"] for c in checks] == [True, False]


def test_a_repeated_row_is_found(parity, tmp_path):
    rows, _ = parity(build(tmp_path / "live.duckdb",
                           "(1, 1.5, true), (2, 4.5, false), (2, 0.0, false), (2, 0.0, false)"))
    assert status(rows)["fct_sales"] == "differs"


def test_last_digit_float_noise_passes_and_is_reported(parity, tmp_path):
    rows, _ = parity(build(tmp_path / "live.duckdb",
                           "(1, 1.5000000000000002, true), (2, 4.5, false), (2, 0.0, false)"))
    assert status(rows)["fct_sales"].startswith("identical with DOUBLE columns rounded to 6 dp")


@pytest.mark.parametrize("change, expected", [
    ("drop table dim_date", "missing in Fabric"),
    ("alter table dim_date rename column label to month_label", "column names or order differ"),
])
def test_a_missing_table_or_column_fails(parity, tmp_path, change, expected):
    live = build(tmp_path / "live.duckdb")
    con = duckdb.connect(str(live))
    con.execute(change)
    con.close()
    rows, checks = parity(live)
    assert status(rows) == {"dim_date": expected, "fct_sales": "identical"}
    assert checks == []


def test_only_some_tables(parity, tmp_path):
    live = build(tmp_path / "live.duckdb")
    rows, checks = parity(live, ["dim_date"])
    assert status(rows) == {"dim_date": "identical"} and checks == []


def test_unknown_table_stops(parity, tmp_path):
    with pytest.raises(SystemExit, match="not a published table"):
        parity(build(tmp_path / "live.duckdb"), ["nope"])


def _big(monkeypatch, tmp_path, files: Path):
    """Every table counts as big, and its "OneLake files" are read from another DuckDB file."""
    monkeypatch.setattr(control_totals, "CHECKS", CHECKS)
    monkeypatch.setattr(fabric_parity, "BIG_ROWS", 0)
    live, lake = build(tmp_path / "live.duckdb"), tmp_path / "lake.duckdb"
    con = duckdb.connect(str(lake))
    con.execute("create table transactions as select * from range(5)")
    con.close()
    source = duckdb.connect(str(files), read_only=True)
    connection = FakeWarehouse(live, lake)
    try:
        return fabric_parity.run(connection, build(tmp_path / "baseline.duckdb"), tmp_path / "copy.duckdb",
                                 "retail", "retail_lakehouse",
                                 read=lambda schema, table: source.execute(f'from "{table}"').to_arrow_reader(100))
    finally:
        connection.close()
        source.close()


def test_big_tables_are_read_from_their_files(monkeypatch, tmp_path):
    rows, checks = _big(monkeypatch, tmp_path, build(tmp_path / "files.duckdb"))
    assert status(rows) == {"dim_date": "identical", "fct_sales": "identical"}
    assert [c["ok"] for c in checks] == [True, True]


def test_file_times_are_not_shifted_to_the_local_time_zone(monkeypatch, tmp_path):
    """Delta files label a datetime2 as UTC. On a PC in another time zone it must stay as written."""
    connect = duckdb.connect

    def in_india(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.execute("set TimeZone = 'Asia/Kolkata'")
        return con

    files = tmp_path / "files.duckdb"
    build(files)
    con = connect(str(files))
    con.execute("set TimeZone = 'UTC'")
    con.execute("alter table dim_date alter stamped type timestamptz")
    con.close()
    monkeypatch.setattr(fabric_parity.duckdb, "connect", in_india)
    rows, _ = _big(monkeypatch, tmp_path, files)
    assert status(rows)["dim_date"] == "identical"


@pytest.mark.parametrize("stale, what", [
    ("(1, 1.5, true), (2, 4.5, false)", "row count"),
    ("(1, 1.5, true), (2, 4.4, false), (2, 0.0, false)", "sales"),
])
def test_files_that_lag_behind_the_live_table_stop_the_check(monkeypatch, tmp_path, stale, what):
    with pytest.raises(SystemExit, match=f"do not match the live table .{what}"):
        _big(monkeypatch, tmp_path, build(tmp_path / "files.duckdb", stale))


def test_names_are_checked_before_they_reach_sql():
    with pytest.raises(SystemExit):
        fabric_parity._name("retail]; drop table x --")


def test_it_needs_an_endpoint(monkeypatch):
    monkeypatch.delenv("FABRIC_SQL_ENDPOINT", raising=False)
    with pytest.raises(SystemExit, match="FABRIC_SQL_ENDPOINT"):
        fabric_parity.connect()


@pytest.mark.parametrize("target, skipped", [("fabric", True), (None, False), ("ci", False)])
def test_a_release_runs_unit_tests_on_duckdb_only(monkeypatch, target, skipped):
    calls = []

    def fake_dbt(args, target, extra):
        calls.append(args)
        return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(release, "_dbt", fake_dbt)
    monkeypatch.setattr(release, "_results", lambda *a: None)
    release.run(target, stage_only=True)
    assert ("unit_test" in calls[0]) is skipped
