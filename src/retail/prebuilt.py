"""A ready-made warehouse for the hosted app, so a sleeping app wakes in seconds instead of minutes.

GitHub Actions builds and tests the warehouse after every merge to `main`, then attaches it to the
`app-data` release (.github/workflows/data-pipeline.yml). The file name carries a fingerprint of
everything that shapes the warehouse, so the app never loads a copy made by other code: when there is
no file for its own fingerprint, it builds the warehouse itself. The copy has no promotions listings.

    python -m retail.prebuilt dist     write the file for the current code and warehouse
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import duckdb

from retail.config import PROJECT_ROOT, QUALITY_REPORT_PATH, WAREHOUSE_PATH, skipped_tables

logger = logging.getLogger(__name__)

RELEASE_URL = "https://github.com/Skpkush/grocery-retail-analytics/releases/download/app-data"
FOLDERS = ("models", "macros", "seeds", "snapshots", "tests/dbt")
FILES = ("dbt_project.yml", "packages.yml", "package-lock.yml", "src/retail/config.py", "src/retail/ingest.py",
         "src/retail/quality.py", "src/retail/transform.py")
WAREHOUSE, REPORT = "warehouse.duckdb", "quality_report.json"


def fingerprint(root: Path = PROJECT_ROOT) -> str:
    """The same on every machine: line endings and folder order do not count."""
    paths = [root / name for name in FILES]
    for folder in FOLDERS:
        paths += [p for p in (root / folder).rglob("*") if p.is_file()]
    digest = hashlib.sha256()
    for name, path in sorted((p.relative_to(root).as_posix(), p) for p in paths if p.exists()):
        content = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(f"{name}\0{len(content)}\0".encode() + content)
    return digest.hexdigest()[:16]


def file_name() -> str:
    return f"warehouse-{fingerprint()}.zip"


def pack(folder: Path) -> Path:
    if skipped_tables() != {"promotions"}:
        raise SystemExit("Set RETAIL_SKIP_TABLES=promotions: the hosted app runs without the promotions listings.")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / file_name()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(WAREHOUSE_PATH, WAREHOUSE)
        archive.write(QUALITY_REPORT_PATH, REPORT)
    return target


def fetch(base_url: str = RELEASE_URL, timeout: int = 60) -> bool:
    """Put the ready-made warehouse in place. False when there is none for this code, or it is not usable."""
    if skipped_tables() != {"promotions"}:
        return False  # the caller wants the promotions listings too
    url = f"{base_url}/{file_name()}"
    WAREHOUSE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WAREHOUSE_PATH.parent) as temp:
        folder = Path(temp)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response, (folder / "copy.zip").open("wb") as out:
                shutil.copyfileobj(response, out)
            with zipfile.ZipFile(folder / "copy.zip") as archive:
                for name in (WAREHOUSE, REPORT):
                    archive.extract(name, folder)
            with duckdb.connect(str(folder / WAREHOUSE), read_only=True) as con:
                if not con.execute("SELECT COUNT(*) FROM fct_sales").fetchone()[0]:
                    raise ValueError("fct_sales is empty")
        except (OSError, KeyError, ValueError, zipfile.BadZipFile, duckdb.Error) as exc:
            logger.warning("no ready-made warehouse (%s); building it instead", exc)
            return False
        (folder / REPORT).replace(QUALITY_REPORT_PATH)
        (folder / WAREHOUSE).replace(WAREHOUSE_PATH)  # last: its presence tells the app that all is ready
    return True


if __name__ == "__main__":
    print(pack(Path(sys.argv[1] if len(sys.argv) > 1 else "dist")))
