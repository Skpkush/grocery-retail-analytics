"""R2-04: the Lakehouse loader and its delivery manifest.

Runs the real loader (delta-rs Delta writer) against a local Lakehouse folder
with small landed files. The acceptance test is "a repeated delivery adds 0 rows".
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

pytest.importorskip("deltalake")
from deltalake import DeltaTable, write_deltalake  # noqa: E402

from retail import fabric_load  # noqa: E402
from retail.fabric_load import Lakehouse, deliver, read_manifest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TABLES = ("transactions", "demographics")


def _land(landing: Path, name: str, table: pa.Table, sha: str, mode: str = "real") -> None:
    landing.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, landing / f"{name}.parquet")
    path = landing / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {}
    manifest[name] = {"mode": mode, "raw_sha256": sha if mode == "real" else None,
                      "rows": table.num_rows, "landed_at": "2026-12-13T12:26:00+00:00"}
    path.write_text(json.dumps(manifest))


def _transactions(n: int) -> pa.Table:
    return pa.table({
        "household_id": pa.array([str(i % 3) for i in range(n)]),
        "sales_value": pa.array([1.25 * i for i in range(n)]),
        "transaction_timestamp": pa.array([datetime(2017, 3, 12, 6, 59, 59 - i % 60) for i in range(n)],
                                          pa.timestamp("ns")),
    })


def _demographics() -> pa.Table:
    return pa.table({"household_id": ["1", "2"],
                     "income": pa.array(["15-24K", "50-74K"]).dictionary_encode()})


@pytest.fixture
def setup(tmp_path):
    landing, lakehouse = tmp_path / "landing", Lakehouse((tmp_path / "lakehouse" / "Tables").as_posix())
    _land(landing, "transactions", _transactions(50), "sha-t1")
    _land(landing, "demographics", _demographics(), "sha-d1")
    return landing, lakehouse


def _state(lakehouse: Lakehouse, name: str) -> tuple[int, int]:
    table = DeltaTable(lakehouse.uri(name))
    return table.version(), table.to_pyarrow_dataset().count_rows()


def test_first_delivery_loads_every_table_and_records_it(setup):
    landing, lakehouse = setup
    result = {d.table_name: d for d in deliver(lakehouse, landing, TABLES)}
    assert {n: (d.action, d.rows_written, d.rows_after) for n, d in result.items()} == {
        "transactions": ("loaded", 50, 50), "demographics": ("loaded", 2, 2)}
    manifest = read_manifest(lakehouse)
    assert [(r["table_name"], r["action"], r["content_sha256"]) for r in manifest] == [
        ("demographics", "loaded", "sha-d1"), ("transactions", "loaded", "sha-t1")]
    assert all(r["landed_at"].tzinfo is not None for r in manifest)


def test_types_are_ones_delta_and_fabric_read(setup):
    landing, lakehouse = setup
    deliver(lakehouse, landing, TABLES)
    schema = DeltaTable(lakehouse.uri("transactions")).to_pyarrow_dataset().schema
    assert schema.field("transaction_timestamp").type == pa.timestamp("us", tz="UTC")
    value = DeltaTable(lakehouse.uri("transactions")).to_pyarrow_dataset().to_table()["transaction_timestamp"][0]
    assert value.as_py() == datetime(2017, 3, 12, 6, 59, 59, tzinfo=UTC)  # same instant, now marked UTC
    income = DeltaTable(lakehouse.uri("demographics")).to_pyarrow_dataset().schema.field("income").type
    assert income == pa.string()  # R factor: dictionary-encoded in the landed file


def test_repeated_delivery_adds_zero_rows(setup):
    """R2-04 acceptance: a repeated delivery adds 0 rows."""
    landing, lakehouse = setup
    deliver(lakehouse, landing, TABLES)
    before = {n: _state(lakehouse, n) for n in TABLES}
    repeat = deliver(lakehouse, landing, TABLES)
    assert [(d.action, d.rows_written) for d in repeat] == [("unchanged", 0), ("unchanged", 0)]
    assert {n: _state(lakehouse, n) for n in TABLES} == before  # same rows, same Delta version
    manifest = read_manifest(lakehouse)
    assert len(manifest) == 4
    assert sum(r["rows_written"] for r in manifest if r["action"] == "unchanged") == 0


def test_changed_delivery_replaces_the_table_without_duplicates(setup):
    landing, lakehouse = setup
    deliver(lakehouse, landing, TABLES)
    _land(landing, "transactions", _transactions(70), "sha-t2")
    result = {d.table_name: d for d in deliver(lakehouse, landing, TABLES)}
    assert (result["transactions"].action, result["transactions"].rows_after) == ("loaded", 70)
    assert _state(lakehouse, "transactions") == (1, 70)  # replaced, not 50 + 70
    assert result["demographics"].action == "unchanged"


def test_placeholder_is_never_loaded(setup):
    """A skipped run's empty placeholder (R1-01) leaves the last real delivery in place."""
    landing, lakehouse = setup
    deliver(lakehouse, landing, TABLES)
    _land(landing, "transactions", _transactions(0), "", mode="placeholder")
    result = {d.table_name: d for d in deliver(lakehouse, landing, TABLES)}
    assert (result["transactions"].action, result["transactions"].rows_after) == ("skipped_placeholder", 50)
    assert _state(lakehouse, "transactions") == (0, 50)


def test_a_run_that_stops_before_the_manifest_is_repaired_on_retry(setup, monkeypatch):
    landing, lakehouse = setup

    def fail(*args, **kwargs):
        raise RuntimeError("stopped after writing the tables")

    monkeypatch.setattr(fabric_load, "_write_manifest", fail)
    with pytest.raises(RuntimeError):
        deliver(lakehouse, landing, TABLES)
    monkeypatch.undo()
    assert read_manifest(lakehouse) == []
    retry = {d.table_name: d for d in deliver(lakehouse, landing, TABLES)}
    assert retry["transactions"].action == "loaded"
    assert _state(lakehouse, "transactions")[1] == 50  # reloaded in full, not doubled


