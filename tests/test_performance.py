"""Report speed (R3-05): reports/performance.md says what the raw runs say, for the report as it is now."""

from __future__ import annotations

import importlib.util
import json
from statistics import median

import pytest
from conftest import ROOT

PAGES = ROOT / "powerbi" / "Retail_Analytics.Report" / "definition" / "pages"

spec = importlib.util.spec_from_file_location("performance", ROOT / "powerbi" / "tools" / "performance.py")
performance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(performance)


@pytest.fixture(scope="module")
def data():
    return json.loads(performance.DATA.read_text(encoding="utf-8"))


def test_report_is_generated_from_the_runs(data):
    assert performance.REPORT.read_text(encoding="utf-8") == performance.render(data)


def test_every_visual_was_timed_five_times_cold_and_warm(data):
    for page, row in data["pages"].items():
        folder = "recommendations" if page == "business_recommendations" else page
        in_report = {p.parent.name for p in (PAGES / folder / "visuals").glob("*/visual.json")}
        assert set(row["visuals"]) == in_report, f"{page} changed since it was timed"
        for runs in (row, *row["visuals"].values()):
            assert len(runs["cold_ms"]) == len(runs["warm_ms"]) == performance.REPEAT
        for visual in row["visuals"].values():
            assert visual["has_query"] == ("engine_cold_ms" in visual)
    timed = {"recommendations" if p == "business_recommendations" else p for p in data["pages"]}
    assert timed == {p.name for p in PAGES.iterdir() if p.is_dir()} - {"tooltip_department"}


def test_targets_and_misses(data):
    pages = [median(p[state]) for state in ("cold_ms", "warm_ms") for p in data["pages"].values()]
    assert max(pages) < performance.PAGE_TARGET
    visuals = {(page, name): v for page, p in data["pages"].items() for name, v in p["visuals"].items()}
    for state in ("cold_ms", "warm_ms"):
        assert median(median(v[state]) for v in visuals.values() if v["has_query"]) < performance.VISUAL_TARGET
    slow = {k for k, v in visuals.items() if median(v["cold_ms"]) >= 500 or median(v["warm_ms"]) >= 500}
    assert slow == {("executive_overview", "kpis")}
    assert len(performance.summary(data)["misses"]) == len(slow)


def test_a_wrong_cache_state_is_refused(tmp_path):
    """Ten refreshes with no cache clearing logged can't be published as cold runs."""
    events = [{"id": str(i), "name": "User Action", "start": f"2026-12-22T10:00:{i * 4:02d}Z"} for i in range(10)]
    export = tmp_path / "page.json"
    export.write_text(json.dumps({"events": events}), encoding="utf-8")
    with pytest.raises(SystemExit, match="wrong cache state"):
        performance.read_page(export, clears=[])
