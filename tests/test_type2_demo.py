"""R2-03: the labelled Type 2 history demo stays a demo.

The live proof (deliveries 1, 2, 3 and 3 again replayed into the snapshot, the
range tests passing, and the same tests failing on a corrupted copy) is
scripts/type2_demo.py and evidence/02_type2/. These checks keep the demo
labelled, switched off by default and out of every finding.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from type2_demo import CHANGES, expected_versions  # noqa: E402

DEMO_NAMES = re.compile(r"type2_demo|household_history_demo|demo_household")
# Where findings, reports, the app and Power BI live: none may read the demo.
FINDINGS_PATHS = ["reports", "powerbi", "src", "docs", "app.py", "models/exposures.yml",
                  "models/marts", "models/intermediate", "models/staging", "analyses"]


def test_every_demo_change_is_labelled():
    rows = list(csv.DictReader(CHANGES.open(encoding="utf-8")))
    assert rows
    assert all(r["change_note"].startswith("DEMO:") for r in rows)
    assert {int(r["delivery"]) for r in rows} == {2, 3}


def test_expected_versions_follow_the_changes():
    # 801 surveyed households: 3 changes in delivery 2 (one a new household), 2 in delivery 3.
    assert expected_versions(801) == {1: 801, 2: 804, 3: 806}


def test_demo_is_switched_off_unless_asked_for():
    project = yaml.safe_load((ROOT / "dbt_project.yml").read_text(encoding="utf-8"))
    assert project["vars"]["type2_demo"] is False
    switch = "{{ var('type2_demo', false) }}"
    assert project["models"]["grocery_retail"]["demo"]["+enabled"] == switch
    assert project["seeds"]["grocery_retail"]["type2_demo"]["+enabled"] == switch
    assert project["snapshots"]["grocery_retail"]["+enabled"] == switch
    demo_tests = sorted((ROOT / "tests" / "dbt" / "type2_demo").glob("*.sql"))
    assert len(demo_tests) == 2
    for test in demo_tests:
        assert "enabled=var('type2_demo', false)" in test.read_text(encoding="utf-8"), test.name


def test_snapshot_uses_valid_from_and_valid_to_with_range_tests():
    snapshot = yaml.safe_load((ROOT / "snapshots" / "household_history_demo.yml").read_text(encoding="utf-8"))
    snap = snapshot["snapshots"][0]
    assert "NOT REAL HISTORY" in snap["description"]
    names = snap["config"]["snapshot_meta_column_names"]
    assert (names["dbt_valid_from"], names["dbt_valid_to"]) == ("valid_from", "valid_to")
    ranges = [t for t in snap["data_tests"] if "dbt_utils.mutually_exclusive_ranges" in t][0]
    assert ranges["dbt_utils.mutually_exclusive_ranges"]["arguments"]["gaps"] == "not_allowed"


def test_default_manifest_runs_no_demo_node():
    manifest_path = ROOT / "target" / "manifest.json"
    if not manifest_path.exists():
        pytest.skip("Run dbt build first: target/manifest.json is not committed.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    live = [n["name"] for n in manifest["nodes"].values()
            if DEMO_NAMES.search(n["name"]) and n["config"].get("enabled", True)]
    assert live == []


def test_demo_is_kept_out_of_findings():
    hits = []
    for rel in FINDINGS_PATHS:
        path = ROOT / rel
        files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()] if path.exists() else []
        for f in files:
            if any(part.endswith(".egg-info") for part in f.parts):  # file list written by `pip install -e .`
                continue
            if f.suffix.lower() in {".png", ".jpg", ".svg", ".parquet", ".duckdb", ".pbix", ".pyc"}:
                continue
            try:
                text = f.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if DEMO_NAMES.search(text):
                hits.append(f.relative_to(ROOT).as_posix())
    assert hits == []


def test_ci_replays_the_demo():
    workflow = (ROOT / ".github" / "workflows" / "dbt.yml").read_text(encoding="utf-8")
    assert "python scripts/type2_demo.py --target ci" in workflow
    reset = (ROOT / "macros" / "type2_demo_reset.sql").read_text(encoding="utf-8")
    assert "auto_begin=True" in reset and "adapter.commit()" in reset
