from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import json  # noqa: E402

from retail.config import REPORTS_DIR, WAREHOUSE_PATH, skipped_tables  # noqa: E402

requires_warehouse = pytest.mark.skipif(
    not WAREHOUSE_PATH.exists(), reason="Run `python -m retail.pipeline` first.")


def promotions_loaded() -> bool:
    """False when the 20.9M-row promotions file was skipped (RETAIL_SKIP_TABLES), as on the
    CI data pipeline: the regenerated reports then have no promotion results to compare."""
    if "promotions" in skipped_tables():
        return False
    path = REPORTS_DIR / "sensitivity.json"
    return path.exists() and bool(json.loads(path.read_text(encoding="utf-8")).get("promotions"))


requires_promotions = pytest.mark.skipif(
    not promotions_loaded(), reason="Promotions were skipped (RETAIL_SKIP_TABLES).")


@pytest.fixture
def sandbox(tmp_path):
    """A disposable dbt warehouse landed from the committed CI sample (see dbt_sandbox.py)."""
    from dbt_sandbox import TABLES, Sandbox, ensure_dbt_packages

    ensure_dbt_packages()
    box = Sandbox(tmp_path)
    for name in TABLES:
        box.land(name)
    yield box
    print(f"dbt output: {box.log}")
