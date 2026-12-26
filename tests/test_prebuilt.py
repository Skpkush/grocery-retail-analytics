"""The hosted app's ready-made warehouse: used only when it matches the code, never half-written."""

from __future__ import annotations

import shutil
import zipfile

import duckdb
import pytest

from retail import prebuilt
from retail.config import PROJECT_ROOT


@pytest.fixture
def place(tmp_path, monkeypatch):
    """A tiny warehouse to pack, and an empty app folder to fetch into."""
    monkeypatch.setenv("RETAIL_SKIP_TABLES", "promotions")
    made, app = tmp_path / "made", tmp_path / "app"
    made.mkdir()
    with duckdb.connect(str(made / "w.duckdb")) as con:
        con.execute("CREATE TABLE fct_sales AS SELECT 42 AS sales_value")
    (made / "q.json").write_text('{"passed": 1}', encoding="utf-8")

    def use(folder):
        monkeypatch.setattr(prebuilt, "WAREHOUSE_PATH", folder / "w.duckdb")
        monkeypatch.setattr(prebuilt, "QUALITY_REPORT_PATH", folder / "q.json")

    use(made)
    packed = prebuilt.pack(tmp_path / "release")
    use(app)
    return app, packed


def test_a_matching_copy_is_used(place):
    app, packed = place
    assert prebuilt.fetch(packed.parent.as_uri())
    with duckdb.connect(str(app / "w.duckdb"), read_only=True) as con:
        assert con.execute("SELECT sales_value FROM fct_sales").fetchone() == (42,)
    assert (app / "q.json").exists()
    assert sorted(p.name for p in app.iterdir()) == ["q.json", "w.duckdb"]  # no temporary files left


def test_no_copy_for_this_code_means_build(place, monkeypatch):
    app, packed = place
    monkeypatch.setattr(prebuilt, "fingerprint", lambda: "another-version")
    assert not prebuilt.fetch(packed.parent.as_uri())
    assert not list(app.iterdir())


@pytest.mark.parametrize("damage", ["cut short", "not a database", "file missing", "empty table"])
def test_a_damaged_copy_is_refused(place, damage, tmp_path):
    app, packed = place
    if damage == "cut short":
        packed.write_bytes(packed.read_bytes()[:-200])
    else:
        bad = tmp_path / "bad.duckdb"
        if damage == "empty table":
            with duckdb.connect(str(bad)) as con:
                con.execute("CREATE TABLE fct_sales (sales_value DOUBLE)")
        else:
            bad.write_bytes(b"x" * 5000)
        with zipfile.ZipFile(packed, "w") as archive:
            archive.write(bad, prebuilt.WAREHOUSE)
            if damage != "file missing":
                archive.writestr(prebuilt.REPORT, "{}")
    assert not prebuilt.fetch(packed.parent.as_uri())
    assert not list(app.iterdir())


def test_not_used_when_promotions_are_wanted(place, monkeypatch):
    app, packed = place
    monkeypatch.setenv("RETAIL_SKIP_TABLES", "")
    assert not prebuilt.fetch(packed.parent.as_uri())
    with pytest.raises(SystemExit):
        prebuilt.pack(packed.parent)


def test_fingerprint_follows_the_code_not_the_machine(tmp_path):
    for folder in prebuilt.FOLDERS:
        if (PROJECT_ROOT / folder).exists():
            shutil.copytree(PROJECT_ROOT / folder, tmp_path / folder)
    for name in prebuilt.FILES:
        assert (PROJECT_ROOT / name).exists(), name
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(PROJECT_ROOT / name, tmp_path / name)
    assert prebuilt.fingerprint(tmp_path) == prebuilt.fingerprint()

    project = tmp_path / "dbt_project.yml"
    lf = project.read_bytes().replace(b"\r\n", b"\n")
    project.write_bytes(lf.replace(b"\n", b"\r\n"))
    assert prebuilt.fingerprint(tmp_path) == prebuilt.fingerprint()

    model = next((tmp_path / "models").rglob("*.sql"))
    model.write_bytes(model.read_bytes() + b"\n-- changed")
    assert prebuilt.fingerprint(tmp_path) != prebuilt.fingerprint()
