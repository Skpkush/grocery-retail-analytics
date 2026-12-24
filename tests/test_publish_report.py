"""R3-06: what the publishing and checking scripts send and accept. Nothing here connects to Fabric."""

from __future__ import annotations

import base64
import json
import sys

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import publish_report  # noqa: E402
import service_check  # noqa: E402


def test_parts_leave_out_local_files_and_replace_the_binding(tmp_path):
    for name in (".platform", ".pbi/localSettings.json", "definition.pbir", "definition/report.json"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("local", encoding="utf-8")
    sent = {p["path"]: base64.b64decode(p["payload"]).decode()
            for p in publish_report.parts(tmp_path, {"definition.pbir": publish_report.report_binding("model-id")})}
    assert set(sent) == {"definition.pbir", "definition/report.json"}
    reference = json.loads(sent["definition.pbir"])["datasetReference"]
    assert reference == {"byConnection": {"connectionString": "semanticmodelid=model-id"}}


@pytest.mark.parametrize("exists", [True, False])
def test_publishing_again_updates_instead_of_adding_a_copy(monkeypatch, exists):
    calls, items = [], [{"id": "r1", "displayName": "Report A"}] if exists else []

    def fake(service, method, path, body=None):
        calls.append((method, path.rsplit("/", 1)[-1]))
        if method == "POST" and path.endswith("/items"):
            items.append({"id": "r1", "displayName": body["displayName"]})
        return {"value": items}

    monkeypatch.setattr(publish_report, "call", fake)
    assert publish_report.put("ws", "Report", "Report A", []) == "r1"
    assert [c for c in calls if c[0] == "POST"] == [("POST", "updateDefinition" if exists else "items")]


def test_check_fails_on_a_wrong_missing_or_extra_value():
    sql = {"a": 1.0, "b": 2.0, "c": 3.0}
    rows = service_check.compare({"a": 1.0, "b": 2.1, "extra//x": None}, sql, {"a", "b", "c"})
    assert {r["check"]: r["match"] for r in rows} == {"a": True, "b": False, "c": False, "extra//x": False}


def test_stored_service_values_match_the_reconciled_ones():
    stored = json.loads((ROOT / "evidence" / "03_service" / "values.json").read_text(encoding="utf-8"))
    desktop = service_check._flatten(json.loads(
        (ROOT / "reports" / "powerbi_dax_results.json").read_text(encoding="utf-8")))
    rows = service_check.compare(stored["values"], desktop, set(desktop))
    assert len(rows) == len(desktop) and all(r["match"] for r in rows)
