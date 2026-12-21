"""R2-02: contracts, the generic limit test, the Semantic Layer, freshness and slim CI.

Fast checks on the project files and the dbt manifest. The live proofs (MetricFlow
reproducing the control totals, freshness going stale, slim CI on a one-model
change) are in evidence/02_contracts/.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "target" / "manifest.json"
WAREHOUSE = ROOT / "data" / "warehouse.duckdb"

PUBLISHED_MARTS = {
    "fct_sales", "fct_baskets", "dim_product", "dim_household", "dim_date", "mart_rfm_segments",
    "mart_coupon_redemptions", "fct_campaign_targets", "mart_basket_affinity", "fct_campaign_spend_panel",
    "fct_promotions", "mart_campaign_did", "mart_revenue_bridge", "mart_rfm_migration",
}
LIMIT_TESTS = {
    "duplicate_promotion_listings_within_limit": ">20000",
    "households_without_demographics_within_limit": ">2000",
    "orphan_lines_within_limit": ">10000",
    "uncategorized_products_within_limit": ">1000",
    "zero_quantity_lines_within_limit": ">5000",
    "zero_value_lines_within_limit": ">20000",
}


def _yaml(path: str) -> dict:
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def _model_entries() -> dict[str, dict]:
    entries = {}
    for path in ("models/marts/core/_core__models.yml", "models/marts/analytics/_analytics__models.yml"):
        for model in _yaml(path)["models"]:
            entries[model["name"]] = model
    return entries


@pytest.fixture(scope="module")
def manifest() -> dict:
    if not MANIFEST.exists():
        pytest.skip("Run dbt build first: target/manifest.json is not committed.")
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_every_published_mart_has_an_enforced_contract_with_typed_columns():
    entries = _model_entries()
    for name in PUBLISHED_MARTS:
        model = entries[name]
        assert model.get("config", {}).get("contract", {}).get("enforced") is True, name
        for column in model["columns"]:
            assert "var('contract_types')[target.type]." in column.get("data_type", ""), (name, column["name"])


def test_contract_types_cover_both_engines():
    types = _yaml("dbt_project.yml")["vars"]["contract_types"]
    assert set(types) == {"duckdb", "fabric"}
    assert set(types["duckdb"]) == set(types["fabric"])
    assert types["fabric"]["text"] == "varchar(8000)"
    assert types["fabric"]["boolean"] == "bit"


def test_contract_column_order_matches_the_warehouse():
    if not WAREHOUSE.exists():
        pytest.skip("Build the warehouse first.")
    import duckdb

    entries = _model_entries()
    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    try:
        for name in PUBLISHED_MARTS:
            built = [r[0] for r in con.execute(
                "select column_name from information_schema.columns where table_name = ? "
                "and table_schema = 'main' order by ordinal_position",  # not main_staging (R2-05)
                [name]).fetchall()]
            assert built == [c["name"] for c in entries[name]["columns"]], name
    finally:
        con.close()


def test_limit_checks_use_the_generic_test(manifest):
    found = {}
    for node in manifest["nodes"].values():
        if node["resource_type"] == "test" and node["name"] in LIMIT_TESTS:
            assert node["test_metadata"]["name"] == "count_within_limit"
            assert node["config"]["severity"].lower() == "warn"
            assert node["config"]["meta"]["dq_check"]
            found[node["name"]] = node["config"]["warn_if"]
    assert found == LIMIT_TESTS
    assert not list((ROOT / "tests" / "dbt").glob("*_within_limit.sql"))


def test_semantic_layer_defines_the_headline_metrics(manifest):
    metrics = {m["name"] for m in manifest["metrics"].values()}
    assert len(metrics) >= 12
    assert {"merchandise_sales", "trips", "basket_value", "shopping_households",
            "coupon_redemptions", "habitual_redemption_rate"} <= metrics
    spine = [n for n in manifest["nodes"].values()
             if n["resource_type"] == "model" and n["name"] == "dim_date"][0]
    assert spine["time_spine"]["standard_granularity_column"] == "date_key"


def test_sources_measure_delivery_freshness():
    source = _yaml("models/staging/_sources.yml")["sources"][0]
    config = source["config"]
    assert config["freshness"]["warn_after"] == {"count": 8, "period": "day"}
    assert config["freshness"]["error_after"] == {"count": 15, "period": "day"}
    assert "landed_at_query(source_node.name)" in config["loaded_at_query"]
    macros = (ROOT / "macros" / "landed_at.sql").read_text(encoding="utf-8")
    assert "duckdb__landed_at_query" in macros and "fabric__landed_at_query" in macros


def test_pull_requests_run_slim_ci():
    workflow = (ROOT / ".github" / "workflows" / "dbt.yml").read_text(encoding="utf-8")
    assert "scripts/slim_ci.sh" in workflow
    assert "github.event_name == 'pull_request'" in workflow
    script = (ROOT / "scripts" / "slim_ci.sh").read_text(encoding="utf-8")
    assert "--select @state:modified --exclude state:modified+" in script
    assert "--select state:modified+ --indirect-selection buildable" in script
    assert "full_build" in script
