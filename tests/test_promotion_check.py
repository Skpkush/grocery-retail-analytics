"""An altered promotion output must not go unnoticed: failure scenario F11.

F11  One promotion output is altered in a test copy: the independent comparison
     (scripts/promotion_check.py, recomputed from the raw files) must fail.
"""

from __future__ import annotations

import json
import sys

import duckdb
import pytest
from conftest import requires_promotions, requires_warehouse
from dbt_sandbox import requires_dbt

from retail import sensitivity, stats
from retail.config import PROJECT_ROOT

sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import promotion_check as check  # noqa: E402


@requires_dbt
def test_f11_every_altered_promotion_output_is_caught_and_named(sandbox, tmp_path):
    result = sandbox.dbt("build", "--select", "+mart_promotion_pairs +pbi_promotion_lift",
                         "--indirect-selection", "cautious")
    assert result.returncode == 0, result.stdout[-4000:]
    con = duckdb.connect(str(sandbox.warehouse))
    try:
        # Publish the sample's own figures, with the project's code: the committed ones are the full data's.
        lift = stats.promotion_lift_ci(con)
        detail = sensitivity.promotion_sensitivity(sensitivity.load_promotion_pairs(con))
        for name, content in {"stats_results.json": {"promotion_lift": lift}, "sensitivity.json": {"promotions": detail},
                              "powerbi_dax_results.json": {"promotion_lift": {k: v["lift_pct"] / 100 for k, v in lift.items()}},
                              }.items():
            (tmp_path / name).write_text(json.dumps(content), encoding="utf-8")
        for state, label in check.LABELS.items():
            low, high = detail["published_population"][state]["ci95_products_resampled"]
            for table in ("analysis_promotion_lift", "pbi_promotion_lift"):
                con.execute(f"update {table} set lift_pct = ?, ci_low_pct = ?, ci_high_pct = ?, product_store_pairs = ? "
                            "where promotion = ?", [lift[label]["lift_pct"], low, high, lift[label]["pairs"], label])

        pairs = check.raw_pairs(sandbox.landing)
        expected = check.expected_reports(pairs)

        def published(connection):
            return check.published_reports(connection, tmp_path)

        assert len(pairs) > 100
        assert check.problems(con, sandbox.landing, pairs, expected, published(con)) == []

        results = check.drill(con, sandbox.landing, pairs, expected, published(con), refresh=published)
        assert len(results) == len(check.ALTERED_TABLES) + len(check.ALTERED_REPORTS)
        for change, where, _, caught in results:
            assert caught, f"not noticed: {change}"
            assert caught[0].startswith(where), f"{change}: named {caught[0]}"
        # Nothing was left altered.
        assert check.problems(con, sandbox.landing, pairs, expected, published(con)) == []
    finally:
        con.close()


@requires_warehouse
@requires_promotions
def test_published_promotion_outputs_match_the_raw_files(monkeypatch, capsys):
    if not (check.LANDING / "promotions.parquet").exists():
        pytest.skip("Run `python -m retail.ingest` first.")
    monkeypatch.setattr("sys.argv", ["promotion_check.py"])
    assert check.main() == 0, capsys.readouterr().out
