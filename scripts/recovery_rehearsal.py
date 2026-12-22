"""R2-08: break releases on Fabric on purpose, recover, and time every recovery.

Runs on the real workspace, on the full data. Each step checks its own outcome
and the script stops at the first surprise. Steps, in order:

    baseline  fingerprint the live schema and create a Warehouse restore point
    blocked   deliver a bad products file (every product twice): the tests must
              block the release and leave every live table untouched
    failed    deliver a products file that passes every test but changes one
              product; the promotion is stopped after --fault-after tables: it
              must roll back, and every live table must be untouched
    retry     run the same release command again: it must publish, with no
              duplicated rows. A reader queries the live schema throughout
    restore   treat that published change as a wrong release: restore the
              Warehouse in place to the restore point
    rerelease the other way back: deliver the original file and release. Needed
              after a restore too, because the Lakehouse still holds the wrong file

    python scripts/recovery_rehearsal.py                     # every step
    python scripts/recovery_rehearsal.py --steps rerelease   # resume at one step

"Untouched" means the same object_id, creation time, row count and checksum of
every table: a table that was replaced, even by identical rows, gets a new
object_id. Results are kept in data/recovery_rehearsal/ (git-ignored), so a
stopped rehearsal can resume. The last step always puts the original delivery back.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))

import fabric_parity  # noqa: E402

WORK = ROOT / "data" / "recovery_rehearsal"
API = "https://api.fabric.microsoft.com/v1"
MARK = "REHEARSAL"  # the department given to one product in the "wrong" delivery
STEPS = ("baseline", "blocked", "failed", "retry", "restore", "rerelease")
MARKED = f"count(case when department = '{MARK}' then 1 end)"


# ---- the live schema ----------------------------------------------------------

def connect(attempts: int = 4):
    for attempt in range(attempts):
        try:
            return fabric_parity.connect()
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(5)


def query(sql: str) -> list[tuple]:
    connection = connect()
    try:
        cursor = connection.cursor()
        cursor.execute(sql)
        return [tuple(row) for row in cursor.fetchall()]
    finally:
        connection.close()


def fingerprint(schema: str) -> dict[str, dict]:
    """object_id, creation time, rows and checksum of every published table (not release_log)."""
    tables = query("select t.name, t.object_id, t.create_date from sys.tables t join sys.schemas s "
                   f"on s.schema_id = t.schema_id where s.name = '{schema}' and t.name <> 'release_log' order by t.name")
    counted = query(" union all ".join(
        f"select '{name}', count_big(*), checksum_agg(binary_checksum(*)) from [{schema}].[{name}]"
        for name, _, _ in tables))
    rows = {name: (n, checksum) for name, n, checksum in counted}
    return {name: {"object_id": oid, "created": str(created), "rows": rows[name][0], "checksum": rows[name][1]}
            for name, oid, created in tables}


def changed(before: dict[str, dict], after: dict[str, dict], keys: tuple[str, ...]) -> list[str]:
    """Tables that differ in any of the keys, or exist on one side only."""
    return sorted(t for t in before.keys() | after.keys()
                  if t not in before or t not in after or any(before[t][k] != after[t][k] for k in keys))


IDENTITY = ("object_id", "created", "rows", "checksum")


# ---- deliveries ---------------------------------------------------------------

def make_delivery(kind: str, landing: Path, folder: Path) -> Path:
    """A landing folder that holds only products: the original, a bad one or a wrong one."""
    source = (landing / "products.parquet").as_posix()
    entry = json.loads((landing / "manifest.json").read_text(encoding="utf-8"))["products"]
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "products.parquet"
    if kind == "original":
        shutil.copyfile(landing / "products.parquet", out)
    else:
        sql = {
            "bad": f"from '{source}' union all select * replace ('{MARK}' as department) from '{source}'",
            "wrong": f"select * replace (case when product_id = (select min(product_id) from '{source}') "
                     f"then '{MARK}' else department end as department) from '{source}'",
        }[kind]
        # duckdb.sql + fetchall: a half-read duckdb.execute() blocks the shared connection.
        duckdb.sql(f"copy ({sql}) to '{out.as_posix()}' (format parquet)")
        [(rows,)] = duckdb.sql(f"select count(*) from '{out.as_posix()}'").fetchall()
        entry = {**entry, "rows": rows, "raw_sha256": hashlib.sha256(out.read_bytes()).hexdigest()}
    (folder / "manifest.json").write_text(json.dumps({"products": entry}), encoding="utf-8")
    return folder


def deliver(kind: str) -> dict:
    """Load one delivery, then wait until the SQL endpoint shows it (dbt reads through it)."""
    from retail.config import LANDING_DIR
    from retail.fabric_load import Lakehouse
    from retail.fabric_load import deliver as load

    folder = make_delivery(kind, LANDING_DIR, WORK / kind)
    entry = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["products"]
    marked = {"original": 0, "wrong": 1, "bad": entry["rows"] // 2}[kind]
    started = time.monotonic()
    [row] = load(Lakehouse.from_env(), landing_dir=folder, tables=("products",))
    loaded = time.monotonic()
    refresh_endpoint()
    lakehouse = os.getenv("FABRIC_LAKEHOUSE", "retail_lakehouse")
    while (seen := query(f"select count(*), {MARKED} from [{lakehouse}].[dbo].[products]")[0]) != (entry["rows"], marked):
        if time.monotonic() - loaded > 300:
            raise SystemExit(f"the SQL endpoint still shows {seen}, not {(entry['rows'], marked)}, after 5 minutes")
        time.sleep(3)
    result = {"action": row.action, "rows": row.rows_after, "load_s": loaded - started,
              "endpoint_s": time.monotonic() - loaded}
    print(f"  delivered the {kind} products file: {row.action}, {row.rows_after:,} rows, visible to SQL "
          f"{result['endpoint_s']:.0f} s after the load", flush=True)
    return result


# ---- Fabric REST API ----------------------------------------------------------

def call(method: str, path: str, body: dict | None = None) -> dict:
    """One Fabric REST call; waits for a long-running operation to end."""
    import requests
    from azure.identity import AzureCliCredential

    token = AzureCliCredential(process_timeout=60).get_token("https://api.fabric.microsoft.com/.default").token
    headers = {"Authorization": f"Bearer {token}"}
    response = requests.request(method, API + path, headers=headers, json=body, timeout=60)
    if response.status_code == 202:
        operation = f"{API}/operations/{response.headers['x-ms-operation-id']}"
        for _ in range(240):
            time.sleep(min(int(response.headers.get("Retry-After", 5)), 5))
            state = requests.get(operation, headers=headers, timeout=60).json()
            if state["status"] in ("Succeeded", "Failed"):
                break
        if state["status"] != "Succeeded":
            raise SystemExit(f"{method} {path.rsplit('/', 1)[-1]}: {state['status']} {state.get('error')}")
        return {}
    if not response.ok:
        raise SystemExit(f"{method} {path.rsplit('/', 1)[-1]}: {response.status_code} {response.text[:300]}")
    return response.json() if response.content else {}


def item(kind: str, name: str) -> str:
    """REST path of a warehouse or SQL endpoint in the workspace, found by name."""
    workspace = os.environ["FABRIC_WORKSPACE"]
    found = [w["id"] for w in call("GET", "/workspaces")["value"] if workspace in (w["id"], w["displayName"])]
    base = f"/workspaces/{found[0]}/{kind}"
    return next(f"{base}/{i['id']}" for i in call("GET", base)["value"] if i["displayName"] == name)


def refresh_endpoint() -> None:
    call("POST", item("sqlEndpoints", os.getenv("FABRIC_LAKEHOUSE", "retail_lakehouse")) + "/refreshMetadata", {})


# ---- releases -----------------------------------------------------------------

def release(expected: str, *options: str) -> dict:
    """Run the release command a person would run; stop unless it ends as expected."""
    command = [sys.executable, "-m", "retail.release", "--target", "fabric", *options]
    print("  $ python " + " ".join(command[1:]), flush=True)
    started = time.monotonic()
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                            env={**os.environ, "PYTHONPATH": "src", "PYTHONUTF8": "1"}, check=False)
    seconds = time.monotonic() - started
    stamp = f"{datetime.now(UTC):%H%M%S}"
    (WORK / f"release_{stamp}_{expected}.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    outcome = json.loads((ROOT / "target" / "release.json").read_text(encoding="utf-8"))
    print(f"  release {outcome['release_id']}: {outcome['status']} in {seconds:.0f} s "
          f"({outcome['passed']} passed, {outcome['skipped']} skipped) {outcome['detail'][:200]}", flush=True)
    if outcome["status"] != expected:
        raise SystemExit(f"expected the release to be {expected}")
    return {**outcome, "seconds": seconds, "returncode": result.returncode}


class Reader(threading.Thread):
    """Asks two live tables the same question every 2 seconds while a release publishes."""

    def __init__(self, schema: str):
        super().__init__(daemon=True)
        self.sql = (f"select (select {MARKED} from [{schema}].[dim_product]), "
                    f"(select {MARKED} from [{schema}].[pbi_product])")
        self.stop, self.answers, self.errors, self.slowest = threading.Event(), {}, {}, 0.0

    def run(self) -> None:
        connection = connect()
        while not self.stop.is_set():
            started = time.monotonic()
            try:
                cursor = connection.cursor()
                cursor.execute(self.sql)
                answer = str(tuple(cursor.fetchone()))
                self.answers[answer] = self.answers.get(answer, 0) + 1
            except Exception as error:
                text = str(error)[-160:]
                self.errors[text] = self.errors.get(text, 0) + 1
                connection = connect()
            self.slowest = max(self.slowest, time.monotonic() - started)
            self.stop.wait(2)
        connection.close()

    def finish(self) -> dict:
        self.stop.set()
        self.join(120)
        return {"answers": self.answers, "errors": self.errors, "slowest_s": self.slowest}


# ---- the steps ----------------------------------------------------------------

def check(ok: bool, text: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {text}", flush=True)
    if not ok:
        raise SystemExit(f"stopped: {text}")


def marks(schema: str) -> int:
    return query(f"select {MARKED} from [{schema}].[dim_product]")[0][0]


def step_baseline(live: str, state: dict, args) -> dict:
    before = fingerprint(live)
    check(len(before) == len(fabric_parity.published(args.baseline)), f"{len(before)} published tables in {live}")
    check(marks(live) == 0, "no rehearsal product in the live schema")
    warehouse = item("warehouses", os.getenv("FABRIC_WAREHOUSE", "retail_warehouse"))
    name = f"before R2-08 rehearsal {datetime.now(UTC):%Y-%m-%d %H:%M:%S}"
    started = time.monotonic()
    call("POST", warehouse + "/restorePoints", {"displayName": name, "description": "Last good release"})
    seconds = time.monotonic() - started
    [point] = [p["id"] for p in call("GET", warehouse + "/restorePoints")["value"] if p["displayName"] == name]
    check(bool(point), f"restore point created in {seconds:.0f} s")
    return {"fingerprint": before, "restore_point": point, "restore_point_s": seconds}


def step_blocked(live: str, state: dict, args) -> dict:
    delivery = deliver("bad")
    outcome = release("blocked")
    check(any(n.startswith("unique_stg_completejourney__products") for n in outcome["failed_nodes"]),
          "blocked by the unique test on product_id")
    diff = changed(state["baseline"]["fingerprint"], fingerprint(live), IDENTITY)
    check(not diff, f"every live table untouched {diff or ''}")
    return {"delivery": delivery, "release": outcome}


def step_failed(live: str, state: dict, args) -> dict:
    delivery = deliver("wrong")
    outcome = release("failed", "--rehearse-fault-after", str(args.fault_after))
    check("release_fault_after" in outcome["detail"], f"promotion stopped after {args.fault_after} tables")
    check(marks(f"{live}_staging") == 1 and marks(live) == 0, "the changed product is in staging, not live")
    diff = changed(state["baseline"]["fingerprint"], fingerprint(live), IDENTITY)
    check(not diff, f"every live table untouched {diff or ''}")
    return {"delivery": delivery, "release": outcome, "fault_after": args.fault_after}


def step_retry(live: str, state: dict, args) -> dict:
    reader = Reader(live)
    reader.start()
    started = time.monotonic()
    outcome = release("promoted")
    seen = reader.finish()
    check(marks(live) == 1, "the changed product is live")
    seconds = time.monotonic() - started
    after, before = fingerprint(live), state["baseline"]["fingerprint"]
    facts = [t for t in changed(before, after, ("rows",)) if t.startswith(("fct_", "dim_", "quarantine_"))]
    check(not facts, f"no duplicated or lost rows in the fact and dimension tables {facts or ''}")
    check(len(changed(before, after, ("object_id",))) == len(before), "every live table was replaced")
    check(set(seen["answers"]) <= {"(0, 0)", "(1, 1)"}, f"the reader never saw half a release: {seen}")
    return {"release": outcome, "recovery_s": seconds, "reader": seen,
            "other_row_counts": {t: [before[t]["rows"], after[t]["rows"]] for t in changed(before, after, ("rows",))},
            "log": [[str(v) for v in r] for r in release_log(live)]}


def release_log(live: str) -> list[tuple]:
    return query(f"select release_id, status, tables_promoted, logged_at from [{live}].[release_log] order by logged_at")


def step_restore(live: str, state: dict, args) -> dict:
    warehouse = item("warehouses", os.getenv("FABRIC_WAREHOUSE", "retail_warehouse"))
    started = time.monotonic()
    call("POST", f"{warehouse}/restorePoints/{state['baseline']['restore_point']}/restore")
    accepted = time.monotonic() - started
    while True:
        try:
            if marks(live) == 0:
                break
        except Exception as error:
            print(f"  waiting for the Warehouse: {str(error)[-90:]}", flush=True)
        if time.monotonic() - started > 1800:
            raise SystemExit("the Warehouse did not come back within 30 minutes")
        time.sleep(5)
    seconds = time.monotonic() - started
    print(f"  restore reported done after {accepted:.0f} s; right numbers readable after {seconds:.0f} s", flush=True)
    diff = changed(state["baseline"]["fingerprint"], fingerprint(live), ("rows", "checksum"))
    check(not diff, f"every live table has the rows and checksum it had before {diff or ''}")
    return {"operation_s": accepted, "recovery_s": seconds, "log": [[str(v) for v in r] for r in release_log(live)]}


def step_rerelease(live: str, state: dict, args) -> dict:
    started = time.monotonic()
    delivery = deliver("original")
    outcome = release("promoted")
    check(marks(live) == 0, "no rehearsal product in the live schema")
    seconds = time.monotonic() - started
    diff = changed(state["baseline"]["fingerprint"], fingerprint(live), ("rows",))
    check(not diff, f"every live table has the row count it had before {diff or ''}")
    return {"delivery": delivery, "release": outcome, "recovery_s": seconds}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--steps", nargs="+", choices=STEPS, default=STEPS)
    parser.add_argument("--fault-after", type=int, default=20, help="tables replaced before the promotion is stopped")
    parser.add_argument("--baseline", type=Path, default=fabric_parity.control_totals.WAREHOUSE)
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / "state.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    live = os.getenv("FABRIC_SCHEMA", "retail")
    for step in args.steps:
        print(f"\n[{datetime.now():%H:%M:%S}] {step}", flush=True)
        state[step] = {"at": f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S}", **globals()[f"step_{step}"](live, state, args)}
        path.write_text(json.dumps(state, indent=1), encoding="utf-8")
    print("\nrehearsal finished", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
