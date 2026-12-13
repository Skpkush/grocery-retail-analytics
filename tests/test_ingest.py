"""Landing manifest tests (R1-01, failure scenario F02: stale landing file).

Each test lands a small, disposable .rds file in a temporary folder. The real
data/ folder is never touched.
"""

from __future__ import annotations

import json
import os
import time

import duckdb
import pandas as pd
import pyreadr
import pytest

from retail import ingest

ROWS = 5


@pytest.fixture
def folders(tmp_path, monkeypatch):
    raw, landing = tmp_path / "raw", tmp_path / "landing"
    raw.mkdir()
    monkeypatch.setattr(ingest, "RAW_DIR", raw)
    monkeypatch.setattr(ingest, "LANDING_DIR", landing)
    monkeypatch.setattr(ingest, "LANDING_MANIFEST_PATH", landing / "manifest.json", raising=False)
    monkeypatch.delenv("RETAIL_SKIP_TABLES", raising=False)
    frame = pd.DataFrame({
        "product_id": [str(1000 + i) for i in range(ROWS)],
        "store_id": ["374"] * ROWS,
        "display_location": ["0"] * ROWS,
        "mailer_location": ["A"] * ROWS,
        "week": list(range(1, ROWS + 1)),
    })
    pyreadr.write_rds(str(raw / "promotions.rds"), frame)
    return raw, landing


def _rows(path) -> int:
    return duckdb.sql(f"SELECT count(*) FROM read_parquet('{path.as_posix()}')").fetchall()[0][0]


def _manifest(landing) -> dict:
    return json.loads((landing / "manifest.json").read_text())


def test_first_land_records_mode_hash_and_rows(folders):
    raw, landing = folders
    ingest.land(("promotions",))
    entry = _manifest(landing)["promotions"]
    assert entry["mode"] == "real"
    assert entry["rows"] == ROWS
    assert entry["raw_sha256"] == ingest._sha256(raw / "promotions.rds")
    assert _rows(landing / "promotions.parquet") == ROWS


def test_unchanged_raw_file_is_not_reconverted(folders):
    ingest.land(("promotions",))
    assert ingest.land(("promotions",)) == {}


def test_f02_newer_placeholder_forces_reconversion(folders, monkeypatch):
    """F02: a cached raw file plus a newer empty placeholder must not pass as data."""
    raw, landing = folders
    ingest.land(("promotions",))

    # A skipped run (as in the CI data pipeline) writes an empty placeholder...
    monkeypatch.setenv("RETAIL_SKIP_TABLES", "promotions")
    time.sleep(0.05)
    ingest.land(("promotions",))
    assert _rows(landing / "promotions.parquet") == 0
    assert _manifest(landing)["promotions"]["mode"] == "placeholder"
    assert os.path.getmtime(landing / "promotions.parquet") > os.path.getmtime(raw / "promotions.rds")

    # ...and the next full run must convert the cached raw file again.
    monkeypatch.delenv("RETAIL_SKIP_TABLES")
    assert ingest.land(("promotions",)) == {"promotions": ROWS}
    assert _rows(landing / "promotions.parquet") == ROWS
    assert _manifest(landing)["promotions"]["mode"] == "real"


def test_f02_placeholder_without_manifest_forces_reconversion(folders):
    """A placeholder left by an older version (no manifest at all) is not trusted either."""
    raw, landing = folders
    landing.mkdir()
    duckdb.sql(f"SELECT {ingest.EMPTY_SCHEMAS['promotions']} WHERE FALSE").write_parquet(
        str(landing / "promotions.parquet"))
    assert ingest.land(("promotions",)) == {"promotions": ROWS}
    assert _rows(landing / "promotions.parquet") == ROWS


def test_changed_raw_file_forces_reconversion(folders):
    raw, landing = folders
    ingest.land(("promotions",))
    frame = pyreadr.read_r(str(raw / "promotions.rds"))[None]
    pyreadr.write_rds(str(raw / "promotions.rds"), frame.head(2))
    assert ingest.land(("promotions",)) == {"promotions": 2}
    assert _manifest(landing)["promotions"]["rows"] == 2


def test_parquet_overwritten_behind_the_manifest_is_reconverted(folders):
    raw, landing = folders
    ingest.land(("promotions",))
    duckdb.sql(f"SELECT {ingest.EMPTY_SCHEMAS['promotions']} WHERE FALSE").write_parquet(
        str(landing / "promotions.parquet"))
    assert ingest.land(("promotions",)) == {"promotions": ROWS}
