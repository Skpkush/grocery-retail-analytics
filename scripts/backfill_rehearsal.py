"""F04 on Fabric: an old correction, the incremental run that misses it, and the backfill.

Runs on the real workspace, on the full data. Both trial builds stop in the staging
schema (--stage-only), so the live tables never show the changed sale:

    correction  move the oldest sale to another product; an incremental staged build must
                pass every test and still hold the old row (the gap); a staged build
                with --full-refresh must equal the source; live must be untouched
    restore     deliver the original transactions and publish with --full-refresh
                (undoing an old correction is an old correction too)

    python scripts/backfill_rehearsal.py
    python scripts/backfill_rehearsal.py --steps restore   # after a stop: put everything back
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))

import recovery_rehearsal as rehearsal  # noqa: E402

STEPS = ("correction", "restore")
KEYS = ("transaction_timestamp", "basket_id", "product_id")
COLUMNS = ("business_date, household_id, store_id, basket_id, product_id, sales_value, "
           "retail_disc, coupon_disc, coupon_match_disc")


def make_delivery(landing: Path, folder: Path, corrected: bool) -> dict:
    """A landing folder holding only transactions: the original, or with its oldest sale on another product."""
    sales, products = ((landing / f"{name}.parquet").as_posix() for name in ("transactions", "products"))
    entry = json.loads((landing / "manifest.json").read_text(encoding="utf-8"))["transactions"]
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "transactions.parquet"
    if corrected:
        keys = ", ".join(KEYS)
        duckdb.sql(f"""
            copy (select * replace (case when ({keys}) in (
                      select ({keys}) from '{sales}'
                      where product_id in (select product_id from '{products}') order by {keys} limit 1)
                  then (select max(product_id) from '{products}') else product_id end as product_id)
                  from '{sales}') to '{out.as_posix()}' (format parquet)""")
        entry = {**entry, "raw_sha256": hashlib.sha256(out.read_bytes()).hexdigest()}
    else:
        shutil.copyfile(sales, out)
    (folder / "manifest.json").write_text(json.dumps({"transactions": entry}), encoding="utf-8")
    return entry


def oldest_product(path: Path) -> tuple[str, str, int]:
    """Basket, product and line count of the changed sale: how the drill sees which file SQL is reading."""
    [row] = duckdb.sql(f"""select basket_id, max(product_id), count(*) from '{path.as_posix()}'
        where basket_id = (select basket_id from '{path.as_posix()}' order by transaction_timestamp, basket_id limit 1)
        group by basket_id""").fetchall()
    return row


def deliver(corrected: bool) -> float:
    from retail.config import LANDING_DIR
    from retail.fabric_load import Lakehouse
    from retail.fabric_load import deliver as load

    name = "corrected" if corrected else "original"
    folder = rehearsal.WORK / f"transactions_{name}"
    make_delivery(LANDING_DIR, folder, corrected)
    basket, product, lines = oldest_product(folder / "transactions.parquet")
    started = time.monotonic()
    [row] = load(Lakehouse.from_env(), landing_dir=folder, tables=("transactions",))
    rehearsal.refresh_endpoint()
    lakehouse = os.getenv("FABRIC_LAKEHOUSE", "retail_lakehouse")
    seen_sql = (f"select max(product_id), count(*) from [{lakehouse}].[dbo].[transactions] "
                f"where basket_id = '{basket}'")
    while rehearsal.query(seen_sql)[0] != (product, lines):
        if time.monotonic() - started > 420:
            raise SystemExit("the SQL endpoint does not show the new transactions file")
        time.sleep(3)
    seconds = time.monotonic() - started
    print(f"  delivered the {name} transactions file: {row.action}, {row.rows_after:,} rows, "
          f"visible to SQL after {seconds:.0f} s", flush=True)
    return seconds


def stale_rows(schema: str) -> tuple[int, int]:
    """Lines in fct_sales but not in the source, and the reverse; repeated lines are counted."""
    fact, source = (f"select {COLUMNS}, count_big(*) as copies from [{schema}].[{table}] {where} group by {COLUMNS}"
                    for table, where in (("fct_sales", ""), ("int_transactions__enriched", "where is_orphan_product = 0")))
    [(ours, theirs)] = rehearsal.query(
        f"with fact as ({fact}), source as ({source}) select "
        "(select count(*) from (select * from fact except select * from source) as a), "
        "(select count(*) from (select * from source except select * from fact) as b)")
    return ours, theirs


def step_correction(live: str) -> dict:
    before = rehearsal.fingerprint(live)
    deliver(corrected=True)
    normal = rehearsal.release("staged", "--stage-only", "--incremental")
    gap = stale_rows(f"{live}_staging")
    rehearsal.check(gap == (1, 1), f"the gap: every test passed, but fct_sales still has the old row {gap}")
    backfill = rehearsal.release("staged", "--stage-only", "--full-refresh")
    fixed = stale_rows(f"{live}_staging")
    rehearsal.check(fixed == (0, 0), f"after the backfill fct_sales equals the source {fixed}")
    diff = rehearsal.changed(before, rehearsal.fingerprint(live), rehearsal.IDENTITY)
    rehearsal.check(not diff, f"every live table untouched {diff or ''}")
    return {"normal": normal, "backfill": backfill}


def step_restore(live: str) -> dict:
    deliver(corrected=False)
    release = rehearsal.release("promoted", "--full-refresh")
    left = stale_rows(f"{live}_staging")
    rehearsal.check(left == (0, 0), f"fct_sales equals the original source {left}")
    return {"release": release}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--steps", nargs="+", choices=STEPS, default=STEPS)
    args = parser.parse_args()
    rehearsal.WORK.mkdir(parents=True, exist_ok=True)
    live = os.getenv("FABRIC_SCHEMA", "retail")
    results = {}
    for step in args.steps:
        print(f"\n[{datetime.now():%H:%M:%S}] {step}", flush=True)
        results[step] = globals()[f"step_{step}"](live)
    (rehearsal.WORK / "backfill.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    print("\nbackfill rehearsal finished", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
