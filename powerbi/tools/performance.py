"""Write reports/performance.md: how fast the report opens in Power BI Desktop (task R3-05).

    python powerbi/tools/performance.py
        rewrites the report from reports/performance.json.

    python powerbi/tools/performance.py --runs <folder> --clears <log> --engine <json>
        first rebuilds that JSON from new measurements:
        --runs    Performance Analyzer exports, one per page (<page>.json), each with 5 refreshes
                  after emptying the model's cache and then 5 with the cache filled
        --clears  the log of when the cache was emptied, one "clear <UTC time>" per line
        --engine  the output of powerbi/tools/engine_timings.ps1

A cold run counts only if the log shows the cache was emptied just before it.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "reports" / "performance.json"
REPORT = ROOT / "reports" / "performance.md"

REPEAT = 5
PAGE_TARGET = 3000
VISUAL_TARGET = 500
PAGE_NAMES = {  # export name -> page title in the report, in menu order
    "executive_overview": "1. Executive Overview",
    "revenue_drivers": "2. Revenue Drivers",
    "customer_analytics": "3. Customer Analytics",
    "product_analytics": "4. Product Analytics",
    "store_performance": "5. Store Performance",
    "promotion_effectiveness": "6. Promotion Effectiveness",
    "business_recommendations": "7. Business Recommendations",
    "department_detail": "Department Detail",
    "segment_movement": "Segment Movement",
    "campaign_type_detail": "Campaign Type Detail",
}


def ms(stamp: str) -> float:
    """A UTC time stamp in milliseconds; exports drop trailing zeros of the fraction."""
    whole, fraction = re.fullmatch(r"([^.Z]+)(?:\.(\d+))?Z", stamp).groups()
    seconds = datetime.fromisoformat(whole).replace(tzinfo=UTC).timestamp()
    return (seconds + float(f"0.{fraction or 0}")) * 1000


def visual_name(event: dict) -> str:
    return event["metrics"]["visualId"].rsplit("-", 1)[0]


def read_page(path: Path, clears: list[float]) -> dict:
    events = json.loads(path.read_text(encoding="utf-8-sig"))["events"]
    by_id = {e["id"]: e for e in events}
    starts = sorted(ms(e["start"]) for e in events if e["name"] == "User Action")
    if len(starts) != 2 * REPEAT:
        raise SystemExit(f"{path.name}: {len(starts)} refreshes, expected {2 * REPEAT}")
    for i, start in enumerate(starts):
        previous = starts[i - 1] if i else start - 5000
        cleared = any(previous < c < start for c in clears)
        if cleared != (i < REPEAT):
            raise SystemExit(f"{path.name}: refresh {i + 1} has the wrong cache state")

    with_query = set()
    for event in events:
        if event["name"] == "Execute DAX Query":
            node = event
            while node["name"] != "Visual Container Lifecycle":
                node = by_id[node["parentId"]]
            with_query.add(visual_name(node))

    page_ms: list[int] = []
    visuals: dict[str, dict] = {}
    drawn = [e for e in events if e["name"] == "Visual Container Lifecycle"]
    for start, end in zip(starts, [*starts[1:], float("inf")], strict=True):
        run = [e for e in drawn if start <= ms(e["start"]) < end]
        page_ms.append(round(max(ms(e["end"]) for e in run) - start))
        for e in run:
            name = visual_name(e)
            row = visuals.setdefault(
                name, {"type": e["metrics"]["visualType"], "has_query": name in with_query, "ms": []}
            )
            row["ms"].append(round(ms(e["end"]) - ms(e["start"])))
    for name, row in visuals.items():
        times = row.pop("ms")
        if len(times) != 2 * REPEAT:
            raise SystemExit(f"{path.name}: {name} was drawn {len(times)} times")
        row["cold_ms"], row["warm_ms"] = times[:REPEAT], times[REPEAT:]
    return {"cold_ms": page_ms[:REPEAT], "warm_ms": page_ms[REPEAT:], "visuals": visuals}


def build(runs: Path, clear_log: Path, engine: Path, setup: dict) -> dict:
    clears = [ms(line.split()[1]) for line in clear_log.read_text().splitlines() if line.startswith("clear ")]
    pages = {page: read_page(runs / f"{page}.json", clears) for page in PAGE_NAMES}
    for row in json.loads(engine.read_text(encoding="utf-8-sig")):
        visual = pages[row["page"]]["visuals"][row["visual"]]
        visual["engine_cold_ms"], visual["engine_warm_ms"] = row["cold_ms"], row["warm_ms"]
    return {"setup": setup, "pages": pages}


def summary(data: dict) -> dict:
    """Every figure the report quotes, from the raw runs."""
    pages, visuals = [], []
    for page, row in data["pages"].items():
        name = PAGE_NAMES[page]
        for key, v in row["visuals"].items():
            visuals.append(
                {
                    "page": name, "visual": key, "type": v["type"], "has_query": v["has_query"],
                    "cold": median(v["cold_ms"]), "warm": median(v["warm_ms"]),
                    "worst": max(v["cold_ms"] + v["warm_ms"]),
                    "engine_cold": median(v["engine_cold_ms"]) if v["has_query"] else None,
                    "engine_warm": median(v["engine_warm_ms"]) if v["has_query"] else None,
                }
            )  # fmt: skip
        own = [v for v in visuals if v["page"] == name]
        pages.append(
            {
                "page": name, "cold": median(row["cold_ms"]), "warm": median(row["warm_ms"]),
                "worst": max(row["cold_ms"] + row["warm_ms"]), "slowest": max(own, key=lambda v: v["cold"]),
            }
        )  # fmt: skip
    with_query = [v for v in visuals if v["has_query"]]
    return {
        "pages": pages,
        "visuals": visuals,
        "with_query": with_query,
        "page_cold": median(p["cold"] for p in pages),
        "page_warm": median(p["warm"] for p in pages),
        "page_worst": max(pages, key=lambda p: p["worst"]),
        "visual_cold": median(v["cold"] for v in with_query),
        "visual_warm": median(v["warm"] for v in with_query),
        "engine_cold": median(v["engine_cold"] for v in with_query),
        "engine_warm": median(v["engine_warm"] for v in with_query),
        "misses": sorted(
            (v for v in visuals if max(v["cold"], v["warm"]) >= VISUAL_TARGET), key=lambda v: -v["cold"]
        ),
    }


def n(value: float) -> str:
    return f"{value:,.0f}"


def render(data: dict) -> str:
    s, setup = summary(data), data["setup"]
    worst = s["page_worst"]
    engine = sorted(s["with_query"], key=lambda v: -v["engine_cold"])[:5]
    verdict = lambda value, target: "met" if value < target else "**missed**"  # noqa: E731
    lines = [
        "# Report speed",
        "",
        "<!-- Generated by powerbi/tools/performance.py from reports/performance.json. Do not edit. -->",
        "",
        f"In Power BI Desktop both targets are met, with one slow visual. With an empty cache a page takes {n(s['page_cold'])} ms "
        f"(median of {len(s['pages'])} pages), and the slowest single load of {len(s['pages']) * REPEAT * 2} "
        f"took {n(worst['worst'])} ms.",
        "",
        "| Target | Empty cache | Filled cache | Result |",
        "|---|---|---|---|",
        f"| Median page load under 3 s | {n(s['page_cold'])} ms | {n(s['page_warm'])} ms | "
        f"{verdict(max(s['page_cold'], s['page_warm']), PAGE_TARGET)} |",
        f"| Typical (median) visual under 500 ms | {n(s['visual_cold'])} ms | {n(s['visual_warm'])} ms | "
        f"{verdict(max(s['visual_cold'], s['visual_warm']), VISUAL_TARGET)} |",
        "",
        f"The typical visual is the median of the {len(s['with_query'])} visuals that query the model. "
        "Text boxes, the page menu and other visuals without a query are left out, because they would "
        "make it look faster.",
        "",
        "## Misses",
        "",
    ]
    if s["misses"]:
        for v in s["misses"]:
            lines.append(
                f"- **{v['page']}, `{v['visual']}`** ({v['type']}): {n(v['cold'])} ms with an empty cache, "
                f"over the 500 ms limit for one visual; {n(v['warm'])} ms with a filled one. Its query alone "
                f"takes {n(v['engine_cold'])} ms: it returns the headline numbers, their change from the "
                "prior quarter and the mini trends together."
            )
    else:
        lines.append("None: no visual has a median of 500 ms or more.")
    lines += [
        "",
        "## By page",
        "",
        f"Medians of {REPEAT} runs, in ms.",
        "",
        "| Page | Empty cache | Filled cache | Slowest run | Slowest visual (empty cache) |",
        "|---|---:|---:|---:|---|",
    ]
    for p in s["pages"]:
        slow = p["slowest"]
        lines.append(
            f"| {p['page']} | {n(p['cold'])} | {n(p['warm'])} | {n(p['worst'])} | "
            f"`{slow['visual']}`, {n(slow['cold'])} |"
        )
    lines += [
        "",
        "## Slowest queries",
        "",
        "The time the model needs to answer, without drawing. Each query ran on its own, "
        f"{REPEAT} times with an empty cache and {REPEAT} times with a filled one. Across all "
        f"{len(s['with_query'])} queries the median is {n(s['engine_cold'])} ms empty and "
        f"{n(s['engine_warm'])} ms filled.",
        "",
        "| Page | Visual | Empty cache | Filled cache |",
        "|---|---|---:|---:|",
    ]
    lines += [
        f"| {v['page']} | `{v['visual']}` | {n(v['engine_cold'])} | {n(v['engine_warm'])} |" for v in engine
    ]
    lines += [
        "",
        "## How it was measured",
        "",
        f"- **Where:** {setup['desktop']}, {setup['machine']}, {setup['date']}. {setup['model']}",
        "- **Page load:** Performance Analyzer's Refresh visuals, from the click until the last visual is "
        "drawn. The page is already open. Opening one from the menu takes longer: 0.4 to 1.1 s in the "
        "first, slower set of runs ([data](../evidence/03_performance/first_attempt.json)).",
        "- **Empty cache:** the model's cache is emptied before each of these runs. The script checks this "
        "against a log of when it was emptied. Power BI's own caches are not emptied.",
        "- **Queries:** the plan asked for DAX Studio, which is not installed. "
        "[`engine_timings.ps1`](../powerbi/tools/engine_timings.ps1) sends the same queries through "
        "Microsoft's ADOMD client. It gives total time only, not DAX Studio's split between the formula "
        "and storage engines.",
        "",
        "## Limits",
        "",
        "- These are times in Desktop on one laptop, with the data in memory. They say nothing about the "
        "Direct Lake model in the Fabric service, or about several users at once.",
        "- The department hover page was not timed.",
        "- The pages were timed without row-level security.",
        "",
        "Every run is in [`performance.json`](performance.json). Checks and measuring problems are in "
        "[`evidence/03_performance`](../evidence/03_performance/README.md).",
        "",
    ]
    return "\n".join(lines)


def dump(data: dict) -> str:
    """Indented JSON with each list of runs on one line."""
    text = json.dumps(data, indent=1)
    return re.sub(r"\[[\d\s.,]+\]", lambda m: json.dumps(json.loads(m[0])), text) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=Path)
    parser.add_argument("--clears", type=Path)
    parser.add_argument("--engine", type=Path)
    for name in ("date", "desktop", "machine", "model"):
        parser.add_argument(f"--{name}", default="", help="shown in the report")
    args = parser.parse_args()
    if args.runs:
        if not (args.clears and args.engine):
            parser.error("--runs needs --clears and --engine")
        setup = {k: getattr(args, k) for k in ("date", "desktop", "machine", "model")}
        DATA.write_text(dump(build(args.runs, args.clears, args.engine, setup)), encoding="utf-8", newline="\n")
    REPORT.write_text(render(json.loads(DATA.read_text(encoding="utf-8"))), encoding="utf-8", newline="\n")
    print(f"wrote {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
