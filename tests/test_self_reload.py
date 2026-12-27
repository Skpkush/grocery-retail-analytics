"""After an update, the running app uses the new files in src/retail without a reboot.

On 26 Dec 2026 the live app ran a new app.py with the old ui.py still in memory, and the overview showed
a TypeError to visitors. This repeats that update in a copy of the app, in a process of its own.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest

from retail.config import PROJECT_ROOT, QUALITY_REPORT_PATH, WAREHOUSE_PATH

pytestmark = pytest.mark.skipif(not WAREHOUSE_PATH.exists(), reason="warehouse not built")

SCENARIO = '''
import sys
from pathlib import Path
from streamlit.testing.v1 import AppTest

app, helper, change = Path("app.py").resolve(), Path("src/retail/ui.py").resolve(), sys.argv[1]
source = app.read_text(encoding="utf-8")

def visit():
    # st.navigation needs a real page file, so the copy opens the overview directly.
    page = Path("overview_only.py")
    page.write_text(app.read_text(encoding="utf-8").replace("navigation.run()", "overview()"), encoding="utf-8")
    result = AppTest.from_file(str(page.resolve()), default_timeout=120).run()
    return [e.value for e in result.exception]

assert visit() == [], "before the update"
first = sys.modules["retail.ui"]
assert visit() == [] and sys.modules["retail.ui"] is first, "without an update the modules stay"

if change == "update":  # the helper's argument gets a new name, and app.py uses it
    helper.write_text(helper.read_text(encoding="utf-8").replace("right: int = 16", "room: int = 16")
                      .replace("r=right", "r=room"), encoding="utf-8")
    source = source.replace("right=68", "room=68")
    assert "room=68" in source and "r=room" in helper.read_text(encoding="utf-8")
    app.write_text(source, encoding="utf-8")
    print("AFTER", visit())
    assert sys.modules["retail.ui"] is not first or "--expect-old" in sys.argv
'''


@pytest.fixture
def copy_of_the_app(tmp_path):
    for folder in ("src", "assets", "analyses", "reports", "models", ".streamlit"):
        shutil.copytree(PROJECT_ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    shutil.copy(PROJECT_ROOT / "app.py", tmp_path)
    (tmp_path / "data").mkdir()
    shutil.copy(QUALITY_REPORT_PATH, tmp_path / "data")
    (tmp_path / "scenario.py").write_text(SCENARIO, encoding="utf-8")
    return tmp_path


def play(folder, *args) -> str:
    env = {**os.environ, "RETAIL_WAREHOUSE": str(WAREHOUSE_PATH.resolve()), "PYTHONPATH": str(folder / "src"),
           "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "scenario.py", *args], cwd=folder, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def test_an_update_is_picked_up(copy_of_the_app):
    assert "AFTER []" in play(copy_of_the_app, "update")


def test_the_scenario_fails_without_the_reload(copy_of_the_app):
    """Guards the test above: with the reload switched off, the live app's error comes back."""
    app = copy_of_the_app / "app.py"
    source = app.read_text(encoding="utf-8")
    assert source.count('"_files", files) != files') == 1
    app.write_text(source.replace('"_files", files) != files', '"_files", files) is None'), encoding="utf-8")
    assert "unexpected keyword argument 'room'" in play(copy_of_the_app, "update", "--expect-old")
