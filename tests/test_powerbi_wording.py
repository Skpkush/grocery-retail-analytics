"""Power BI wording matches the evidence (rule 8): observed associations, not lifts or upper bounds."""

from __future__ import annotations

import importlib.util
import json
import shutil

import pytest
from conftest import ROOT, requires_promotions

REPORT = ROOT / "powerbi" / "Retail_Analytics.Report" / "definition"
MODEL = ROOT / "powerbi" / "Retail_Analytics.SemanticModel" / "definition"

# Claims Release 1 retired. Power BI's own "Upper bound" error-bar setting is not one of them.
STALE = ["(upper bound", "upper bound:", "upper bound;", "upper bound, not", "already buying",
         "existing buyers", "roi can", "sales lift", "lift is an association", "subsidis", "non-incremental",
         "causal lift"]


def _build_report():
    spec = importlib.util.spec_from_file_location("build_report", ROOT / "powerbi" / "tools" / "build_report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _files():
    yield from REPORT.rglob("visual.json")
    yield from MODEL.rglob("*.tmdl")
    yield ROOT / "powerbi" / "tools" / "build_report.py"
    yield ROOT / "docs" / "powerbi_design_guide.md"


@pytest.mark.parametrize("path", list(_files()), ids=lambda p: str(p.relative_to(ROOT)))
def test_no_retired_claims(path):
    text = path.read_text(encoding="utf-8").lower()
    assert [s for s in STALE if s in text] == []


@requires_promotions
def test_saved_report_already_has_the_generator_wording(tmp_path, monkeypatch):
    build = _build_report()
    copy = tmp_path / "definition"
    shutil.copytree(REPORT, copy)
    monkeypatch.setattr(build, "DEFINITION", copy)
    assert build.sync_text() == [], "run: python powerbi/tools/build_report.py --sync-text"


@requires_promotions
def test_recommendation_cards_match_findings():
    build = _build_report()
    findings = json.loads((ROOT / "reports" / "findings.json").read_text(encoding="utf-8"))
    for i, f in enumerate(findings):
        visual = json.loads((REPORT / "pages" / "recommendations" / "visuals" / f"finding_{i}" / "visual.json")
                            .read_text(encoding="utf-8"))
        runs = [p["textRuns"] for p in visual["visual"]["objects"]["general"][0]["properties"]["paragraphs"]]
        text = build.card_text(f)
        assert runs[0][0]["value"] == f"{i + 1}. {f['title']}"
        assert (runs[1][0]["value"], runs[2][1]["value"], runs[3][1]["value"]) == \
            (text["evidence"], text["recommendation"], text["caveat"])


@requires_promotions
def test_exported_promotion_intervals_resample_products():
    from retail.export_powerbi import _stats_tables

    lift = _stats_tables()["promotion_lift"].set_index("promotion")
    sens = json.loads((ROOT / "reports" / "sensitivity.json").read_text(encoding="utf-8"))
    pop = sens["promotions"]["published_population"]
    for name, key in [("Display + mailer", "display_mailer"), ("Display only", "display_only"),
                      ("Mailer only", "mailer_only")]:
        assert [lift.loc[name, "ci_low_pct"], lift.loc[name, "ci_high_pct"]] == pop[key]["ci95_products_resampled"]
        assert lift.loc[name, "lift_pct"] == pop[key]["difference_pct"]
