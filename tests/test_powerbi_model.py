"""R3-01 and R3-02: the Direct Lake model, the warehouse tables it reads, the filter matrix,
the DAX query, the calculation group, the field parameter and the format strings.

Offline checks except the last one: they need no Power BI, Fabric or warehouse. The live
values are checked by tests/test_reconciliation.py against reports/powerbi_dax_results.json.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys

import pytest
from conftest import ROOT, requires_promotions, requires_warehouse

from retail.export_powerbi import EXPORTS, SEEDS_DIR, _stats_tables
from retail.reconcile import _flatten

TOOLS = ROOT / "powerbi" / "tools"
IMPORT_MODEL = ROOT / "powerbi" / "Retail_Analytics.SemanticModel" / "definition"
DL_MODEL = ROOT / "powerbi" / "Retail_Analytics_DirectLake.SemanticModel" / "definition"
PBI_MODELS = ROOT / "models" / "marts" / "powerbi"
ORIGINAL_GROUPS = {"total", "q4", "rfm_segment", "deal_segment", "habitual_by_type", "department", "promotion_lift"}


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


def _table(name: str, model=IMPORT_MODEL) -> str:
    return (model / "tables" / f"{name}.tmdl").read_text(encoding="utf-8").replace("\r\n", "\n")


def _data_tables(model):
    """Tables that read data (a Power Query or an entity partition), not DAX-defined ones."""
    return [p for p in model.glob("tables/*.tmdl")
            if re.search(r"^\tpartition .+ = (m|entity)\r?$", p.read_text(encoding="utf-8"), flags=re.M)]


def test_direct_lake_model_is_generated_from_the_import_model():
    assert _tool("make_direct_lake").check() == []


def test_every_direct_lake_partition_reads_a_dbt_table():
    entities = {}
    for path in _data_tables(DL_MODEL):
        text = path.read_text(encoding="utf-8")
        assert "mode: directLake" in text and "Parquet" not in text, path.name
        entities[path.stem] = re.search(r"entityName: (\w+)", text).group(1)
    assert len(entities) == len(_data_tables(IMPORT_MODEL))
    models = {p.stem for p in PBI_MODELS.glob("*.sql")}
    assert set(entities.values()) <= models
    assert set(entities.values()) == set(EXPORTS.values())
    # The calculation group and the field parameter are copied unchanged.
    for name, kind in [("Time Comparison", "calculationGroup"), ("Metric", "calculated")]:
        text = _table(name, DL_MODEL)
        assert f"= {kind}" in text and "directLake" not in text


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
    assert roles == {"purchase": "Sales", "redemption": "Coupon Redemptions",
                     "targeting": "Campaign Targets", "snapshot": "RFM Migration"}
    assert all(r.one_table == "Date" for r in rels if r.date_role)
    # Campaign filters both campaign facts, never Sales (sales are not tied to a campaign).
    reach = fm.paths(rels, "Campaign")
    assert set(reach) == {"Campaign Targets", "Coupon Redemptions"}
    assert (ROOT / "reports" / "filter_matrix.md").read_text(encoding="utf-8").replace("\r\n", "\n") == fm.render()


def test_reconciliation_query_uses_only_model_measures():
    query = (ROOT / "powerbi" / "queries" / "reconciliation.dax").read_text(encoding="utf-8")
    query = re.sub(r"//.*", "", query)
    used = set(re.findall(r"(?<![\w'\]])\[([^\]@]+)\]", query)) - {"Key", "Value", "Value1", "Value2"}
    assert used and used <= _measures()
    items = set(re.findall(r"'Time Comparison'\[Comparison\] = \"([^\"]+)\"", query))
    assert items and items <= set(_calculation_items())


def test_dax_results_round_trip():
    """dax_results.py rebuilds the stored JSON exactly from its own (key, value) rows."""
    stored = json.loads((ROOT / "reports" / "powerbi_dax_results.json").read_text(encoding="utf-8"))
    flat = _flatten(stored)
    assert len(flat) == 170  # the original 58, 41 R3-02, 62 R3-04 and 9 redesign values
    assert len([k for k in flat if k.split("/")[0] in ORIGINAL_GROUPS]) == 58
    rebuilt = _tool("dax_results").nest([{"[Key]": k, "[Value]": v} for k, v in flat.items()])
    assert rebuilt == {k: v for k, v in stored.items() if not k.startswith("_")}


def _calculation_items() -> list[str]:
    return [i.strip("'") for i in re.findall(r"^\t\tcalculationItem ('[^']+'|\S+)",
                                             _table("Time Comparison"), flags=re.M)]


def test_calculation_group_items():
    assert _calculation_items() == [
        "Current", "Prior Quarter", "QoQ Change %", "Prior Month", "MoM Change %",
        "Quarter to Date", "Year to Date", "WoW Change %", "Rolling 4-Week Average"]
    text = _table("Time Comparison")
    # Week items follow the partial-week rule; the three change items carry a signed percent format.
    assert text.count("FullWeeks = 14") == 1 and text.count("'Date'[days_in_week] = 7") == 1
    assert text.count("formatStringDefinition") == 3
    assert "\tdiscourageImplicitMeasures" in (IMPORT_MODEL / "model.tmdl").read_text(encoding="utf-8")


def test_partial_week_rule_in_the_measures():
    sales = _table("Sales")
    assert "FullWeeks = 14" in sales and "'Date'[days_in_week] = 7" in sales


def test_field_parameter_lists_model_measures():
    text = _table("Metric")
    assert '"kind": 2' in text and "groupByColumn: 'Metric Fields'" in text
    refs = re.findall(r"\(\"([^\"]+)\", NAMEOF \( 'Sales'\[([^\]]+)\] \), (\d+)\)", text)
    assert len(refs) == 9
    assert {m for _, m, _ in refs} <= _measures()
    assert [int(i) for _, _, i in refs] == list(range(9))


# en-US format strings: dollars with a $ prefix and comma thousands, plain or thousands-separated
# numbers, percents, signed changes and US-style dates. No named formats ("Currency", "Percent",
# "Short Date"), which follow the reader's locale.
EN_US = [
    re.compile(r"\+?\\\$#,0(\.00)?(;-\\\$#,0(\.00)?)?(;\\\$0(\.00)?)?"),  # $#,0  $#,0.00  signed dollars
    re.compile(r"#,0(\.0+)?"),                                             # #,0  #,0.0
    re.compile(r"0(\.0+)?%?"),                                             # 0  0.00  0.0%
    re.compile(r"\+0\.0%;-0\.0%;0\.0%"),                                   # signed percent change
    re.compile(r'\+0\.0 "pts";-0\.0 "pts";0\.0 "pts"'),                    # percentage points
    re.compile(r"mmm d, yyyy"),                                            # Dec 31, 2017
]


TEXT_MEASURES = {"Placebo Check", "Campaign Reading"}  # plus the page headlines and the SVG mini trends


def test_every_number_and_date_has_an_en_us_format():
    assert "culture: en-US" in (IMPORT_MODEL / "model.tmdl").read_text(encoding="utf-8")
    missing, wrong = [], []
    for path in IMPORT_MODEL.glob("tables/*.tmdl"):
        for block in re.split(r"\n(?=\t(?:measure|column) )", _table(path.stem)):
            head = re.match(r"\t(measure|column) ('[^']+'|[^\s=]+)", block)
            if not head:
                continue
            name = head.group(2).strip("'")
            dtype = re.search(r"\n\t\tdataType: (\w+)", block)
            fmt = re.search(r"\n\t\tformatString: (.+)", block)
            if head.group(1) == "measure" and (name.startswith(("Color ", "Headline ", "Spark "))
                                                 or name in TEXT_MEASURES):
                continue  # text has no number format
            if head.group(1) == "column" and ("\n\t\tisHidden" in block or not dtype
                                              or dtype.group(1) not in ("double", "int64", "dateTime")):
                continue
            if not fmt:
                missing.append(f"{path.stem}[{name}]")
            elif not any(p.fullmatch(fmt.group(1).strip()) for p in EN_US):
                wrong.append((f"{path.stem}[{name}]", fmt.group(1)))
    assert missing == [] and wrong == []


@requires_warehouse
def test_weekly_trend_analysis_skips_the_partial_week():
    from retail.analytics import run_analysis
    from retail.sql_guard import reset_connection
    try:
        df = run_analysis("weekly_trend").set_index("retail_week")
    finally:
        reset_connection()  # later tests open the warehouse with another configuration
    assert df.loc[1, "days_in_week"] == 1 and (df.drop(index=1)["days_in_week"] == 7).all()
    assert df.loc[[1, 2], "wow_growth_pct"].isna().all()
    assert df.loc[[1, 2, 3, 4], "rolling_4w_sales"].isna().all()
    assert df["wow_growth_pct"].notna().sum() == 51 and df["rolling_4w_sales"].notna().sum() == 49
    assert df.loc[53, "wow_growth_pct"] == pytest.approx(-27.4)


@pytest.mark.parametrize("name", [pytest.param("promotion_lift", marks=requires_promotions), "campaign_tests"])
def test_analysis_seeds_match_the_statistics(name):
    frame = _stats_tables()[name]
    with (SEEDS_DIR / f"analysis_{name}.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(frame) > 0
    assert list(rows[0]) == list(frame.columns)
    for row, (_, expected) in zip(rows, frame.iterrows(), strict=True):
        for col in frame.columns:
            value = expected[col]
            if isinstance(value, float):
                assert abs(float(row[col]) - value) <= 1e-9 * max(1, abs(value)), col
            else:
                assert row[col] == str(value), col


def test_no_measure_counts_the_empty_row_direct_lake_adds():
    """Direct Lake adds an empty row to every table on the "one" side of a relationship (R3-06),
    so ALL ( table ) or ALL ( key ) counts one member too many there. Import does not."""
    relationships = (IMPORT_MODEL / "relationships.tmdl").read_text(encoding="utf-8")
    one_side = {t.strip("'") for t in re.findall(r"^\ttoColumn: ('[^']+'|[^.\n]+)\.", relationships, flags=re.M)}
    assert {"Household", "Product", "Store", "Date"} <= one_side
    names = "|".join(re.escape(t) for t in sorted(one_side))
    counted = re.compile(rf"(?:COUNTROWS|ADDCOLUMNS|FILTER) \( ALL \( '?(?:{names})'?(?:\[| \))")
    for path in IMPORT_MODEL.glob("tables/*.tmdl"):
        assert not counted.search(path.read_text(encoding="utf-8")), path.name
