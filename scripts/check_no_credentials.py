"""Check that no credential is in Git (R2-06): the tracked files, and optionally every commit.

The repository holds only the *names* of settings. Values live in GitHub secrets
and variables, or in the shell of whoever runs the project (docs/fabric_setup.md).
This check fails when it finds anything that looks like a value:

  - credential formats: Microsoft Entra client secrets, OpenAI and GitHub tokens,
    private keys, Azure storage keys and SAS signatures, JWT bearer tokens;
  - a password or secret written into a connection string or a setting
    (`client_secret: abc...`), unless the value is a reference such as
    `{{ env_var(...) }}`, `${{ secrets.X }}` or `os.getenv(...)`;
  - files that only ever hold secrets: .env, *.pem, *.pfx, *.key, secrets.toml.

    python scripts/check_no_credentials.py              # tracked files (CI runs this)
    python scripts/check_no_credentials.py --history    # also every commit on every branch

Exit code 0 when nothing is found. Findings are printed with the value masked.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Credential formats that are never legitimate in a repository.
FORMATS = {
    "Microsoft Entra client secret": r"(?<![A-Za-z0-9_~.-])[A-Za-z0-9_~.]{3}\dQ~[A-Za-z0-9_~.-]{31,34}",
    "OpenAI API key": r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{50,})",
    "private key": r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----",
    "Azure storage account key": r"AccountKey=[A-Za-z0-9+/]{40,}={0,2}",
    "Azure SAS signature": r"[?&]sig=[A-Za-z0-9%+/]{30,}",
    "JWT bearer token": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
}

# A value assigned to a secret-sounding name, in code, YAML, JSON, TOML or a connection string.
ASSIGNMENT = re.compile(
    r"""(?ix)
    \b(?P<name>[a-z0-9_]*(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|token))
    ["']?\s*(?:=|:)\s*
    (?P<value>"[^"\n]*"|'[^'\n]*'|[^\s;,"'\#)]+)
    """)

# Values that are references to a secret held elsewhere, or obviously not secrets.
REFERENCE = re.compile(
    r"""(?ix)^(
        \$\{\{.*|\{\{.*|\$\{?[A-Z_]+\}?|%[A-Z_]+%|<[^>]*>|\[[^\]]*\]
        |os\.(?:getenv|environ).*|env_var\(.*|getenv\(.*|secrets\.[A-Z_]+.*|vars\.[A-Z_]+.*
        |true|false|none|null|""|''|\*+|x+|\.\.\.|-+
    )$""")
# In Python, an unquoted value is a variable, attribute or call (`token = get_token()`).
# Elsewhere (YAML, .env, connection strings) an unquoted value is the literal itself.
PY_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*(?:\[.*\]|\(.*\)?)?$")

SECRET_FILES = re.compile(r"(?i)(^|/)(\.env(\..*)?|.*\.(pem|pfx|p12|key)|secrets\.toml|credentials\.json)$")
EXAMPLE_FILES = re.compile(r"(?i)\.(example|sample|template)$")

# Paths whose content is data or generated, scanned for formats only.
FORMATS_ONLY = re.compile(r"(?i)\.(csv|parquet|log|ipynb|pbix|svg|png|jpg|tmdl|json)$")


def mask(value: str) -> str:
    value = value.strip("\"'")
    return value[:3] + "…" + f"({len(value)} chars)" if len(value) > 6 else "…"


def scan_text(path: str, text: str) -> list[str]:
    findings = []
    formats_only = bool(FORMATS_ONLY.search(path))
    for number, line in enumerate(text.splitlines(), 1):
        for label, pattern in FORMATS.items():
            for match in re.finditer(pattern, line):
                findings.append(f"{path}:{number}: {label}: {mask(match.group(0))}")
        if formats_only or "noqa: credential" in line:
            continue
        for match in ASSIGNMENT.finditer(line):
            value = match.group("value").strip()
            literal = value.strip("\"'")
            quoted = value[:1] in "\"'"
            if len(literal) < 8 or REFERENCE.match(literal):
                continue
            if quoted and " " in literal:
                continue  # a sentence, not a credential
            if not quoted and path.endswith(".py") and PY_NAME.match(value):
                continue  # a Python name, not a literal
            findings.append(f"{path}:{number}: value for `{match.group('name')}`: {mask(literal)}")
    return findings


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def scan_tree() -> list[str]:
    findings = []
    for path in tracked_files():
        if SECRET_FILES.search(path) and not EXAMPLE_FILES.search(path):
            findings.append(f"{path}: a file that only holds secrets is tracked")
            continue
        try:
            text = (ROOT / path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue  # binary or deleted in the working tree
        findings += scan_text(path, text)
    return findings


def scan_history() -> tuple[list[str], int]:
    """Every line ever added on any branch (git log -p --all), checked for credential formats.

    Only the formats are checked here: an old assignment that has since become a
    reference is already covered by scanning the tree."""
    commits = subprocess.run(["git", "rev-list", "--all", "--count"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.strip()
    log = subprocess.run(["git", "log", "--all", "-p", "--no-color", "--no-ext-diff", "--format=commit %h"],
                         cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8", "replace")
    findings, commit, path = [], "?", "?"
    names = set()
    for line in log.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1]
        elif line.startswith("+++ b/"):
            path = line[6:]
            if SECRET_FILES.search(path) and not EXAMPLE_FILES.search(path):
                names.add(f"{commit} {path}: a file that only holds secrets was committed")
        elif line.startswith("+") and not line.startswith("+++"):
            for label, pattern in FORMATS.items():
                for match in re.finditer(pattern, line):
                    findings.append(f"{commit} {path}: {label}: {mask(match.group(0))}")
    return findings + sorted(names), int(commits)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--history", action="store_true", help="also scan every commit on every branch")
    args = parser.parse_args()
    files = tracked_files()
    findings = scan_tree()
    print(f"Tracked files: {len(files)} scanned, {len(findings)} findings.")
    if args.history:
        history, commits = scan_history()
        print(f"History: {commits} commits (all branches) scanned, {len(history)} findings.")
        findings += history
    for finding in findings:
        print(f"  {finding}")
    print("No credential found." if not findings else "Credentials or secret files found: remove them, "
          "rotate the secret, and keep only the setting's name in Git.")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
