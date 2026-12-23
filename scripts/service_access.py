"""R3-06: row-level security in the Fabric service, tested as a real viewer (F10).

    $env:RLS_TEST_USER = "<the test user's sign-in name>"      # never written to a file
    python scripts/service_access.py check                     # no store mapped: nothing visible
    python scripts/service_access.py map 367                   # one temporary row in pbi_store_access
    python scripts/service_access.py check --store 367         # only store 367, compared with SQL
    python scripts/service_access.py unmap                     # remove that row again

`check` sends the F10 query of src/retail/rls_check.py to the published model through the REST API
with the test user as the effective identity, and compares every value with SQL on the DuckDB
build. `map` and `unmap` touch only rows with the test user's name, and wait until the model has the change.
The test user needs Read on the model, membership of the role Store Scope, and no workspace role:
Admin, Member and Contributor are not filtered.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))

from publish_report import MODEL_NAME, POWER_BI, call, find, refresh, workspace_id  # noqa: E402

from retail.rls_check import _close, _fmt, dax_query, sql_values  # noqa: E402

OUT = ROOT / "evidence" / "03_service" / "access"
ESCAPE = "COUNTROWS ( ALL ( Household ) )"


def test_user() -> str:
    user = os.getenv("RLS_TEST_USER", "").strip()
    if not re.fullmatch(r"[^@\s'\"]+@[^@\s'\"]+", user):
        raise SystemExit("set RLS_TEST_USER to the test user's sign-in name")
    return user


def service_query(user: str, stores: list[str]) -> str:
    """The F10 query. Direct Lake adds an empty row to Household, which ALL would count."""
    query = dax_query(user, stores)
    if query.count(ESCAPE) != 1:
        raise SystemExit("the F10 query changed: check its ALL ( Household ) test")
    return query.replace(ESCAPE, "COUNTROWS ( ALLNOBLANKROW ( Household ) )")


def expected(user: str, stores: list[str]) -> dict:
    """SQL values. The seed does not list the test user, so the mapping rows are counted here."""
    return sql_values(stores, user) | {"rows/Store Access": len(stores)}


def compare(service: dict, sql: dict) -> list[dict]:
    return [{"check": k, "service": service.get(k), "sql": sql.get(k),
             "match": k in service and k in sql and _close(service[k], sql[k])}
            for k in sorted(service.keys() | sql.keys())]


def check(user: str, stores: list[str]) -> int:
    workspace = workspace_id()
    model = find(workspace, "SemanticModel", MODEL_NAME)
    answer = call(POWER_BI, "POST", f"/v1.0/myorg/groups/{workspace}/datasets/{model}/executeQueries",
                  {"queries": [{"query": service_query(user, stores)}], "impersonatedUserName": user,
                   "serializerSettings": {"includeNulls": True}})
    service = {r["[Key]"]: r["[Value]"] for r in answer["results"][0]["tables"][0]["rows"]}
    rows = compare(service, expected(user, stores))
    passed = sum(r["match"] for r in rows)
    label = f"store {', '.join(stores)}" if stores else "no store"
    text = "\n".join([
        f"# What the test viewer sees with {label} mapped", "",
        f"**{passed} of {len(rows)} values match SQL.** Asked from the published model as the test user on "
        f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC, by `scripts/service_access.py`.", "",
        "| Check | Fabric service | SQL (DuckDB) | Match |", "| --- | ---: | ---: | :---: |",
        *(f"| {r['check']} | {_fmt(r['service'])} | {_fmt(r['sql'])} | {'yes' if r['match'] else '**NO**'} |"
          for r in rows)]) + "\n"
    if user.lower() in text.lower():
        raise SystemExit("the user's name reached the evidence text")
    OUT.mkdir(parents=True, exist_ok=True)
    name = f"viewer_store_{'_'.join(stores)}.md" if stores else "viewer_no_store.md"
    (OUT / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"{label}: {passed} of {len(rows)} values match SQL")
    for r in rows:
        if not r["match"]:
            print("  MISMATCH", json.dumps(r))
    return 0 if passed == len(rows) else 1


def change_mapping(user: str, store: str | None) -> int:
    """Add one row for the test user, or remove the test user's rows (store None)."""
    from fabric_parity import _name, connect

    table = f"[{_name(os.getenv('FABRIC_SCHEMA', 'retail'))}].[pbi_store_access]"
    connection = connect()
    try:
        cursor = connection.cursor()
        count = lambda: cursor.execute(f"select count(*) from {table}").fetchone()[0]  # noqa: E731
        mine = lambda: cursor.execute(  # noqa: E731
            f"select count(*) from {table} where user_principal_name = ?", (user,)).fetchone()[0]
        before = count()
        if store is None:
            cursor.execute(f"delete from {table} where user_principal_name = ?", (user,))
        elif mine():
            raise SystemExit("the test user already has a row: run unmap first")
        else:
            cursor.execute(f"insert into {table} (user_principal_name, store_id) values (?, ?)", (user, store))
        after = count()
        changed = time.monotonic()
        print(f"pbi_store_access: {before} rows before, {after} after, {mine()} for the test user", flush=True)
    finally:
        connection.close()
    workspace = workspace_id()
    wait_for_model(workspace, find(workspace, "SemanticModel", MODEL_NAME), after, changed)
    return 0


def wait_for_model(workspace: str, model: str, wanted: int, changed: float, limit: int = 180) -> None:
    """Refresh until the model has the new number of mapping rows.

    A completed refresh is not enough: the Warehouse publishes a change to Direct Lake a little
    later, and a refresh before that keeps the old rows, so old access."""
    path = f"/v1.0/myorg/groups/{workspace}/datasets/{model}/executeQueries"
    ask = {"queries": [{"query": "EVALUATE ROW ( \"n\", COUNTROWS ( 'Store Access' ) + 0 )"}]}
    while True:
        refresh(workspace, model)
        seen = call(POWER_BI, "POST", path, ask)["results"][0]["tables"][0]["rows"][0]["[n]"]
        seconds = time.monotonic() - changed
        print(f"  {seconds:.0f} s after the change the model has {seen} mapping rows (wanted {wanted})", flush=True)
        if seen == wanted:
            return
        if seconds > limit:
            raise SystemExit("the model still has the old mapping: run a refresh before relying on it")
        time.sleep(5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["check", "map", "unmap"])
    parser.add_argument("map_store", nargs="?", help="map: the store to add")
    parser.add_argument("--store", help="check: the store that is mapped now")
    args = parser.parse_args()
    store = args.map_store if args.action == "map" else args.store
    if store is not None and not re.fullmatch(r"\d+", store):
        raise SystemExit("a store id is digits only")
    user = test_user()
    if args.action == "check":
        return check(user, [store] if store else [])
    if args.action == "map" and store is None:
        raise SystemExit("map needs a store id")
    return change_mapping(user, store if args.action == "map" else None)


if __name__ == "__main__":
    sys.exit(main())
