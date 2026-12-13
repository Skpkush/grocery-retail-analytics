"""Empty-target recovery (R1-02, failure scenario F01) on disposable data.

Each test lands the committed CI sample as Parquet in a temporary folder, points
dbt at it through RETAIL_LANDING_DIR and RETAIL_WAREHOUSE, and runs dbt in a
subprocess. The real data/ folder and warehouse are never touched.

F01 as reproduced on 13 Dec 2026: a run with an empty promotions file built
fct_promotions with 0 rows; when real data arrived, the incremental filter
compared every week with max(week) of an empty table (NULL), selected nothing,
and dbt build still passed.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys

import duckdb
import pytest

from retail.config import PROJECT_ROOT
from retail.ingest import EMPTY_SCHEMAS

pytestmark = pytest.mark.skipif(importlib.util.find_spec("dbt") is None, reason="dbt is not installed")

SAMPLE_DIR = PROJECT_ROOT / "sample_data"
TABLES = ("transactions", "products", "demographics", "campaigns", "campaign_descriptions",
          "coupons", "coupon_redemptions", "promotions")


class Sandbox:
    def __init__(self, root):
        self.root = root
        self.landing = root / "landing"
        self.warehouse = root / "warehouse.duckdb"
        self.log = root / "dbt_output.log"
        self.landing.mkdir()

    def land(self, name: str, empty: bool = False) -> None:
        target = (self.landing / f"{name}.parquet").as_posix()
        if empty and name in EMPTY_SCHEMAS:
            sql = f"SELECT {EMPTY_SCHEMAS[name]} WHERE FALSE"
        else:
            sql = f"SELECT * FROM read_csv('{(SAMPLE_DIR / name).as_posix()}.csv')"
            sql += " WHERE FALSE" if empty else ""
        duckdb.sql(f"COPY ({sql}) TO '{target}' (FORMAT parquet)")

    def dbt(self, *args: str, skip: str = "") -> subprocess.CompletedProcess:
        env = {**os.environ,
               "RETAIL_LANDING_DIR": self.landing.as_posix(),
               "RETAIL_WAREHOUSE": self.warehouse.as_posix(),
               "RETAIL_SKIP_TABLES": skip}
        command = [sys.executable, "-c", "from dbt.cli.main import cli; cli()", *args,
                   "--target", "dev",
                   "--target-path", str(self.root / "target"),
                   "--log-path", str(self.root / "logs")]
        result = subprocess.run(command, cwd=PROJECT_ROOT, env=env, capture_output=True, text=True,
                                check=False)
        with self.log.open("a", encoding="utf-8") as handle:
            handle.write(f"$ dbt {' '.join(args)} (RETAIL_SKIP_TABLES={skip!r})\n")
            handle.write(result.stdout + result.stderr + f"exit code {result.returncode}\n\n")
        return result

    def scalar(self, sql: str):
        con = duckdb.connect(str(self.warehouse), read_only=True)
        try:
            return con.execute(sql).fetchone()[0]
        finally:
            con.close()

    def source_scalar(self, sql: str):
        return duckdb.sql(sql.replace("{landing}", self.landing.as_posix())).fetchall()[0][0]


@pytest.fixture(scope="session", autouse=True)
def dbt_packages():
    if not (PROJECT_ROOT / "dbt_packages").exists():
        command = [sys.executable, "-c", "from dbt.cli.main import cli; cli()", "deps", "--quiet"]
        subprocess.run(command, cwd=PROJECT_ROOT, check=True)


@pytest.fixture
def sandbox(tmp_path):
    box = Sandbox(tmp_path)
    for name in TABLES:
        box.land(name)
    yield box
    print(f"dbt output: {box.log}")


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
