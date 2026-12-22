"""Compile the project for Fabric without a Fabric workspace, then lint the T-SQL.

R2-01 acceptance test: "offline Fabric compile clean". Two steps:

1. dbt compile --target fabric, run in this process with two dbt-fabric methods
   replaced: listing relations returns nothing (as on a first build into an
   empty warehouse, so is_incremental() is false), and opening a connection
   raises. A clean compile therefore also proves no step needed the database.
   Unit tests are left out: dbt reads their input column types from the
   warehouse, and they run on DuckDB in CI. Analyses are left out: they are
   DuckDB queries run by src/retail/insights.py, never on Fabric.

2. Every compiled model and data test is checked for DuckDB-only SQL that T-SQL
   rejects: the constructs the Release 1 models used (interval arithmetic,
   USING joins, bare VARCHAR casts, boolean columns used as conditions...).

A third pass compiles the Type 2 history demo (R2-03), which is disabled unless
--vars '{type2_demo: true}': its delivery view, snapshot query and tests.

A fourth pass renders the release statements (R2-05, macros/release.sql) with
`dbt compile --inline`: the release log, and the promotion batch that replaces
every live table inside one transaction. It is written to release_promotion.sql
and linted like the models.

The first real Fabric run (R2-07) hit errors this script had passed. The ones a
file check can see are now checked too: SET XACT_ABORT, a data test that reads
one of its CTEs from a subquery (cte_in_subquery), and settings dbt-fabric
cannot build with (settings_findings).

This is a compile and a lint, not a run: Fabric can still reject SQL that passes.

Usage:
    python scripts/fabric_compile_offline.py [--out evidence/02_parity/fabric_compile.md]

Exit code 0 when the compile succeeds and the lint finds nothing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET_PATH = ROOT / "target" / "fabric_offline"
INCREMENTAL_PATH = ROOT / "target" / "fabric_offline_incremental"
TYPE2_DEMO_PATH = ROOT / "target" / "fabric_offline_type2_demo"
RELEASE_PATH = ROOT / "target" / "fabric_offline_release"

# Pattern -> why T-SQL (Fabric Warehouse) rejects it.
DUCKDB_ONLY = {
    r"::\s*\w": "`::` cast (use CAST)",
    r"\binterval\b": "INTERVAL arithmetic (use add_days / add_months)",
    r"\bto_(days|months)\s*\(": "DuckDB interval constructor",
    r"\bdatediff\s*\(\s*'": "datediff with a quoted part (T-SQL: datediff(day, ...))",
    r"\bany_value\s*\(": "ANY_VALUE",
    r"\bbool_(or|and)\s*\(": "BOOL_OR / BOOL_AND",
    r"\bfilter\s*\(\s*where\b": "FILTER (WHERE ...) on an aggregate",
    r"\bgroup\s+by\s+all\b": "GROUP BY ALL",
    r"\blimit\s+\d": "LIMIT (T-SQL uses TOP)",
    r"\|\|": "|| concatenation",
    r"\b(range|generate_series)\s*\(": "table function for a number series",
    r"\b(strftime|isodow|timezone|date_trunc|extract)\s*\(": "DuckDB date function",
    r"\b(anti|semi)\s+join\b": "ANTI / SEMI JOIN",
    r"\busing\s*\(": "JOIN ... USING",
    r"\b(date|timestamp)\s+'\d": "typed literal (use CAST('...' AS DATE))",
    r"\bas\s+(varchar|double|timestamp)\s*\)": "DuckDB type name in CAST (VARCHAR alone is VARCHAR(30) in T-SQL)",
    r"\b(qualify|ilike)\b": "QUALIFY / ILIKE",
    r"\bexclude\s*\(": "SELECT * EXCLUDE",
    r"(?<![\w.])(true|false)(?![\w.])": "TRUE / FALSE literal",
    r"\bset\s+xact_abort\b": "SET XACT_ABORT (not in Fabric; use BEGIN TRY / CATCH)",
}

# BIT columns: T-SQL needs `col = 1`, never a bare `col` as a condition.
BOOLEAN_COLUMNS = (
    r"is_merch|is_fuel|is_non_merch|is_orphan_product|is_scored|has_demographics|on_display|in_mailer"
    r"|is_habitual|is_own_brand|in_common_cohort|has_prior_purchase|is_unchanged|treated_flag"
    r"|any_product_prior_\d+d|same_product_prior_\d+d"
)
BARE_BOOLEAN = re.compile(
    rf"\b(where|and|or|not|when|on|having)\s+(\w+\.)?({BOOLEAN_COLUMNS})\b(?!\s*(=|<>|!=|\bis\b|\bin\b))",
    re.IGNORECASE,
)


def strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", " ", sql)


def strip_strings(sql: str) -> str:
    """Blank out string literals so their text is not linted."""
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def lint(sql: str) -> list[str]:
    body = strip_comments(sql)
    findings = []
    code = strip_strings(body)
    for pattern, why in DUCKDB_ONLY.items():
        source = body if "'" in pattern else code
        for m in re.finditer(pattern, source, flags=re.IGNORECASE):
            line = source[: m.start()].count("\n") + 1
            findings.append(f"line {line}: {why}: `{m.group(0).strip()}`")
    for m in BARE_BOOLEAN.finditer(code):
        line = code[: m.start()].count("\n") + 1
        findings.append(f"line {line}: BIT column used as a condition (needs = 1 / = 0): `{m.group(0).strip()}`")
    return findings


def cte_in_subquery(sql: str) -> list[str]:
    """For data tests: CTEs read from a subquery instead of a FROM or JOIN of the query itself.

    dbt puts the whole test inside a CTE of its own, and Fabric then fails such a
    subquery with "Invalid object name '<cte>'". Reading a CTE from another CTE is fine,
    and so is a bracketed half of a UNION or EXCEPT.
    """
    code = strip_strings(strip_comments(sql))
    names = {m.group(1).lower() for m in re.finditer(r"(?:\bwith|,)\s+(\w+)\s+as\s*\(", code, re.IGNORECASE)}
    findings, stack = [], []  # stack: per open bracket, True where a CTE can be read
    tokens = (r"(\b\w+\s+as\s*|\b(?:union(?:\s+all)?|except|intersect)\s*)?\(|\)"
              r"|\b(?:from|join)\s+(\w+)\b(?!\s*\.)")
    for m in re.finditer(tokens, code, re.IGNORECASE):
        token = m.group(0)
        if token == ")":
            stack.pop()
        elif token.endswith("("):
            before = m.group(1).split()[0].lower() if m.group(1) else ""
            is_set_half = before in ("union", "except", "intersect")
            stack.append((not stack or stack[-1]) if is_set_half else before in names)
        elif stack and not stack[-1] and m.group(2).lower() in names:
            line = code[: m.start()].count("\n") + 1
            findings.append(f"line {line}: CTE `{m.group(2)}` read from a subquery (use a join)")
    return findings


def settings_findings(manifest: dict) -> list[str]:
    """Node settings that compile for Fabric but fail when dbt-fabric 1.12 builds with them."""
    findings = []
    for node in manifest["nodes"].values():
        if node["resource_type"] not in ("model", "seed", "snapshot"):
            continue
        config = node["config"]
        if config["materialized"] == "ephemeral":
            findings.append(f"{node['name']}: ephemeral (inlined as a nested CTE; use a view on Fabric)")
        if any((config.get("persist_docs") or {}).values()):
            findings.append(f"{node['name']}: persist_docs (dbt-fabric has no comment macro)")
    return findings


def compile_offline(target_path: Path, mode: str) -> tuple[bool, str]:
    """dbt compile --target fabric with no connection. mode "full" compiles the whole
    project as a first build; "incremental" compiles only the incremental models, as
    if their tables already existed, so their is_incremental() branch (the
    replace_window filter) is compiled and linted too; "type2_demo" compiles the
    R2-03 demo with the demo switched on."""
    from dbt.adapters.fabric.fabric_adapter import FabricAdapter
    from dbt.adapters.fabric.fabric_connection_manager import FabricConnectionManager
    from dbt.cli.main import dbtRunner

    def no_connection(cls, connection):  # noqa: ARG001
        raise RuntimeError("offline compile tried to open a Fabric connection")

    def existing_table(self, database, schema, identifier):
        return self.Relation.create(database=database, schema=schema, identifier=identifier, type="table")

    FabricConnectionManager.open = classmethod(no_connection)
    FabricAdapter.list_relations_without_caching = lambda self, schema_relation: []  # noqa: ARG005
    if mode == "incremental":
        FabricAdapter.get_relation = existing_table

    selection = {
        "full": ["--exclude", "resource_type:unit_test", "resource_type:analysis"],
        "incremental": ["--select", "config.materialized:incremental"],
        "type2_demo": ["--select", "tag:type2_demo", "--vars", '{"type2_demo": true}'],
        "release": ["--inline", "{{ release_sql_preview(fault_after=3) }}"],
    }[mode]
    args = [
        "compile", "--target", "fabric", "--target-path", str(target_path),
        "--project-dir", str(ROOT), "--profiles-dir", str(ROOT),
        *selection, "--no-populate-cache", "--quiet",
    ]
    result = dbtRunner().invoke(args)
    if result.success and mode == "release":
        sql = result.result.results[0].node.compiled_code
        (target_path / "release_promotion.sql").write_text(sql, encoding="utf-8")
    if result.success:
        return True, ""
    return False, str(result.exception or "dbt compile failed; see the dbt log")


def compiled_nodes(target_path: Path = TARGET_PATH) -> dict[Path, str]:
    """Compiled SQL file -> kind (model, incremental or ephemeral model, snapshot or test), from the manifest."""
    manifest = json.loads((target_path / "manifest.json").read_text(encoding="utf-8"))
    nodes = {}
    for node in manifest["nodes"].values():
        if node["resource_type"] in ("model", "test", "snapshot") and node.get("compiled_path"):
            path = Path(node["compiled_path"])
            kind = node["resource_type"]
            if kind == "model" and node["config"]["materialized"] in ("incremental", "ephemeral"):
                kind = node["config"]["materialized"] + " model"
            nodes[path if path.is_absolute() else ROOT / path] = kind
    return nodes


def release_tables(target_path: Path) -> int:
    sql = (target_path / "release_promotion.sql").read_text(encoding="utf-8")
    return len(re.findall(r"^\s*create table ", sql, flags=re.MULTILINE | re.IGNORECASE)) - 1  # minus release_log


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="write the summary as markdown to this file")
    args = parser.parse_args()

    lines = ["# Offline Fabric compile", ""]
    passes = [("first build", TARGET_PATH, "full"), ("incremental run", INCREMENTAL_PATH, "incremental"),
              ("Type 2 demo", TYPE2_DEMO_PATH, "type2_demo"), ("release promotion", RELEASE_PATH, "release")]
    clean = True
    for label, target_path, mode in passes:
        ok, error = compile_offline(target_path, mode)
        if not ok:
            lines += [f"Compile ({label}): **failed**: {error}", ""]
            print("\n".join(lines))
            return 1
        if mode == "release":
            nodes = {target_path / "release_promotion.sql": "release"}
        else:
            nodes = compiled_nodes(target_path)
        kinds = Counter(nodes.values())
        problems = {p: lint(p.read_text(encoding="utf-8"))
                    + (cte_in_subquery(p.read_text(encoding="utf-8")) if nodes[p] == "test" else [])
                    for p in sorted(nodes)}
        if mode == "full":
            manifest = target_path / "manifest.json"
            problems[manifest] = settings_findings(json.loads(manifest.read_text(encoding="utf-8")))
        problems = {p: f for p, f in problems.items() if f}
        clean &= not problems
        models = kinds["model"] + kinds["incremental model"] + kinds["ephemeral model"]
        what = {
            "full": f"{models} models and {kinds['test']} data tests",
            "incremental": f"the {kinds['incremental model']} incremental models with their tables "
                           "treated as existing, so is_incremental() is true",
            "type2_demo": f"the demo's {models} model, {kinds['snapshot']} snapshot and {kinds['test']} data tests "
                          "with --vars type2_demo: true",
            "release": "the release log and the promotion batch ({} tables replaced in one transaction, "
                       "with the rehearsal fault after 3)",
        }[mode]
        if mode == "release":
            what = what.format(release_tables(target_path))
        lines += [
            f"Compile ({label}): **passed**, {what}, `--target fabric`, no connection opened.",
            f"T-SQL lint ({label}): **{'clean' if not problems else f'{sum(map(len, problems.values()))} findings'}** "
            f"({len(DUCKDB_ONLY) + 1} DuckDB-only patterns, {len(nodes)} files).",
            "",
        ]
        for path, findings in problems.items():
            lines.append(f"- `{path.relative_to(target_path).as_posix()}`")
            lines += [f"  - {f}" for f in findings]
    report = "\n".join(lines) + "\n"
    print(report)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
    return 0 if clean else 1


if __name__ == "__main__":
    sys.exit(main())
