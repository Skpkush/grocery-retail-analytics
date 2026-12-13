"""A disposable dbt warehouse for failure tests (F01, F03, F05 and later).

A Sandbox lands tables as Parquet in a temporary folder, points dbt at it through
RETAIL_LANDING_DIR and RETAIL_WAREHOUSE, and runs dbt in a subprocess. The real
data/ folder and warehouse are never touched. Every dbt call is appended to
dbt_output.log in the sandbox, so a test can keep it as evidence.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from retail.config import LANDING_DIR, PROJECT_ROOT, env_flag
from retail.ingest import EMPTY_SCHEMAS

SAMPLE_DIR = PROJECT_ROOT / "sample_data"
TABLES = ("transactions", "products", "demographics", "campaigns", "campaign_descriptions",
          "coupons", "coupon_redemptions", "promotions")

# Store-local trading date, exactly as stg_completejourney__transactions derives it.
BUSINESS_DATE_SQL = ("cast(timezone('America/New_York', timezone('UTC', "
                     "cast(transaction_timestamp as timestamp))) as date)")

requires_dbt = pytest.mark.skipif(importlib.util.find_spec("dbt") is None, reason="dbt is not installed")
requires_full_data = pytest.mark.skipif(
    not env_flag("RETAIL_FULL_DATA_TESTS") or not (LANDING_DIR / "promotions.parquet").exists(),
    reason="Full-data run: set RETAIL_FULL_DATA_TESTS=1 after `python -m retail.ingest`.")


class Sandbox:
    def __init__(self, root: Path, warehouse: str = "warehouse.duckdb"):
        self.root = root
        self.landing = root / "landing"
        self.warehouse = root / warehouse
        self.log = root / "dbt_output.log"
        self.landing.mkdir(exist_ok=True)

    # -- landing ---------------------------------------------------------------

    def source_sql(self, name: str, full: bool = False) -> str:
        """SQL reading one table from the CI sample, or from the full landed data."""
        if full:
            return f"SELECT * FROM read_parquet('{(LANDING_DIR / name).as_posix()}.parquet')"
        return f"SELECT * FROM read_csv('{(SAMPLE_DIR / name).as_posix()}.csv')"

    def land(self, name: str, empty: bool = False, full: bool = False) -> None:
        if empty and name in EMPTY_SCHEMAS:
            sql = f"SELECT {EMPTY_SCHEMAS[name]} WHERE FALSE"
        else:
            sql = self.source_sql(name, full) + (" WHERE FALSE" if empty else "")
        self.land_sql(name, sql)

    def land_sql(self, name: str, sql: str) -> None:
        """Land the result of any query as a table: a replacement or corrected delivery."""
        target = (self.landing / f"{name}.parquet").as_posix()
        tmp = target + ".part"
        duckdb.sql(f"COPY ({sql}) TO '{tmp}' (FORMAT parquet)")
        os.replace(tmp, target)

    # -- dbt -------------------------------------------------------------------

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
            handle.write(f"$ dbt {' '.join(args)} (warehouse={self.warehouse.name}, "
                         f"RETAIL_SKIP_TABLES={skip!r})\n")
            handle.write(result.stdout + result.stderr + f"exit code {result.returncode}\n\n")
        return result

    def twin(self, warehouse: str) -> Sandbox:
        """Same landing folder and log, separate warehouse: for a full-refresh comparison."""
        return Sandbox(self.root, warehouse)

    # -- queries ---------------------------------------------------------------

    def scalar(self, sql: str):
        con = duckdb.connect(str(self.warehouse), read_only=True)
        try:
            return con.execute(sql).fetchone()[0]
        finally:
            con.close()

    def source_scalar(self, sql: str):
        return duckdb.sql(sql.replace("{landing}", self.landing.as_posix())).fetchall()[0][0]

    def snapshot(self, table: str) -> Path:
        """Copy a table to Parquet, to compare with the same table after a later run."""
        path = self.root / f"snapshot_{table}_{len(list(self.root.glob('snapshot_*')))}.parquet"
        con = duckdb.connect(str(self.warehouse), read_only=True)
        try:
            con.execute(f"COPY {table} TO '{path.as_posix()}' (FORMAT parquet)")
        finally:
            con.close()
        return path

    def except_all(self, table: str, other: Path | Sandbox, where: str = "") -> tuple[int, int]:
        """Rows in this table but not the other, and the reverse, counting duplicates (EXCEPT ALL).

        `other` is a snapshot file or another sandbox warehouse; `where` limits both
        sides to the same rows. (0, 0) means the two hold exactly the same multiset of rows.
        """
        con = duckdb.connect(str(self.warehouse), read_only=True)
        try:
            if isinstance(other, Sandbox):
                con.execute(f"ATTACH '{other.warehouse.as_posix()}' AS other (READ_ONLY)")
                theirs = f"other.main.{table}"
            else:
                theirs = f"read_parquet('{other.as_posix()}')"
            filt = f" WHERE {where}" if where else ""
            ours, theirs = f"FROM {table}{filt}", f"FROM {theirs}{filt}"
            ours_only = con.execute(f"SELECT count(*) FROM ({ours} EXCEPT ALL {theirs})").fetchone()[0]
            theirs_only = con.execute(f"SELECT count(*) FROM ({theirs} EXCEPT ALL {ours})").fetchone()[0]
            return ours_only, theirs_only
        finally:
            con.close()


def ensure_dbt_packages() -> None:
    if not (PROJECT_ROOT / "dbt_packages").exists():
        command = [sys.executable, "-c", "from dbt.cli.main import cli; cli()", "deps", "--quiet"]
        subprocess.run(command, cwd=PROJECT_ROOT, check=True)
