"""Executive brief, interview Q&A and README (R1-10): every number traces to a query or test."""

from __future__ import annotations

import json
import re

import pytest
from conftest import ROOT, promotions_loaded, requires_promotions, requires_warehouse

from retail import brief

README = ROOT / "README.md"


@pytest.mark.parametrize("name", ["BRIEF", "QA"])
def test_templates_contain_no_typed_in_numbers(name):
    assert brief.untraced_digits(getattr(brief, name)) == []


def test_every_number_has_a_source_and_a_check_that_exists():
    facts = brief.load()
    for name in brief.placeholders(brief.BRIEF) + brief.placeholders(brief.QA):
        assert name in facts, f"{name} is used but not traced"
        f = facts[name]
        assert f.source and f.checked_by and f.text
        for path in re.findall(r"[\w./-]+\.(?:py|sql|yml|json)", f.checked_by):
            assert (ROOT / path).exists(), f"{name}: {path} does not exist"


def test_committed_documents_match_the_committed_facts():
    facts = brief.load()
    assert brief.MD_PATH.read_text(encoding="utf-8") == brief.render(brief.BRIEF, facts), \
        "re-run python -m retail.brief"
    assert brief.QA_PATH.read_text(encoding="utf-8") == brief.render(brief.QA, facts)


@requires_promotions  # without promotions the brief is not regenerated (brief.promotions_missing)
def test_result_facts_match_the_results_files():
    committed = brief.load()
    for f in brief.result_facts():
        assert committed[f.name].value == f.value, f.name
        assert committed[f.name].text == f.text, f.name


@requires_promotions
def test_the_power_bi_count_is_current_everywhere():
    """The brief once said 161 of 161 after the report had grown to 170 values."""
    current = re.search(r"\*\*(\d+) of (\d+) values match\*\*",
                        (ROOT / "reports" / "reconciliation.md").read_text(encoding="utf-8"))
    ok, total = current.groups()
    assert brief.load()["recon_ok"].text == f"{ok} of {total}"
    assert f"{ok} of {total} values" in README.read_text(encoding="utf-8")


@requires_warehouse
def test_sql_facts_rerun_to_the_committed_values():
    from retail import sql_guard
    from retail.config import LANDING_DIR
    from retail.transform import connect

    committed = brief.load()
    sql_guard.reset_connection()
    con = connect(read_only=True)
    try:
        for name, (sql, _, _) in brief.QUERIES.items():
            if "promotion" in sql and not (promotions_loaded() and (LANDING_DIR / "promotions.parquet").exists()):
                continue
            value = con.execute(sql.replace("{landing}", LANDING_DIR.as_posix())).fetchone()[0]
            assert float(value) == pytest.approx(float(committed[name].value), abs=0.005), name
    finally:
        con.close()


def test_readme_test_counts_match_the_dbt_manifest():
    if not brief.MANIFEST_PATH.exists():
        pytest.skip("Run dbt build first: target/manifest.json is not committed.")
    manifest = json.loads(brief.MANIFEST_PATH.read_text(encoding="utf-8"))
    tests = sum(n["resource_type"] == "test" and n["config"].get("enabled", True)
                for n in manifest["nodes"].values())
    units = len(manifest.get("unit_tests", {}))
    singular = len(list((ROOT / "tests" / "dbt").glob("*.sql")))
    text = README.read_text(encoding="utf-8")
    assert f"**{tests} data tests and {units} unit tests**" in text
    assert f"{tests} data tests<br/>{units} unit tests" in text
    assert f"{singular} singular dbt tests" in text


def test_readme_findings_numbers_appear_in_generated_reports():
    text = README.read_text(encoding="utf-8")
    section = text.split("## Key findings", 1)[1].split("\n---", 1)[0]
    generated = " ".join((ROOT / p).read_text(encoding="utf-8")
                         for p in ["reports/findings.md", "reports/executive_brief.md"])
    if not promotions_loaded():  # the promotion finding is not regenerated without promotions
        section = "\n".join(p for p in re.split(r"\n(?=\d\. )", section) if "romot" not in p)
    numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", section)
    missing = sorted({n for n in numbers if n not in generated})
    assert missing == [], f"README numbers not in the generated reports: {missing}"


def test_readme_has_an_entry_point_for_each_audience():
    start = README.read_text(encoding="utf-8").split("## Start here", 1)[1].split("\n---", 1)[0]
    for who, path in [("data analyst", "reports/executive_brief.md"), ("Power BI", "powerbi_design_guide.md"),
                      ("analytics engineer", "models/"), ("discuss", "docs/interview_qa.md")]:
        assert who in start and path in start, who
