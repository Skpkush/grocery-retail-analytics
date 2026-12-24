"""Replay the R2-03 Type 2 history demo and check it.

DEMO, NOT REAL HISTORY. The 2017 household survey was published once. This
script plays three deliveries of it into a dbt snapshot: the published survey,
then two deliveries of invented changes (seeds/type2_demo/). It then checks the
Type 2 history that results.

  1. Drop the snapshot (dbt run-operation type2_demo_reset).
  2. For deliveries 1, 2, 3 and 3 again: build the demo seed, the delivery view
     and the snapshot, and run their tests (`dbt build --select tag:type2_demo`).
     The tests include no overlapping or gapped ranges per household, one
     current version each, and an as-of join that gives every trip at most one
     version.
  3. After each delivery, count the versions. Each count must match what the
     changes imply, and replaying delivery 3 must add nothing.
  4. Re-parse with the demo off, so target/manifest.json is the ordinary one.

Run after `dbt build` (the demo reads stg households and fct_sales):

    python scripts/type2_demo.py [--target ci] [--out evidence/02_type2/type2_demo.md]

Nothing in reports/, the app or Power BI reads the demo.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGES = ROOT / "seeds" / "type2_demo" / "type2_demo_household_changes.csv"
SNAPSHOT = "snap_household_history_demo"


class Dbt:
    def __init__(self, target: str | None) -> None:
        os.chdir(ROOT)
        from dbt.cli.main import dbtRunner

        self.runner = dbtRunner()
        self.target = ["--target", target] if target else []

    def invoke(self, args: list[str], delivery: int | None = None):
        variables = {"type2_demo": True}
        if delivery is not None:
            variables["type2_demo_delivery"] = delivery
        result = self.runner.invoke([*args, *self.target, "--vars", json.dumps(variables)])
        if not result.success:
            raise SystemExit(f"dbt {' '.join(args)} failed (delivery {delivery}): {result.exception or ''}")
        return result

    def restore_default_manifest(self) -> None:
        """Re-parse for the default target with the demo off, so target/manifest.json
        (read by the docs, the brief and MetricFlow) describes the ordinary project."""
        if not self.runner.invoke(["parse", "--quiet"]).success:
            raise SystemExit("dbt parse failed")

    def query(self, sql: str) -> list[dict]:
        result = self.invoke(["show", "--inline", sql, "--limit", "-1", "--quiet"])
        table = result.result.results[0].agate_table
        return [dict(zip(table.column_names, row, strict=True)) for row in table.rows]


def expected_versions(surveyed: int) -> dict[int, int]:
    """Rows in the snapshot after each delivery, from the changes file."""
    import csv

    rows = list(csv.DictReader(CHANGES.open(encoding="utf-8")))
    counts, total = {}, surveyed
    for delivery in (1, 2, 3):
        # Every change adds one version: a new one for a changed household, or the
        # first for a household surveyed later.
        total += sum(int(r["delivery"]) == delivery for r in rows)
        counts[delivery] = total
    return counts


def fmt_ts(value) -> str:
    return str(value)[:10]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", help="dbt target (default: the profile's default)")
    parser.add_argument("--out", type=Path, help="write the report as markdown to this file")
    args = parser.parse_args()

    dbt = Dbt(args.target)
    dbt.invoke(["run-operation", "type2_demo_reset"])
    surveyed = int(dbt.query("select count(*) as n from {{ ref('stg_completejourney__households') }}")[0]["n"])
    expected = expected_versions(surveyed)

    steps, ok = [], True
    for label, delivery in (("1", 1), ("2", 2), ("3", 3), ("3 again", 3)):
        build = dbt.invoke(["build", "--select", "tag:type2_demo"], delivery)
        statuses = [str(r.status) for r in build.result.results]
        stats = dbt.query(
            "select count(*) as versions, count(distinct household_id) as households, "
            "sum(case when valid_to = cast('9999-12-31' as {{ timestamp_type() }}) then 1 else 0 end) as current_versions "
            f"from {{{{ ref('{SNAPSHOT}') }}}}")[0]
        want = expected[delivery]
        good = int(stats["versions"]) == want and all(s in ("success", "pass") for s in statuses)
        ok &= good
        steps.append((label, int(stats["households"]), int(stats["versions"]), want,
                      int(stats["current_versions"]), len(statuses), good))

    changed = dbt.query(
        "select household_id, valid_from, valid_to, income, income_band, home_ownership, marital_status, "
        "household_size, change_note "
        f"from {{{{ ref('{SNAPSHOT}') }}}} "
        "where household_id in (select household_id from {{ ref('type2_demo_household_changes') }}) "
        "order by household_id, valid_from")
    as_of = dbt.query(
        "select v.household_id, v.income_band, cast(v.valid_from as date) as valid_from, "
        "cast(v.valid_to as date) as valid_to, count(*) as lines, round(sum(s.sales_value), 2) as sales "
        "from {{ ref('fct_sales') }} as s "
        f"inner join {{{{ ref('{SNAPSHOT}') }}}} as v "
        "on v.household_id = s.household_id "
        "and v.valid_from <= cast(s.business_date as {{ timestamp_type() }}) "
        "and cast(s.business_date as {{ timestamp_type() }}) < v.valid_to "
        "where s.household_id in ('109', '1235') and s.is_merch = 1 "
        "group by v.household_id, v.income_band, v.valid_from, v.valid_to "
        "order by v.household_id, v.valid_from")
    before_survey = dbt.query(
        "select count(*) as lines from {{ ref('fct_sales') }} "
        "where household_id = '1235' and is_merch = 1 and business_date < cast('2017-05-01' as date)")[0]["lines"]

    lines = [
        "# Type 2 history demo (R2-03): DEMO, NOT REAL HISTORY",
        "",
        "The 2017 survey was published once. Deliveries 2 and 3 apply invented changes from",
        "`seeds/type2_demo/type2_demo_household_changes.csv` to real households in the CI sample.",
        "Nothing in reports/, the app or Power BI reads this.",
        "",
        f"Target: `{args.target or 'default'}`. Result: **{'passed' if ok else 'FAILED'}**.",
        "",
        "## Versions after each delivery",
        "",
        "| Delivery | Households | Versions | Expected | Current versions | dbt nodes (all pass) | OK |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for label, households, versions, want, current, nodes, good in steps:
        lines.append(f"| {label} | {households:,} | {versions:,} | {want:,} | {current:,} | {nodes} | "
                     f"{'yes' if good else 'NO'} |")
    lines += [
        "",
        "Each build runs the demo's tests: ranges neither overlap nor leave gaps per household",
        "(`dbt_utils.mutually_exclusive_ranges`, gaps not allowed), (household, valid_from) is unique,",
        "every household has one current version, and the as-of join matches every trip to at most one",
        "version (exactly one once the household is surveyed). Replaying delivery 3 adds no version.",
        "",
        "## History of the households the demo changes",
        "",
        "| Household | valid_from | valid_to | Income | Band | Home | Marital | Size | Change |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in changed:
        lines.append(f"| {r['household_id']} | {fmt_ts(r['valid_from'])} | {fmt_ts(r['valid_to'])} | {r['income']} | "
                     f"{r['income_band']} | {r['home_ownership']} | {r['marital_status']} | "
                     f"{r['household_size']} | {r['change_note']} |")
    lines += [
        "",
        "## As-of join: each trip takes the version valid on its date",
        "",
        "Merchandise lines and sales of households 109 and 1235 by the version in force on the",
        "trip date (valid_from <= business_date < valid_to).",
        "",
        "| Household | Band | valid_from | valid_to | Lines | Sales |",
        "|---|---|---|---|---:|---:|",
    ]
    for r in as_of:
        lines.append(f"| {r['household_id']} | {r['income_band']} | {fmt_ts(r['valid_from'])} | "
                     f"{fmt_ts(r['valid_to'])} | {int(r['lines']):,} | {float(r['sales']):,.2f} |")
    lines += [
        "",
        f"Household 1235 has {int(before_survey):,} merchandise lines before its first version "
        "(2017-05-01): they match no version, as a household not yet surveyed should.",
    ]
    report = "\n".join(lines) + "\n"
    print(report)
    dbt.restore_default_manifest()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
