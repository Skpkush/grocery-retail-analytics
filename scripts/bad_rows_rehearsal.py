"""F06 on Fabric: bad sales rows in a real delivery, on the full data.

    quarantine  one sale gets an unknown product: a staged build must pass, with that
                line in quarantine_transactions and not in fct_sales
    blocked     one sale loses its amount and another turns negative: both F06 tests
                must fail, the release must be blocked, live tables untouched
    restore     deliver the original transactions and publish

    python scripts/bad_rows_rehearsal.py
    python scripts/bad_rows_rehearsal.py --steps restore   # after a stop: put everything back
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))

import recovery_rehearsal as rehearsal  # noqa: E402

STEPS = ("quarantine", "blocked", "restore")
UNKNOWN = "REHEARSAL"
CHANGES = {  # delivery -> what happens to the oldest and second oldest sale of a known product
    "quarantine": f"case when line = 1 then '{UNKNOWN}' else product_id end as product_id",
    "blocked": "case line when 1 then null when 2 then -1 else sales_value end as sales_value",
    "restore": None,
}
TESTS = {"assert_required_transaction_fields_present", "assert_no_negative_transaction_amounts"}
COUNTS = (f"count(*), count(case when product_id = '{UNKNOWN}' then 1 end), "
          "count(case when sales_value is null then 1 end), count(case when sales_value < 0 then 1 end)")


def make_delivery(kind: str, landing: Path, folder: Path) -> tuple[int, ...]:
    """Write a landing folder holding only transactions; returns the COUNTS that SQL must show."""
    sales, products = ((landing / f"{name}.parquet").as_posix() for name in ("transactions", "products"))
    entry = json.loads((landing / "manifest.json").read_text(encoding="utf-8"))["transactions"]
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "transactions.parquet"
    if CHANGES[kind] is None:
        out.write_bytes(Path(sales).read_bytes())
    else:
        duckdb.sql(f"""copy (
            select * exclude (line, known) replace ({CHANGES[kind]}) from (
                select t.*, case when known then row_number() over (
                    partition by known order by transaction_timestamp, basket_id, product_id) end as line
                from (select *, product_id in (select product_id from '{products}') as known from '{sales}') as t)
            ) to '{out.as_posix()}' (format parquet)""")
        entry = {**entry, "raw_sha256": hashlib.sha256(out.read_bytes()).hexdigest()}
    (folder / "manifest.json").write_text(json.dumps({"transactions": entry}), encoding="utf-8")
    [counts] = duckdb.sql(f"select {COUNTS} from '{out.as_posix()}'").fetchall()
    return counts


def deliver(kind: str) -> None:
    from retail.config import LANDING_DIR
    from retail.fabric_load import Lakehouse
    from retail.fabric_load import deliver as load

    folder = rehearsal.WORK / f"bad_rows_{kind}"
    expected = make_delivery(kind, LANDING_DIR, folder)
    started = time.monotonic()
    [row] = load(Lakehouse.from_env(), landing_dir=folder, tables=("transactions",))
    rehearsal.refresh_endpoint()
    lakehouse = os.getenv("FABRIC_LAKEHOUSE", "retail_lakehouse")
    while rehearsal.query(f"select {COUNTS} from [{lakehouse}].[dbo].[transactions]")[0] != expected:
        if time.monotonic() - started > 420:
            raise SystemExit("the SQL endpoint does not show the new transactions file")
        time.sleep(3)
    print(f"  delivered: {row.action}, {row.rows_after:,} rows (unknown product, missing amount, negative amount: "
          f"{expected[1:]}), visible to SQL after {time.monotonic() - started:.0f} s", flush=True)


def step_quarantine(live: str, before: dict) -> None:
    deliver("quarantine")
    rehearsal.release("staged", "--stage-only")
    [(held, total)] = rehearsal.query(
        f"select count(case when product_id = '{UNKNOWN}' then 1 end), count(*) "
        f"from [{live}_staging].[quarantine_transactions]")
    [(leaked, rows)] = rehearsal.query(
        f"select count(case when product_id = '{UNKNOWN}' then 1 end), count(*) from [{live}_staging].[fct_sales]")
    rehearsal.check((held, leaked) == (1, 0), f"the line is quarantined, not in fct_sales ({held}, {leaked})")
    rehearsal.check((total, rows) == (before["quarantine_transactions"]["rows"] + 1, before["fct_sales"]["rows"] - 1),
                    f"moved, not lost: quarantine {total:,}, fct_sales {rows:,}")


def step_blocked(live: str, before: dict) -> None:
    deliver("blocked")
    outcome = rehearsal.release("blocked")
    rehearsal.check(set(outcome["failed_nodes"]) >= TESTS, "blocked by both F06 tests")


def step_restore(live: str, before: dict) -> None:
    deliver("restore")
    rehearsal.release("promoted")
    diff = rehearsal.changed(before, rehearsal.fingerprint(live), ("rows",))
    rehearsal.check(not diff, f"every live table has the row count it had before {diff or ''}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--steps", nargs="+", choices=STEPS, default=STEPS)
    args = parser.parse_args()
    rehearsal.WORK.mkdir(parents=True, exist_ok=True)
    live = os.getenv("FABRIC_SCHEMA", "retail")
    before = rehearsal.fingerprint(live)
    for step in args.steps:
        print(f"\n[{datetime.now():%H:%M:%S}] {step}", flush=True)
        globals()[f"step_{step}"](live, before)
        if step != "restore":
            diff = rehearsal.changed(before, rehearsal.fingerprint(live), rehearsal.IDENTITY)
            rehearsal.check(not diff, f"every live table untouched {diff or ''}")
    print("\nbad rows rehearsal finished", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
