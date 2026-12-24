"""Release: build and test in a staging schema, promote only a clean build (R2-05).

Failure scenario F09: a run that fails after staging, or a test that fails,
leaves the last good release live, and a retry adds no duplicates.

    1. dbt build --vars '{release_stage: true}'
       Builds and tests everything in <schema>_staging (macros/release.sql).
       The live schema, which Power BI and the app read, is not touched.
    2. If any model, test or snapshot failed: log the release as "blocked" in
       <schema>.release_log and stop. The live schema keeps the last good release.
    3. Otherwise: dbt run-operation promote_release. In one transaction, every
       live table is replaced by its staged copy and the release is logged as
       "promoted". If the promotion fails part-way, it is rolled back, logged as
       "failed", and the live schema is still the last good release.

A retry is the same command. The staged build is idempotent (incremental models
replace their window, R1-03) and promotion replaces whole tables, so a retry
never duplicates rows.

An incremental release rereads only the latest days of sales and the latest
promotion week, so it misses a correction older than that, and nothing warns about
it (failure scenario F04). A full refresh reads every row again behind the same gate
and promotion. It is the default on Fabric, where it takes about as long; DuckDB releases
are incremental unless --full-refresh is given.

    python -m retail.release                    # default target (DuckDB dev)
    python -m retail.release --target fabric    # Fabric Warehouse, full refresh
    python -m retail.release --full-refresh     # DuckDB: the source corrected old data
    python -m retail.release --target fabric --incremental   # Fabric: latest days only
    python -m retail.release --stage-only       # build and test; promote nothing
    python -m retail.release --rehearse-fault-after 5   # R2-08: promotion fails after 5 tables

Extra arguments after `--` go to every dbt command (e.g. --target-path).
The outcome is written to <target-path>/release.json.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from retail.config import PROJECT_ROOT

logger = logging.getLogger("retail")


@dataclass
class Release:
    release_id: str
    target: str | None
    full_refresh: bool = False
    status: str = "started"  # staged | promoted | blocked | failed
    failed_nodes: list[str] = field(default_factory=list)
    skipped: int = 0
    warnings: int = 0
    passed: int = 0
    detail: str = ""


def _git_sha() -> str:
    result = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT,
                            capture_output=True, text=True, check=False)
    return result.stdout.strip() or "nogit"


def _dbt(args: list[str], target: str | None, extra: list[str]) -> subprocess.CompletedProcess:
    command = [sys.executable, "-c", "from dbt.cli.main import cli; cli()", *args,
               *(["--target", target] if target else []), *extra]
    result = subprocess.run(command, cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    return result


def _target_path(extra: list[str]) -> Path:
    if "--target-path" in extra:
        return Path(extra[extra.index("--target-path") + 1])
    return PROJECT_ROOT / "target"


def _results(release: Release, extra: list[str]) -> None:
    """Failed nodes, skips, warnings and passes from the staged build's run_results.json."""
    path = _target_path(extra) / "run_results.json"
    if not path.exists():
        release.failed_nodes = ["dbt build wrote no run_results.json"]
        return
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    # unique_id is <type>.<project>.<name>[.<hash>]; the name is the readable part.
    release.failed_nodes = [r["unique_id"].split(".")[2] for r in results
                            if r["status"] in ("error", "fail", "runtime error")]
    release.skipped = sum(r["status"] == "skipped" for r in results)
    release.warnings = sum(r["status"] == "warn" for r in results)
    release.passed = sum(r["status"] in ("success", "pass") for r in results)


def run(target: str | None = None, stage_only: bool = False, extra: list[str] | None = None,
        fault_after: int | None = None, full_refresh: bool | None = None) -> Release:
    extra = extra or []
    if full_refresh is None:  # not chosen: Fabric rebuilds history, so no old correction is missed (F04)
        full_refresh = target == "fabric"
    release = Release(f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{_git_sha()}", target, full_refresh)
    logger.info("release %s: staged build and tests%s", release.release_id,
                " (full refresh)" if full_refresh else " (incremental)")

    # Unit tests are DuckDB SQL fixtures (R2-01): they run on DuckDB and in CI, not on Fabric.
    skip = ["--exclude-resource-type", "unit_test"] if target == "fabric" else []
    # Only the build takes --full-refresh: dbt run-operation (promotion, log) has no such option.
    backfill = ["--full-refresh"] if full_refresh else []
    build = _dbt(["build", *skip, *backfill, "--vars", json.dumps({"release_stage": True})], target, extra)
    _results(release, extra)
    if build.returncode != 0 or release.failed_nodes or release.skipped:
        release.status = "blocked"
        release.detail = (f"{len(release.failed_nodes)} failed, {release.skipped} skipped: "
                          + ", ".join(release.failed_nodes[:40]))
        _log(release, target, extra)
        logger.error("release %s blocked: %s. The live schema keeps the last good release.",
                     release.release_id, release.detail)
        return release

    if stage_only:
        release.status = "staged"
        logger.info("release %s staged (%d passed, %d warnings); not promoted (--stage-only)",
                    release.release_id, release.passed, release.warnings)
        return release

    fault = ["--vars", json.dumps({"release_fault_after": fault_after})] if fault_after else []
    promote = _dbt(["run-operation", "promote_release", "--args",
                    json.dumps({"release_id": release.release_id}), *fault], target, extra)
    if promote.returncode != 0:
        release.status = "failed"
        release.detail = "promotion failed and was rolled back: " + _last_error(promote)
        _log(release, target, extra)
        logger.error("release %s: %s", release.release_id, release.detail)
        return release
    release.status = "promoted"
    logger.info("release %s promoted (%d passed, %d warnings)", release.release_id, release.passed,
                release.warnings)
    return release


def _last_error(result: subprocess.CompletedProcess) -> str:
    lines = [line.strip() for line in (result.stdout + result.stderr).splitlines() if line.strip()]
    errors = [line for line in lines if "error" in line.lower()]
    return (errors or lines or ["no output"])[-1][-500:]


def _log(release: Release, target: str | None, extra: list[str]) -> None:
    result = _dbt(["run-operation", "log_release", "--args",
                   json.dumps({"release_id": release.release_id, "status": release.status,
                               "detail": release.detail})], target, extra)
    if result.returncode != 0:
        logger.error("could not write release_log: %s", _last_error(result))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    argv = sys.argv[1:]
    extra = argv[argv.index("--") + 1:] if "--" in argv else []
    argv = argv[:argv.index("--")] if "--" in argv else argv
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", help="dbt target (default: the profile's default)")
    history = parser.add_mutually_exclusive_group()
    history.add_argument("--full-refresh", action="store_true", default=None, dest="full_refresh",
                         help="rebuild every row, so old corrections are picked up (F04); default on Fabric")
    history.add_argument("--incremental", action="store_false", default=None, dest="full_refresh",
                         help="reload only the latest days and promotion week; default on DuckDB")
    parser.add_argument("--stage-only", action="store_true", help="build and test in staging; promote nothing")
    parser.add_argument("--rehearse-fault-after", type=int, metavar="N",
                        help="recovery rehearsal: make the promotion fail after N tables (rolled back)")
    args = parser.parse_args(argv)
    release = run(args.target, args.stage_only, extra, args.rehearse_fault_after, args.full_refresh)
    out = _target_path(extra) / "release.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(asdict(release), indent=2), encoding="utf-8")
    print(json.dumps(asdict(release), indent=2))
    raise SystemExit(0 if release.status in ("promoted", "staged") else 1)


if __name__ == "__main__":
    main()
