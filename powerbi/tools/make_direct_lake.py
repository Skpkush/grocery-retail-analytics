"""Generate the Direct Lake semantic model from the Import model (R3-01).

The Import model (powerbi/Retail_Analytics.SemanticModel) is the single source:
tables, columns, measures, relationships, roles and calculation groups are
written once, there. This script copies it to
powerbi/Retail_Analytics_DirectLake.SemanticModel and changes only how data
arrives:

  - each Power Query partition (Parquet.Document over DataFolder) becomes a Direct
    Lake entity partition on the matching Warehouse table (pbi_*, see
    src/retail/export_powerbi.py EXPORTS); the calculation group and the field
    parameter are copied unchanged;
  - the DataFolder parameter becomes the shared expression DatabaseQuery,
    Sql.Database(<SQL endpoint>, <warehouse>);
  - compatibility level 1604, which Direct Lake requires.

The committed copy carries placeholders for the endpoint and warehouse, so no
environment detail is in Git. To publish, write a filled-in copy, with a report
bound to it, to powerbi/build/ (git-ignored):

    python powerbi/tools/make_direct_lake.py            # regenerate the committed model
    python powerbi/tools/make_direct_lake.py --check    # exit 1 if it is out of date (tests run this)
    python powerbi/tools/make_direct_lake.py --build    # powerbi/build/ with FABRIC_SQL_ENDPOINT,
                                                        # FABRIC_WAREHOUSE and FABRIC_SCHEMA filled in
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from retail.export_powerbi import EXPORTS  # noqa: E402

SOURCE = ROOT / "powerbi" / "Retail_Analytics.SemanticModel"
TARGET = ROOT / "powerbi" / "Retail_Analytics_DirectLake.SemanticModel"
REPORT = ROOT / "powerbi" / "Retail_Analytics.Report"
BUILD = ROOT / "powerbi" / "build"
NAME = "Retail_Analytics_DirectLake"
PLACEHOLDER_ENDPOINT = "<FABRIC_SQL_ENDPOINT>"
PLACEHOLDER_WAREHOUSE = "<FABRIC_WAREHOUSE>"
DEFAULT_SCHEMA = "retail"
COMPATIBILITY_LEVEL = 1604

PARTITION = re.compile(
    r"(?P<indent>\t)partition (?P<name>.+?) = m\r?\n"
    r"(?:\t\t.*\r?\n|\s*\r?\n)*?"          # mode, source = and the M lines
    r"\t\t\t\t\s*in\r?\n\t\t\t\t\s*\w+\r?\n",
)
PARQUET_FILE = re.compile(r'DataFolder & "(?P<file>[\w]+)\.parquet"')


def direct_lake_partition(name: str, entity: str, schema: str) -> str:
    return (f"\tpartition {name} = entity\n"
            f"\t\tmode: directLake\n"
            f"\t\tsource\n"
            f"\t\t\tentityName: {entity}\n"
            f"\t\t\tschemaName: {schema}\n"
            f"\t\t\texpressionSource: DatabaseQuery\n")


def convert_table(text: str, schema: str) -> str:
    def replace(match: re.Match) -> str:
        block = match.group(0)
        file = PARQUET_FILE.search(block)
        if not file or file.group("file") not in EXPORTS:
            raise SystemExit(f"No warehouse table for partition {match.group('name')}: {block[:120]!r}")
        return direct_lake_partition(match.group("name"), EXPORTS[file.group("file")], schema)

    text = text.replace("\r\n", "\n")
    converted, count = PARTITION.subn(replace, text)
    if count != len(re.findall(r"^\tpartition .+ = m$", text, flags=re.M)):
        raise SystemExit("A Power Query partition was not recognised; update PARTITION in make_direct_lake.py")
    # Calculation groups (partition = calculationGroup) and field parameters (partition =
    # calculated, a DAX table that reads no Direct Lake column) are kept as they are: Direct
    # Lake on SQL supports both.
    # Import-only annotations about Power Query results.
    converted = re.sub(r"\n\tannotation PBI_ResultType = Table\n", "\n", converted)
    converted = re.sub(r"\n\tannotation PBI_NavigationStepName = .*\n", "\n", converted)
    return converted


def expressions(endpoint: str, warehouse: str) -> str:
    return ("/// The Fabric Warehouse that holds the pbi_* tables (dbt, models/marts/powerbi).\n"
            "/// Placeholders in Git; `make_direct_lake.py --build` fills them from the environment.\n"
            "expression DatabaseQuery =\n"
            "\t\tlet\n"
            f'\t\t    database = Sql.Database("{endpoint}", "{warehouse}")\n'
            "\t\tin\n"
            "\t\t    database\n"
            "\tlineageTag: 6d2b9f41-7a3c-4e58-9b06-1c8e4f2a7d35\n\n"
            "\tannotation PBI_IncludeFutureArtifacts = False\n")


def model_tmdl(text: str) -> str:
    text = text.replace("\r\n", "\n")
    text = re.sub(r'\nannotation PBI_QueryOrder = .*\n', "\n", text)
    return text.replace("/// Complete Journey", "/// Direct Lake copy of the Import model (make_direct_lake.py). Complete Journey")


def database_tmdl(text: str) -> str:
    text = text.replace("\r\n", "\n")
    text = re.sub(r"compatibilityLevel: \d+", f"compatibilityLevel: {COMPATIBILITY_LEVEL}", text)
    return text.replace("Measures mirror", "Direct Lake on the Fabric Warehouse. Measures mirror")


def platform(display_name: str, kind: str) -> str:
    logical_id = uuid.uuid5(uuid.NAMESPACE_URL, f"retail-analytics/{display_name}/{kind}")
    return ('{\n  "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/'
            'platformProperties/2.0.0/schema.json",\n'
            f'  "metadata": {{\n    "type": "{kind}",\n    "displayName": "{display_name}"\n  }},\n'
            f'  "config": {{\n    "version": "2.0",\n    "logicalId": "{logical_id}"\n  }}\n}}\n')


def generate(endpoint: str = PLACEHOLDER_ENDPOINT, warehouse: str = PLACEHOLDER_WAREHOUSE,
             schema: str = DEFAULT_SCHEMA) -> dict[str, str]:
    """Every file of the Direct Lake model: relative path -> content (LF line endings)."""
    files: dict[str, str] = {}
    source = SOURCE / "definition"
    for path in sorted(source.rglob("*.tmdl")):
        rel = path.relative_to(SOURCE).as_posix()
        text = path.read_text(encoding="utf-8")
        if path.name == "expressions.tmdl":
            files[rel] = expressions(endpoint, warehouse)
        elif path.name == "model.tmdl":
            files[rel] = model_tmdl(text)
        elif path.name == "database.tmdl":
            files[rel] = database_tmdl(text)
        elif path.parent.name == "tables":
            files[rel] = convert_table(text, schema)
        else:
            files[rel] = text.replace("\r\n", "\n")
    files["definition.pbism"] = (SOURCE / "definition.pbism").read_text(encoding="utf-8").replace("\r\n", "\n")
    files[".platform"] = platform(NAME, "SemanticModel")
    return files


def write(files: dict[str, str], target: Path) -> None:
    if target.exists():
        shutil.rmtree(target)
    for rel, text in files.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def check() -> list[str]:
    """Files that differ from what the generator would write now."""
    expected = generate()
    actual = {p.relative_to(TARGET).as_posix(): p.read_text(encoding="utf-8").replace("\r\n", "\n")
              for p in TARGET.rglob("*") if p.is_file()} if TARGET.exists() else {}
    return sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))


def build() -> Path:
    """A publishable PBIP in powerbi/build/: the filled-in model and a copy of the report bound to it."""
    endpoint = os.getenv("FABRIC_SQL_ENDPOINT")
    warehouse = os.getenv("FABRIC_WAREHOUSE")
    if not endpoint or not warehouse:
        raise SystemExit("Set FABRIC_SQL_ENDPOINT and FABRIC_WAREHOUSE first (docs/fabric_setup.md).")
    schema = os.getenv("FABRIC_SCHEMA", DEFAULT_SCHEMA)
    if BUILD.exists():
        shutil.rmtree(BUILD)
    write(generate(endpoint, warehouse, schema), BUILD / f"{NAME}.SemanticModel")
    shutil.copytree(REPORT, BUILD / f"{NAME}.Report",
                    ignore=shutil.ignore_patterns("localSettings.json", "cache.abf"))
    (BUILD / f"{NAME}.Report" / "definition.pbir").write_text(
        '{\n  "version": "4.0",\n  "datasetReference": {\n    "byPath": {\n'
        f'      "path": "../{NAME}.SemanticModel"\n    }}\n  }}\n}}\n', encoding="utf-8")
    (BUILD / f"{NAME}.Report" / ".platform").write_text(platform(NAME, "Report"), encoding="utf-8")
    (BUILD / f"{NAME}.pbip").write_text(
        '{\n  "version": "1.0",\n  "artifacts": [\n    {\n      "report": {\n'
        f'        "path": "{NAME}.Report"\n      }}\n    }}\n  ],\n'
        '  "settings": {\n    "enableAutoRecovery": true\n  }\n}\n', encoding="utf-8")
    return BUILD


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="exit 1 if the committed model is out of date")
    group.add_argument("--build", action="store_true", help="write a publishable PBIP to powerbi/build/")
    args = parser.parse_args()
    if args.check:
        stale = check()
        print("Direct Lake model is up to date." if not stale else
              "Out of date (run python powerbi/tools/make_direct_lake.py): " + ", ".join(stale))
        return 1 if stale else 0
    if args.build:
        print("Publishable Direct Lake PBIP:", build())
        return 0
    write(generate(), TARGET)
    print("Wrote", TARGET.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
