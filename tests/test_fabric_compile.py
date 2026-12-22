"""R2-01: cross-database macros and the offline Fabric compile check.

Fast checks only. The full offline compile runs in the dbt workflow
(scripts/fabric_compile_offline.py) and the DuckDB parity against the Release 1
baseline is in evidence/02_parity/.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fabric_compile_offline import cte_in_subquery, lint, settings_findings  # noqa: E402

MACROS = (ROOT / "macros" / "cross_database.sql").read_text(encoding="utf-8")


def macro_names(prefix: str) -> set[str]:
    return set(re.findall(rf"macro {prefix}__(\w+)\(", MACROS))


def test_every_cross_database_macro_has_both_engines() -> None:
    duckdb, fabric = macro_names("duckdb"), macro_names("fabric")
    assert duckdb, "no duckdb__ macros found"
    assert duckdb == fabric
    # No default__: a third engine must fail to compile, not silently get DuckDB SQL.
    assert not macro_names("default")


def test_every_dispatcher_has_implementations() -> None:
    dispatchers = set(re.findall(r"adapter\.dispatch\('(\w+)'\)", MACROS))
    assert dispatchers == macro_names("duckdb")


@pytest.mark.parametrize(
    "duckdb_sql",
    [
        "select x - interval 3 day from t",
        "select x + to_days(cast(3 as integer)) from t",
        "select datediff('day', a, b) from t",
        "select any_value(a) from t",
        "select bool_or(a <> '0') from t",
        "select min(a) filter (where a <> '0') from t",
        "select a, count(*) from t group by all",
        "select a from t order by a limit 40",
        "select a || b from t",
        "select n from range(2, 53)",
        "select strftime(d, '%b %Y') from t",
        "select timezone('UTC', ts) from t",
        "select * from a anti join b using (k)",
        "select * from a join b using (k)",
        "select date '2017-01-01'",
        "select cast(a as varchar) from t",
        "select cast(a as double) from t",
        "select coalesce(a, false) from t",
        "select a::int from t",
        "select * from t where is_merch",
        "select * from t where not is_fuel",
        "select case when s.is_scored then 1 end from t as s",
        "set xact_abort on; begin transaction; commit transaction",
    ],
)
def test_lint_flags_duckdb_only_sql(duckdb_sql: str) -> None:
    assert lint(duckdb_sql), duckdb_sql


@pytest.mark.parametrize(
    "tsql",
    [
        "select dateadd(day, -3, x) from t",
        "select datediff(day, a, b) from t",
        "select min(a) from t",
        "select cast(max(case when a <> '0' then 1 when not (a <> '0') then 0 end) as bit) from t",
        "select concat(a, ' to ', b) from t",
        "select cast(a as varchar(8000)) from t",
        "select cast(a as float) from t",
        "select cast('2017-01-01' as date)",
        "select * from t where (is_merch = 1)",
        "select * from t where is_fuel = 0 and is_scored = 1",
        "select 'false' as label, 'a || b' as text from t",  # strings are not linted
        "-- a comment with interval and using (x)\nselect 1",
    ],
)
def test_lint_passes_tsql(tsql: str) -> None:
    assert lint(tsql) == [], tsql


# The next four hold what the first Fabric run (R2-07) rejected.
@pytest.mark.parametrize("sql", [
    "with a as (select 1 as x), b as (select 2 as x) select x from a where not exists (select 1 from b where b.x = a.x)",
    "with a as (select 1 as x), c as (select (select count(*) from a as f where f.x > 0) as n from t) select * from c",
])
def test_a_data_test_must_not_read_a_cte_from_a_subquery(sql: str) -> None:
    assert len(cte_in_subquery(sql)) == 1


@pytest.mark.parametrize("sql", [
    "with a as (select 1 as x), b as (select x from a) select a.x from a left join b on b.x = a.x where b.x is null",
    "with a as (select count(*) as n, cast(max(x) as int) as m from t) select n from a union all select m from a",
    "select x from t where not exists (select 1 from db.sch.a as a where a.x = t.x)",
    "with a as (select 1 as x), b as (select 2 as x) select x from a union all (select x from b except select x from a)",
])
def test_ordinary_cte_reads_pass(sql: str) -> None:
    assert cte_in_subquery(sql) == []


def test_settings_dbt_fabric_cannot_build() -> None:
    def manifest(**config):
        return {"nodes": {"model.p.m": {"resource_type": "model", "name": "m", "config": config}}}

    assert settings_findings(manifest(materialized="ephemeral", persist_docs={}))
    assert settings_findings(manifest(materialized="table", persist_docs={"relation": True, "columns": False}))
    assert settings_findings(manifest(materialized="view", persist_docs={"relation": False, "columns": False})) == []


def test_fabric_freshness_query_names_its_column() -> None:
    macro = (ROOT / "macros" / "landed_at.sql").read_text(encoding="utf-8")
    assert "select max(landed_at) as landed_at" in macro[macro.index("fabric__landed_at_query"):]


def test_profiles_hold_no_credentials() -> None:
    """The Fabric target reads every connection detail from environment variables."""
    profiles = (ROOT / "profiles.yml").read_text(encoding="utf-8")
    fabric = profiles[profiles.index("    fabric:"):]
    for key in ("server", "database", "schema", "authentication", "tenant_id", "client_id", "client_secret"):
        line = next(line for line in fabric.splitlines() if line.strip().startswith(key + ":"))
        assert "env_var(" in line, line
    assert "env_var('DBT_ENV_SECRET_FABRIC_CLIENT_SECRET'" in fabric
