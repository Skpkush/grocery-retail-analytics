"""R3-01: the Direct Lake model, the warehouse tables it reads, the filter matrix and the DAX query.

Offline checks: none needs Power BI, Fabric or the warehouse. The live values are
checked by tests/test_reconciliation.py against reports/powerbi_dax_results.json.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys

from conftest import ROOT

from retail.export_powerbi import EXPORTS, SEEDS_DIR, _stats_tables
from retail.reconcile import _flatten

TOOLS = ROOT / "powerbi" / "tools"
IMPORT_MODEL = ROOT / "powerbi" / "Retail_Analytics.SemanticModel" / "definition"
DL_MODEL = ROOT / "powerbi" / "Retail_Analytics_DirectLake.SemanticModel" / "definition"
PBI_MODELS = ROOT / "models" / "marts" / "powerbi"


def _tool(name: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


def _measures() -> set[str]:
    names = set()
    for path in IMPORT_MODEL.glob("tables/*.tmdl"):
        names |= {m.strip("'") for m in re.findall(r"^\tmeasure ('[^']+'|[^=\n]+?) =",
                                                     path.read_text(encoding="utf-8"), flags=re.M)}
    return names


def test_direct_lake_model_is_generated_from_the_import_model():
    assert _tool("make_direct_lake").check() == []


def test_every_direct_lake_partition_reads_a_dbt_table():
    entities = {}
    for path in DL_MODEL.glob("tables/*.tmdl"):
        text = path.read_text(encoding="utf-8")
        assert "mode: directLake" in text and "Parquet" not in text, path.name
        entities[path.stem] = re.search(r"entityName: (\w+)", text).group(1)
    assert len(entities) == len(list(IMPORT_MODEL.glob("tables/*.tmdl")))
    models = {p.stem for p in PBI_MODELS.glob("*.sql")}
    assert set(entities.values()) <= models
    assert set(entities.values()) == set(EXPORTS.values())


def test_direct_lake_model_carries_no_environment_detail():
    expressions = (DL_MODEL / "expressions.tmdl").read_text(encoding="utf-8")
    assert '"<FABRIC_SQL_ENDPOINT>", "<FABRIC_WAREHOUSE>"' in expressions
    assert "compatibilityLevel: 1604" in (DL_MODEL / "database.tmdl").read_text(encoding="utf-8")


def test_every_import_partition_reads_an_exported_file():
    files = set()
    for path in IMPORT_MODEL.glob("tables/*.tmdl"):
        files |= set(re.findall(r'DataFolder & "(\w+)\.parquet"', path.read_text(encoding="utf-8")))
    assert files == set(EXPORTS)


def test_filter_matrix_is_current_and_unambiguous():
    fm = _tool("filter_matrix")
    rels, tables = fm.relationships(), fm.tables()
    assert fm.problems(rels, tables) == []
    roles = {r.date_role: r.many_table for r in rels if r.date_role}
    assert roles == {"purchase": "Sales", "redemption": "Coupon Redemptions", "targeting": "Campaign Targets"}
    assert all(r.one_table == "Date" for r in rels if r.date_role)
    # Campaign filters both campaign facts, never Sales (sales are not tied to a campaign).
    reach = fm.paths(rels, "Campaign")
    assert set(reach) == {"Campaign Targets", "Coupon Redemptions"}
    assert (ROOT / "reports" / "filter_matrix.md").read_text(encoding="utf-8").replace("\r\n", "\n") == fm.render()


def test_reconciliation_query_uses_only_model_measures():
    query = (ROOT / "powerbi" / "queries" / "reconciliation.dax").read_text(encoding="utf-8")
    query = re.sub(r"//.*", "", query)
    used = set(re.findall(r"(?<![\w'\]])\[([^\]]+)\]", query)) - {"Key", "Value", "Value1", "Value2"}
    assert used and used <= _measures()


def test_dax_results_round_trip():
    """dax_results.py rebuilds the stored JSON exactly from its own (key, value) rows."""
    stored = json.loads((ROOT / "reports" / "powerbi_dax_results.json").read_text(encoding="utf-8"))
    flat = _flatten(stored)
    assert len(flat) == 58
    rebuilt = _tool("dax_results").nest([{"[Key]": k, "[Value]": v} for k, v in flat.items()])
    assert rebuilt == {k: v for k, v in stored.items() if not k.startswith("_")}


def test_analysis_seeds_match_the_statistics():
    for name, frame in _stats_tables().items():
        with (SEEDS_DIR / f"analysis_{name}.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == len(frame), name
        assert list(rows[0]) == list(frame.columns), name
        for row, (_, expected) in zip(rows, frame.iterrows(), strict=True):
            for col in frame.columns:
                value = expected[col]
                if isinstance(value, float):
                    assert abs(float(row[col]) - value) <= 1e-9 * max(1, abs(value)), (name, col)
                else:
                    assert row[col] == str(value), (name, col)
