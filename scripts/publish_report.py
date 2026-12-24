"""R3-06: publish the Direct Lake model and the report to the Fabric workspace.

    python scripts/publish_report.py            # build, publish both, reload the model
    python scripts/publish_report.py --dry-run  # show what would be sent, send nothing

It builds powerbi/build/ (powerbi/tools/make_direct_lake.py), creates the semantic model and
the report in FABRIC_WORKSPACE, or updates them if they are there, binds the report to that
model, then refreshes the model so that it reads the newest Warehouse tables. A refresh of a
Direct Lake model copies no data. It signs in with `az login`; settings come from the
environment (docs/fabric_setup.md). No ID or address is printed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "powerbi" / "tools"))

import make_direct_lake  # noqa: E402

FABRIC = "https://api.fabric.microsoft.com"
POWER_BI = "https://api.powerbi.com"
SCOPES = {FABRIC: f"{FABRIC}/.default", POWER_BI: "https://analysis.windows.net/powerbi/api/.default"}
MODEL_NAME = make_direct_lake.NAME
REPORT_NAME = "Grocery Retail Analytics"
_tokens: dict[str, tuple[str, float]] = {}


def token(service: str) -> str:
    from azure.identity import AzureCliCredential

    value, expires = _tokens.get(service, ("", 0))
    if expires < time.time() + 300:
        got = AzureCliCredential(process_timeout=60).get_token(SCOPES[service])
        value, expires = got.token, got.expires_on
        _tokens[service] = value, expires
    return value


def call(service: str, method: str, path: str, body: dict | None = None) -> dict:
    """One REST call; a long-running Fabric operation is followed to its end."""
    import requests

    def send(verb: str, url: str, payload: dict | None = None):
        return requests.request(verb, url, headers={"Authorization": f"Bearer {token(service)}"},
                                json=payload, timeout=180)

    response = send(method, service + path, body)
    label = f"{method} {path.rsplit('/', 1)[-1]}"
    if response.status_code == 202 and "x-ms-operation-id" in response.headers:
        operation = f"{service}/v1/operations/{response.headers['x-ms-operation-id']}"
        state: dict = {}
        for _ in range(120):
            time.sleep(3)
            state = send("GET", operation).json()
            if state.get("status") in ("Succeeded", "Failed"):
                break
        if state.get("status") != "Succeeded":
            raise SystemExit(f"{label}: {state.get('status')} {state.get('error')}")
        return {}
    if not response.ok:
        raise SystemExit(f"{label}: {response.status_code} {response.text[:600]}")
    return response.json() if response.content else {}


def workspace_id() -> str:
    wanted = os.environ["FABRIC_WORKSPACE"]
    found = [w["id"] for w in call(FABRIC, "GET", "/v1/workspaces")["value"] if wanted in (w["id"], w["displayName"])]
    if not found:
        raise SystemExit("FABRIC_WORKSPACE was not found")
    return found[0]


def find(workspace: str, kind: str, name: str) -> str | None:
    items = call(FABRIC, "GET", f"/v1/workspaces/{workspace}/items?type={kind}")["value"]
    return next((i["id"] for i in items if i["displayName"] == name), None)


def parts(folder: Path, replace: dict[str, str] | None = None) -> list[dict]:
    """The files of one item as API parts. .platform is left out: the API call names the item."""
    out = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = path.relative_to(folder).as_posix()
        if rel == ".platform" or rel.startswith(".pbi/"):
            continue
        data = (replace or {}).get(rel, "").encode() or path.read_bytes()
        out.append({"path": rel, "payload": base64.b64encode(data).decode(), "payloadType": "InlineBase64"})
    return out


def report_binding(model: str) -> str:
    return json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {"byConnection": {"connectionString": f"semanticmodelid={model}"}},
    }, indent=2)


def put(workspace: str, kind: str, name: str, item_parts: list[dict]) -> str:
    """Create the item, or replace the definition of the one with this name."""
    existing, definition = find(workspace, kind, name), {"parts": item_parts}
    if existing:
        call(FABRIC, "POST", f"/v1/workspaces/{workspace}/items/{existing}/updateDefinition", {"definition": definition})
    else:
        call(FABRIC, "POST", f"/v1/workspaces/{workspace}/items",
             {"displayName": name, "type": kind, "definition": definition})
    print(f"  {kind} '{name}': {'updated' if existing else 'created'}, {len(item_parts)} files", flush=True)
    found = existing or find(workspace, kind, name)
    if not found:
        raise SystemExit(f"{kind} '{name}' was not found after publishing")
    return found


def refresh(workspace: str, model: str) -> None:
    path = f"/v1.0/myorg/groups/{workspace}/datasets/{model}/refreshes"
    call(POWER_BI, "POST", path, {"notifyOption": "NoNotification"})
    for _ in range(60):
        time.sleep(3)
        latest = call(POWER_BI, "GET", path + "?$top=1")["value"]
        if latest and latest[0]["status"] != "Unknown":  # Unknown = still running
            break
    if not latest or latest[0]["status"] != "Completed":
        raise SystemExit(f"model refresh: {latest}")
    print("  model refreshed: it reads the current Warehouse tables", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    build = make_direct_lake.build()
    model_parts = parts(build / f"{MODEL_NAME}.SemanticModel")
    report_folder = build / f"{MODEL_NAME}.Report"
    if args.dry_run:
        print(f"would publish {len(model_parts)} model files and {len(parts(report_folder))} report files")
        return 0
    print(f"Publishing to workspace {os.environ['FABRIC_WORKSPACE']}", flush=True)
    workspace = workspace_id()
    model = put(workspace, "SemanticModel", MODEL_NAME, model_parts)
    refresh(workspace, model)
    put(workspace, "Report", REPORT_NAME, parts(report_folder, {"definition.pbir": report_binding(model)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
