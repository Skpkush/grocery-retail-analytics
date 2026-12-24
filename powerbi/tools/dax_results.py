"""Write reports/powerbi_dax_results.json from a run of powerbi/queries/reconciliation.dax.

The query returns one (Key, Value) row per reconciled value; keys are paths such
as "department/GROCERY/Net Sales". Save the query result as JSON (the shape the
Power BI modeling MCP server and the XMLA endpoint return: {"rows": [{"[Key]": ..,
"[Value]": ..}]}) and run:

    python powerbi/tools/dax_results.py <result.json> --source "<model, tool, date>"

The groups and their order follow the existing JSON, so a re-run changes only
values. `python -m retail.reconcile` then compares every value with SQL.

`--headlines` stores a run of powerbi/queries/headlines.dax (the page headlines, as text)
in reports/powerbi_headlines.json instead.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "reports" / "powerbi_dax_results.json"
HEADLINES = ROOT / "reports" / "powerbi_headlines.json"


def nest(rows: list[dict]) -> dict:
    tree: dict = {}
    for row in rows:
        key, value = row.get("[Key]", row.get("Key")), row.get("[Value]", row.get("Value"))
        *groups, leaf = key.split("/")
        # Segment and department names can contain "/" ("4. New / occasional"): the group is
        # the first part, the measure the last, and everything between is the member name.
        node = tree.setdefault(groups[0], {})
        if len(groups) > 1:
            node = node.setdefault("/".join(groups[1:]), {})
        node[leaf] = int(value) if float(value).is_integer() else value  # counts come back as doubles
    return tree


def ordered(new: dict, old: dict) -> dict:
    """`new` in the order of `old`; keys only in `new` go last."""
    if not isinstance(new, dict):
        return new
    keys = [k for k in old if k in new] + [k for k in new if k not in old]
    return {k: ordered(new[k], old.get(k, {}) if isinstance(old, dict) else {}) for k in keys}


def dump(data: dict) -> str:
    """Two levels indented, deeper levels inline: the layout the file has always had."""
    lines = ["{"]
    items = list(data.items())
    for i, (k, v) in enumerate(items):
        comma = "," if i < len(items) - 1 else ""
        if not isinstance(v, dict):
            lines.append(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}{comma}")
            continue
        lines.append(f"  {json.dumps(k)}: {{")
        inner = list(v.items())
        for j, (k2, v2) in enumerate(inner):
            c2 = "," if j < len(inner) - 1 else ""
            lines.append(f"    {json.dumps(k2, ensure_ascii=False)}: {json.dumps(v2, ensure_ascii=False)}{c2}")
        lines.append(f"  }}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", type=Path)
    parser.add_argument("--source", required=True, help="which model, tool and date produced the result")
    parser.add_argument("--headlines", action="store_true", help="the result is from headlines.dax")
    args = parser.parse_args()
    rows = json.loads(args.result.read_text(encoding="utf-8"))
    rows = rows["rows"] if isinstance(rows, dict) else rows
    if args.headlines:
        data = {"_about": f"Page headlines returned by {args.source}, from powerbi/queries/headlines.dax."}
        data |= {r["[Key]"]: r["[Value]"] for r in rows}
        HEADLINES.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"Wrote {len(rows)} headlines to {HEADLINES.relative_to(ROOT)}")
        return 0
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    data = {"_about": f"DAX measure values returned by {args.source}, from "
                      "powerbi/queries/reconciliation.dax. Compared with SQL by `python -m retail.reconcile`."}
    data |= ordered(nest(rows), {k: v for k, v in old.items() if not k.startswith("_")})
    OUT.write_text(dump(data), encoding="utf-8", newline="\n")
    print(f"Wrote {len(rows)} values to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
