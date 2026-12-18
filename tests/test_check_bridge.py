"""R1-11 checker: it checks an answer without containing one."""

from __future__ import annotations

import importlib.util

import pytest
from conftest import ROOT, requires_warehouse


@pytest.fixture(scope="module")
def checker():
    spec = importlib.util.spec_from_file_location("check_bridge", ROOT / "scripts" / "check_bridge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_targets_are_the_bridge_control_totals(checker):
    t = checker.targets()
    assert set(t) == set(checker.COLUMNS)
    assert t["sales_change"] == pytest.approx(t["trips_effect"] + t["basket_value_effect"], abs=0.01)


def test_the_finished_bridge_is_refused(checker):
    assert checker.check_source("select * from mart_revenue_bridge")
    assert checker.check_source("select * from int_sales_lines")
    assert checker.check_source("select sum(sales_value) from fct_sales join dim_date using (x)") == []
    assert checker.check_source("-- not mart_revenue_bridge\nselect 1 /* int_x */") == []


def test_a_correct_row_passes_and_a_wrong_split_gets_a_concept_hint(checker):
    t = checker.targets()
    assert all(ok for _, ok, _ in checker.compare(dict(t), t))
    swapped = {"sales_change": t["sales_change"], "trips_effect": t["basket_value_effect"],
               "basket_value_effect": t["trips_effect"]}
    results = checker.compare(swapped, t)
    assert not all(ok for _, ok, _ in results)
    assert "split" in checker.hint(results)
    remainder = {**t, "trips_effect": 0.0}
    assert "remainder" in checker.hint(checker.compare(remainder, t))
    assert "column missing" in checker.compare({"sales_change": 1}, t)[1][2]


@requires_warehouse
def test_runs_a_query_read_only(checker):
    from retail import sql_guard

    sql_guard.reset_connection()
    row = checker.run("SELECT 1 AS sales_change, 0 AS trips_effect, 1 AS basket_value_effect")
    assert not all(ok for _, ok, _ in checker.compare(row, checker.targets()))
    with pytest.raises(SystemExit):
        checker.run("-- only a comment")
    with pytest.raises(SystemExit):
        checker.run("DELETE FROM fct_sales")
    sql_guard.reset_connection()
