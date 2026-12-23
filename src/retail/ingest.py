"""Extract: download the Complete Journey source files and land them as Parquet.

The source is the CC0 ``completejourney`` package (84.51° / dunnhumby data).
Raw files are kept byte-for-byte with a SHA-256 manifest, so any later change
upstream is detected instead of silently altering the numbers. A second
manifest in data/landing/ records whether each landed Parquet file is real data
or a skipped-run placeholder, so a placeholder is never reused as data.

    python -m retail.ingest            # download missing files, land Parquet
    python -m retail.ingest --force    # re-download everything
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import urllib.request
from datetime import UTC, datetime

import duckdb
import pyreadr

from retail.config import (
    EMPTY_SCHEMAS,
    LANDING_DIR,
    RAW_DIR,
    SOURCE_BASE_URL,
    SOURCE_FILES,
    skipped_tables,
)

logger = logging.getLogger("retail")
MANIFEST_PATH = RAW_DIR / "manifest.json"  # what was downloaded
LANDING_MANIFEST_PATH = LANDING_DIR / "manifest.json"  # what each landed file is


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256(path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(force: bool = False) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST_PATH.read_text()) if MANIFEST_PATH.exists() else {}
    for name, filename in SOURCE_FILES.items():
        target = RAW_DIR / filename
        if (target.exists() and not force) or name in skipped_tables():
            continue
        url = f"{SOURCE_BASE_URL}/{filename}"
        logger.info("downloading %s", url)
        tmp = target.with_suffix(target.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)  # noqa: S310 - fixed https source
        tmp.replace(target)
        manifest[name] = {
            "file": filename,
            "url": url,
            "bytes": target.stat().st_size,
            "sha256": _sha256(target),
            "downloaded_at": _now(),
        }
    for name, entry in manifest.items():
        if not (RAW_DIR / entry["file"]).exists() and name in skipped_tables():
            continue
        current = _sha256(RAW_DIR / entry["file"])
        if current != entry["sha256"]:
            raise RuntimeError(f"{entry['file']} changed on disk (checksum mismatch).")
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2))
    return manifest


def _parquet_rows(path) -> int:
    return duckdb.sql(f"SELECT count(*) FROM read_parquet('{path.as_posix()}')").fetchall()[0][0]


def read_landing_manifest() -> dict:
    """What each landed file is: real data (with the raw file's hash) or a placeholder."""
    if LANDING_MANIFEST_PATH.exists():
        return json.loads(LANDING_MANIFEST_PATH.read_text())
    return {}


def _write_landing_manifest(manifest: dict) -> None:
    tmp = LANDING_MANIFEST_PATH.with_suffix(".json.part")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    tmp.replace(LANDING_MANIFEST_PATH)


def _stale_reason(target, raw_sha256: str, entry: dict | None) -> str | None:
    """Why a landed file cannot be reused, or None when it is current real data.

    File times are not used: a placeholder written by a skipped run is newer than
    the cached raw file, and must still never pass as data.
    """
    if not target.exists():
        return "not landed yet"
    if entry is None:
        return "no manifest entry"
    if entry.get("mode") != "real":
        return f"landed file is a {entry.get('mode')}"
    if entry.get("raw_sha256") != raw_sha256:
        return "raw file changed"
    if _parquet_rows(target) != entry.get("rows"):
        return "landed row count differs from the manifest"
    return None


def land(names: tuple[str, ...] | None = None) -> dict[str, int]:
    """Convert each R file to Parquet without changing values or types.

    data/landing/manifest.json records, for every table, the mode ("real" or
    "placeholder"), the SHA-256 of the raw file it came from and its row count.
    A file is reused only when it is real data from the same raw file with the
    recorded number of rows; anything else is converted again. Returns the row
    count of every table converted in this call.
    """
    LANDING_DIR.mkdir(parents=True, exist_ok=True)
    manifest = read_landing_manifest()
    counts = {}
    for name in names or tuple(SOURCE_FILES):
        target = LANDING_DIR / f"{name}.parquet"
        if name in skipped_tables():
            # An empty file with the right columns keeps every dbt model valid. The
            # manifest marks it as a placeholder so no later run mistakes it for data.
            duckdb.sql(f"SELECT {EMPTY_SCHEMAS[name]} WHERE FALSE").write_parquet(str(target))
            manifest[name] = {"mode": "placeholder", "raw_sha256": None, "rows": 0,
                              "landed_at": _now()}
            _write_landing_manifest(manifest)
            logger.info("skipped %s (RETAIL_SKIP_TABLES): landed an empty placeholder", name)
            continue
        source = RAW_DIR / SOURCE_FILES[name]
        raw_sha256 = _sha256(source)
        reason = _stale_reason(target, raw_sha256, manifest.get(name))
        if reason is None:
            logger.info("landed %-22s (up to date)", name)
            continue
        result = pyreadr.read_r(str(source))
        frame = next(iter(result.values()))
        tmp = target.with_suffix(".parquet.part")
        frame.to_parquet(tmp, index=False)
        tmp.replace(target)
        manifest[name] = {"mode": "real", "raw_sha256": raw_sha256, "rows": len(frame),
                          "landed_at": _now()}
        _write_landing_manifest(manifest)
        counts[name] = len(frame)
        logger.info("landed %-22s %10s rows (%s)", name, f"{len(frame):,}", reason)
    return counts


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="Re-download every file.")
    args = parser.parse_args()
    download(force=args.force)
    land()


if __name__ == "__main__":
    main()
