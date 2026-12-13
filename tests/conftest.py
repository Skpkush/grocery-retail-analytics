from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from retail.config import WAREHOUSE_PATH  # noqa: E402

requires_warehouse = pytest.mark.skipif(
    not WAREHOUSE_PATH.exists(), reason="Run `python -m retail.pipeline` first.")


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
