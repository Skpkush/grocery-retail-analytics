"""R3-06: ask the published model in the Fabric service for its numbers and compare them with SQL.

    python scripts/service_check.py    # writes evidence/03_service/values.md and .json

It sends powerbi/queries/reconciliation.dax and headlines.dax, the same queries used in Power BI
Desktop, to the published Direct Lake model. Every number is compared with SQL on the DuckDB
build (src/retail/reconcile.py) and every headline with the one stored from Desktop. It only reads.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))

from publish_report import MODEL_NAME, POWER_BI, call, find, workspace_id  # noqa: E402

from retail.reconcile import TOLERANCE, _flatten, _fmt, sql_values  # noqa: E402

QUERIES = ROOT / "powerbi" / "queries"
OUT = ROOT / "evidence" / "03_service"


def query(workspace: str, model: str, dax: str) -> dict:
    """{key: value} of a query that returns (Key, Value) rows."""
    answer = call(POWER_BI, "POST", f"/v1.0/myorg/groups/{workspace}/datasets/{model}/executeQueries",
                  {"queries": [{"query": dax}], "serializerSettings": {"includeNulls": True}})
    return {r["[Key]"]: r["[Value]"] for r in answer["results"][0]["tables"][0]["rows"]}


def compare(service: dict, sql: dict, expected_keys: set[str]) -> list[dict]:
    rows = []
    for key in sorted(expected_keys | service.keys()):
        a, b = service.get(key), sql.get(key)
        ok = a is not None and b is not None and math.isclose(float(a), float(b), rel_tol=TOLERANCE, abs_tol=1e-9)
        rows.append({"check": key, "service": a, "sql": b, "match": ok})
    return rows


def main() -> int:
    workspace = workspace_id()
    model = find(workspace, "SemanticModel", MODEL_NAME)
    if not model:
        raise SystemExit("publish first: python scripts/publish_report.py")
    values = query(workspace, model, (QUERIES / "reconciliation.dax").read_text(encoding="utf-8"))
    headlines = query(workspace, model, (QUERIES / "headlines.dax").read_text(encoding="utf-8"))
    desktop = _flatten(json.loads((ROOT / "reports" / "powerbi_dax_results.json").read_text(encoding="utf-8")))
    stored = json.loads((ROOT / "reports" / "powerbi_headlines.json").read_text(encoding="utf-8"))
    stored = {k: v for k, v in stored.items() if not k.startswith("_")}

    rows = compare(values, sql_values(), set(desktop))
    same_text = {k: headlines.get(k) == stored.get(k) for k in sorted(stored.keys() | headlines.keys())}
    passed, texts = sum(r["match"] for r in rows), sum(same_text.values())
    stamp = f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC"
    lines = [
        "# The published report's numbers against SQL", "",
        f"**{passed} of {len(rows)} values match** (relative tolerance {TOLERANCE:g}), and "
        f"{texts} of {len(same_text)} page headlines read the same as in Power BI Desktop.", "",
        f"Asked from the Direct Lake model in the Fabric service on {stamp}, by `scripts/service_check.py`. "
        "SQL values are recomputed from the DuckDB build.", "",
        "| Check | Fabric service | SQL (DuckDB) | Match |", "| --- | ---: | ---: | :---: |",
    ]
    lines += [f"| {r['check']} | {_fmt(r['service'])} | {_fmt(r['sql'])} | {'yes' if r['match'] else '**NO**'} |"
              for r in rows]
    lines += ["", "## Headlines", "", "| Headline | Fabric service | Same as Desktop |", "| --- | --- | :---: |"]
    lines += [f"| {k} | {headlines.get(k)} | {'yes' if ok else '**NO**'} |" for k, ok in same_text.items()]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "values.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (OUT / "values.json").write_text(
        json.dumps({"_asked": stamp, "values": values, "headlines": headlines}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n")
    print(f"{passed} of {len(rows)} values match SQL; {texts} of {len(same_text)} headlines match Desktop")
    for r in rows:
        if not r["match"]:
            print("  MISMATCH", r)
    for k, ok in same_text.items():
        if not ok:
            print("  HEADLINE", k, "|", headlines.get(k), "|", stored.get(k))
    return 0 if passed == len(rows) and all(same_text.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