def test_a_table_changed_outside_the_loader_is_reloaded(setup):
    landing, lakehouse = setup
    deliver(lakehouse, landing, TABLES)
    extra = DeltaTable(lakehouse.uri("transactions")).to_pyarrow_dataset().to_table().slice(0, 5)
    write_deltalake(lakehouse.uri("transactions"), extra, mode="append")
    result = {d.table_name: d for d in deliver(lakehouse, landing, TABLES)}
    assert result["transactions"].action == "loaded"
    assert _state(lakehouse, "transactions")[1] == 50


def test_missing_or_inconsistent_landing_stops_the_load(setup):
    landing, lakehouse = setup
    with pytest.raises(SystemExit, match="not landed"):
        deliver(lakehouse, landing, ("transactions", "products"))
    manifest = json.loads((landing / "manifest.json").read_text())
    manifest["transactions"]["rows"] = 51
    (landing / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(SystemExit, match="landing manifest says 51"):
        deliver(lakehouse, landing, ("transactions",))


def test_fabric_location_and_credentials_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("FABRIC_WORKSPACE", "retail-ws")
    monkeypatch.setenv("FABRIC_LAKEHOUSE", "retail_lakehouse")
    monkeypatch.delenv("DBT_ENV_SECRET_FABRIC_CLIENT_SECRET", raising=False)
    lakehouse = Lakehouse.from_env()
    assert lakehouse.uri("transactions") == (
        "abfss://retail-ws@onelake.dfs.fabric.microsoft.com/retail_lakehouse.Lakehouse/Tables/transactions")
    assert lakehouse.storage_options == {"use_fabric_endpoint": "true", "use_azure_cli": "true"}
    monkeypatch.setenv("FABRIC_TENANT_ID", "tenant")
    monkeypatch.setenv("FABRIC_CLIENT_ID", "client")
    monkeypatch.setenv("DBT_ENV_SECRET_FABRIC_CLIENT_SECRET", "from-a-secret")
    options = Lakehouse.from_env().storage_options
    assert options["azure_client_secret"] == "from-a-secret" and "use_azure_cli" not in options


def test_manifest_has_the_columns_dbt_freshness_reads():
    macro = (ROOT / "macros" / "landed_at.sql").read_text(encoding="utf-8")
    assert "dbo.delivery_manifest" in macro and "max(landed_at)" in macro and "table_name" in macro
    names = fabric_load.MANIFEST_SCHEMA.names
    assert {"table_name", "landed_at", "rows_written", "action"} <= set(names)


def test_no_workflow_step_hides_a_failure_behind_a_pipe():
    """GitHub's default shell has no pipefail, so `load | tee file` passed when the load failed."""
    import re

    import yaml

    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job in workflow["jobs"].values():
            for step in job["steps"]:
                if re.search(r"(?<!\|)\|(?!\|)", step.get("run", "")):
                    assert step.get("shell") == "bash" or "pipefail" in step["run"], (path.name, step.get("name"))


def test_scheduled_workflow_takes_credentials_from_secrets_only():
    import yaml

    text = (ROOT / ".github" / "workflows" / "fabric-load.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    assert workflow[True]["schedule"][0]["cron"]  # PyYAML reads the `on:` key as True
    job = workflow["jobs"]["load"]
    env = job["env"]
    for key in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "DBT_ENV_SECRET_FABRIC_CLIENT_SECRET"):
        assert env[key].startswith("${{ secrets."), key
    for key in ("FABRIC_WORKSPACE", "FABRIC_LAKEHOUSE"):
        assert env[key].startswith("${{ vars."), key
    assert any("python -m retail.fabric_load" in step.get("run", "") for step in job["steps"])
    assert job.get("permissions", workflow.get("permissions")) == {"contents": "read"}


def find_bash():
    """Git's own bash on Windows, where plain `bash` can be the Linux subsystem."""
    import shutil

    git = shutil.which("git")
    if os.name == "nt" and git:
        for folder in Path(git).resolve().parents:
            if (folder / "bin" / "bash.exe").exists():
                return str(folder / "bin" / "bash.exe")
        return None
    return shutil.which("bash")


@pytest.mark.parametrize("event, today, loads", [
    ("schedule", "2027-02-15", True),            # the last Monday of the trial
    ("schedule", "2027-02-19", True),
    ("schedule", "2027-02-22", False),           # the first Monday after it
    ("workflow_dispatch", "2027-02-22", True),   # started by hand: always allowed
])
def test_weekly_load_stops_when_the_trial_ends(tmp_path, event, today, loads):
    import subprocess

    import yaml

    bash = find_bash()
    if bash is None:
        pytest.skip("bash is not installed")
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "fabric-load.yml").read_text(encoding="utf-8"))
    job = workflow["jobs"]["load"]
    step = next(s for s in job["steps"] if s.get("id") == "settings")
    output = tmp_path / "output"
    env = {**os.environ, **dict.fromkeys(job["env"], "set"),
           "LAST_SCHEDULED_DAY": job["env"]["LAST_SCHEDULED_DAY"],
           "GITHUB_EVENT_NAME": event, "GITHUB_OUTPUT": output.as_posix()}
    script = f"date() {{ echo {today}; }}\n{step['run']}"
    subprocess.run([bash, "-e", "-c", script], env=env, check=True, capture_output=True, timeout=60)
    assert output.read_text(encoding="utf-8").strip() == f"configured={str(loads).lower()}"
