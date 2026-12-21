"""No credential in Git (R2-06): the scanner finds planted secrets and passes the repository.

Every fake secret below is assembled at runtime, so this file never contains one.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_no_credentials as scanner  # noqa: E402

A = "aB3"  # building blocks for fake values
FAKE = {
    "entra": A + "8Q~" + "Zk9" * 11,
    "openai": "sk-" + "proj-" + "x1Y2" * 10,
    "github": "gh" + "p_" + "Q" * 36,
    "pem": "-----BEGIN " + "PRIVATE KEY-----",
    "storage": "AccountKey=" + "Zm9v" * 16 + "==",
    "jwt": "ey" + "J" + "hbGciOiJIUzI1NiJ9" + ".ey" + "J" + "zdWIiOiIxMjM0NTY3ODkwIn0" + "." + "sig_" * 5,
}


@pytest.mark.parametrize("kind", sorted(FAKE))
def test_credential_formats_are_found(kind):
    findings = scanner.scan_text("notes.md", f"value = {FAKE[kind]}\n")
    assert findings, kind
    assert FAKE[kind] not in "\n".join(findings), "the finding must not print the secret"


@pytest.mark.parametrize("line", [
    'client_secret: "' + "Sup3r" + "S3cretValue" + '"',
    "Server=tcp:x.datawarehouse.fabric.microsoft.com;Uid=me;Pwd=" + "Hunt3r2" + "Hunt3r2;",
    "OPENAI_API_KEY=" + "abcd1234" + "efgh5678",
    'password = "' + "correct-horse" + '-battery"',
])
def test_literal_secret_values_are_found(line):
    assert scanner.scan_text("profiles.yml", line + "\n"), line


@pytest.mark.parametrize(("path", "line"), [
    ("profiles.yml", """client_secret: "{{ env_var('DBT_ENV_SECRET_FABRIC_CLIENT_SECRET', '') }}\""""),
    ("fabric-load.yml", "DBT_ENV_SECRET_FABRIC_CLIENT_SECRET: ${{ secrets.FABRIC_CLIENT_SECRET }}"),
    ("app.py", 'api_key = os.getenv("OPENAI_API_KEY")'),
    ("loader.py", "token = credential.get_token(scope)"),
    ("loader.py", 'azure_client_secret = os.environ["DBT_ENV_SECRET_FABRIC_CLIENT_SECRET"]'),
    ("notes.yml", "secret: the client secret is kept in GitHub secrets, never here"),
    ("setup.md", "password: <your password>"),
])
def test_references_and_prose_are_not_findings(path, line):
    assert scanner.scan_text(path, line + "\n") == [], line


def test_secret_files_are_refused_but_examples_are_allowed():
    assert scanner.SECRET_FILES.search(".env") and not scanner.EXAMPLE_FILES.search(".env")
    assert scanner.SECRET_FILES.search("deploy/sp.pfx")
    assert scanner.EXAMPLE_FILES.search(".env.example")


def test_history_scan_finds_a_secret_that_was_committed_and_removed(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "test")
    (tmp_path / "config.yml").write_text(f"token_value: {FAKE['github']}\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "oops")
    (tmp_path / "config.yml").write_text("token_value: ${{ secrets.TOKEN }}\n", encoding="utf-8")
    git("commit", "-qam", "remove it")
    monkeypatch.setattr(scanner, "ROOT", tmp_path)

    assert scanner.scan_tree() == []  # the tree is clean now ...
    findings, commits = scanner.scan_history()
    assert commits == 2
    assert len(findings) == 1 and "GitHub token" in findings[0]  # ... but the history is not


def test_the_repository_holds_no_credential():
    assert scanner.scan_tree() == []


def test_ci_runs_the_credential_check_on_the_whole_history():
    import yaml

    job = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]["unit"]
    checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout"))
    assert checkout.get("with", {}).get("fetch-depth") == 0
    assert any("check_no_credentials.py --history" in s.get("run", "") for s in job["steps"])


def test_profiles_hold_no_fabric_value():
    """Every Fabric connection setting in profiles.yml comes from an environment variable."""
    import yaml

    fabric = yaml.safe_load((ROOT / "profiles.yml").read_text(encoding="utf-8"))["grocery_retail"]["outputs"]["fabric"]
    for key in ("server", "database", "schema", "authentication", "tenant_id", "client_id", "client_secret"):
        assert str(fabric[key]).startswith("{{ env_var("), key


def test_env_example_lists_every_setting_with_no_secret_value():
    import re

    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    values = dict(line.split("=", 1) for line in example.splitlines() if re.match(r"^[A-Z_]+=", line))
    read = set()
    for path in ("profiles.yml", "models/staging/_sources.yml", "macros/landed_at.sql", "src/retail/fabric_load.py",
                 ".github/workflows/fabric-load.yml", "src/retail/copilot.py"):
        text = (ROOT / path).read_text(encoding="utf-8")
        read |= set(re.findall(r"""(?:env_var\(|getenv\(|environ\[|environ\.get\()['"]((?:FABRIC|DBT_ENV_SECRET|OPENAI_API)\w*)""", text))
        read |= {name for name in re.findall(r"^\s+(FABRIC_\w+|DBT_ENV_SECRET_\w+):", text, flags=re.M)}
    assert read, "no settings found"
    assert read <= set(values), sorted(read - set(values))
    for name in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "DBT_ENV_SECRET_FABRIC_CLIENT_SECRET", "OPENAI_API_KEY",
                 "FABRIC_SQL_ENDPOINT", "FABRIC_WORKSPACE"):
        assert values[name] == "", name
