"""F10 (R3-03): row-level security by store.

A user mapped to one store, a user mapped to several stores and an unmapped user see no
out-of-scope rows, drill-through included. The live check is reports/rls_results.json (one DAX
query per user in Power BI Desktop) against SQL; the offline checks keep the role, the test
roles, the queries and the model's filter paths from drifting apart.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys

import pytest
from conftest import ROOT, requires_warehouse

from retail import rls_check

DEFINITION = ROOT / "powerbi" / "Retail_Analytics.SemanticModel" / "definition"
DL_DEFINITION = ROOT / "powerbi" / "Retail_Analytics_DirectLake.SemanticModel" / "definition"
SCOPED_RUNS = ["one store", "several stores", "unmapped", "unmapped (real role, Windows account)"]
# Every data table is scoped by the role (through Store or Household), a shared list, a national
# estimate, or the mapping itself. A new table must be placed in one of these.
STORE_SCOPED = {"Store", "Sales"}
HOUSEHOLD_SCOPED = {"Household", "Coupon Redemptions", "Campaign Targets", "RFM Migration", "Sales"}
SHARED = {"Product", "Date", "Campaign"}
NATIONAL = {"Promotion Lift", "Campaign Tests", "Basket Affinity"}
DAX_DEFINED = {"Time Comparison", "Metric"}
MAPPING = {"Store Access"}


def _filter_matrix():
    spec = importlib.util.spec_from_file_location("filter_matrix", ROOT / "powerbi" / "tools" / "filter_matrix.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["filter_matrix"] = module
    spec.loader.exec_module(module)
    return module


def _role(name: str, definition=DEFINITION) -> str:
    return (definition / "roles" / f"{name}.tmdl").read_text(encoding="utf-8").replace("\r\n", "\n")


def test_store_scope_role_filters_store_household_and_the_mapping():
    filters = rls_check.role_filters()
    assert set(filters) == {"Store", "Store Access", "Household"}
    for table, expression in filters.items():
        assert rls_check.IDENTITY in expression, table  # dynamic: no user is written into the role
        assert "@" not in expression, table
    assert "modelPermission: read" in _role("Store Scope")
    assert "tablePermission" not in _role("National")
    model = (DEFINITION / "model.tmdl").read_text(encoding="utf-8")
    assert "ref role 'Store Scope'" in model and "ref role National" in model


def test_direct_lake_model_has_the_same_roles():
    for name in ["Store Scope", "National"]:
        assert _role(name, DL_DEFINITION) == _role(name)


def test_test_roles_differ_from_the_real_role_only_by_the_user():
    stored = json.loads((ROOT / "reports" / "rls" / "roles.json").read_text(encoding="utf-8"))
    assert stored["test_roles"] == rls_check.test_roles()
    real = rls_check.role_filters()
    for label, upn in rls_check.USERS.items():
        role = stored["test_roles"][f"F10 {label}"]
        assert set(role) == set(real)
        for table, expression in role.items():
            assert expression.replace(json.dumps(upn), rls_check.IDENTITY) == real[table]


def test_mapping_is_synthetic_and_covers_the_three_cases():
    with rls_check.MAPPING.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert all(r["user_principal_name"].endswith("@retail-demo.example") for r in rows)  # reserved domain
    mapping = rls_check.mapping()
    assert len(mapping[rls_check.USERS["one store"]]) == 1
    assert len(mapping[rls_check.USERS["several stores"]]) > 1
    assert rls_check.USERS["unmapped"] not in mapping


def test_every_table_is_scoped_shared_or_national():
    fm = _filter_matrix()
    rels, tables = fm.relationships(), fm.tables()
    assert not any(r.both_directions for r in rels)
    assert set(fm.paths(rels, "Store")) == STORE_SCOPED - {"Store"}
    assert set(fm.paths(rels, "Household")) == HOUSEHOLD_SCOPED - {"Household"}
    assert set(tables) == STORE_SCOPED | HOUSEHOLD_SCOPED | SHARED | NATIONAL | DAX_DEFINED | MAPPING
    # The tables the role does not scope hold no store or household key.
    for name in SHARED | NATIONAL:
        text = (DEFINITION / "tables" / f"{name}.tmdl").read_text(encoding="utf-8")
        assert not re.search(r"^\tcolumn (store_id|household_id)\b", text, flags=re.M), name


@requires_warehouse
def test_every_mapped_store_exists():
    """dbt only warns on this (the sandbox sample data has none of these stores); the full data must pass."""
    from retail.sql_guard import execute_readonly_query, reset_connection
    try:
        stores = {r["store_id"] for r in execute_readonly_query("SELECT store_id FROM pbi_store").rows}
    finally:
        reset_connection()
    mapped = {s for v in rls_check.mapping().values() for s in v}
    assert mapped and mapped <= stores


@requires_warehouse
def test_queries_are_current():
    info = rls_check.runs()
    for label, run in info.items():
        slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
        expected = rls_check.dax_query(run["user"], run["stores"], national=run["role"] == "National")
        assert (rls_check.QUERY_DIR / f"{slug}.dax").read_text(encoding="utf-8") == expected, label


@requires_warehouse
def test_f10_every_value_matches_sql():
    rows = rls_check.reconcile()
    assert len({r["run"] for r in rows}) == 5
    assert [r for r in rows if not r["ok"]] == []
    report = rls_check.OUT_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert f"**{len(rows)} of {len(rows)} values match.**" in report


def test_f10_no_out_of_scope_rows():
    """The acceptance itself, from the stored Desktop results: no leak, no escape, drill-through scoped."""
    runs = json.loads(rls_check.RESULTS_PATH.read_text(encoding="utf-8"))["runs"]
    national = runs["national"]
    for label in SCOPED_RUNS:
        got = runs[label]
        for key, value in got.items():
            if key.startswith("leak/") or (key.startswith("escape/") and "asked for directly" in key):
                assert value == 0, (label, key)
        # Removing filters cannot widen the scope.
        assert got["escape/Net Sales with every filter removed"] == got["measure/Net Sales"]
        assert got["escape/Households with ALL ( Household )"] == got["rows/Household"]
        # Drill-through to Grocery stays inside the user's sales.
        drill = got["drill/GROCERY/Net Sales"]
        assert drill is None or drill <= got["measure/Net Sales"]
        # Shared lists and national estimates are the same as head office sees.
        for table in SHARED | NATIONAL:
            assert got[f"rows/{table}"] == national[f"rows/{table}"], (label, table)
        assert got["national/Promotion Lift %, Display + mailer"] == national["national/Promotion Lift %, Display + mailer"]
    for label in ["unmapped", "unmapped (real role, Windows account)"]:
        got = runs[label]
        for table in STORE_SCOPED | HOUSEHOLD_SCOPED | MAPPING:
            assert got[f"rows/{table}"] == 0, (label, table)
        assert got["measure/Net Sales"] is None and got["drill/GROCERY/Net Sales"] is None
    assert runs["one store"]["rows/Store"] == 1 and runs["several stores"]["rows/Store"] == 3
    assert runs["one store"]["rows/Store Access"] == 1 and runs["several stores"]["rows/Store Access"] == 3
    assert 0 < runs["one store"]["measure/Net Sales"] < runs["several stores"]["measure/Net Sales"] < \
        national["measure/Net Sales"]


@pytest.mark.parametrize("label", ["one store", "several stores"])
def test_store_users_see_only_households_that_bought_there(label):
    got = json.loads(rls_check.RESULTS_PATH.read_text(encoding="utf-8"))["runs"][label]
    assert got["rows/Household"] == got["measure/Households"]  # every visible household bought in scope
    assert got["measure/Migrating Households, December 2017"] <= got["rows/Household"]
