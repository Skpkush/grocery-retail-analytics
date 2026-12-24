"""Every page of the Streamlit app opens without an error and shows words, not column names."""

from __future__ import annotations

import json
import re

import pytest

from retail.config import PROJECT_ROOT, WAREHOUSE_PATH

pytestmark = pytest.mark.skipif(not WAREHOUSE_PATH.exists(), reason="warehouse not built")
SOURCE = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
PAGES = re.findall(r"page\((\w+), \"", SOURCE)
RAW_NAME = re.compile(r"^[a-z]+(_[a-z0-9$]+)+$")


def open_page(render: str, tmp_path):
    from streamlit.testing.v1 import AppTest

    # st.navigation pages made from functions cannot be switched in a test, so call the page itself.
    source = SOURCE.replace("navigation.run()", f"{render}()").replace("__file__", repr(str(PROJECT_ROOT / "app.py")))
    script = tmp_path / f"{render}.py"
    script.write_text(source, encoding="utf-8")
    return AppTest.from_file(str(script), default_timeout=120).run()


def test_all_pages_are_covered():
    assert len(PAGES) == 8
    assert SOURCE.count("navigation.run()") == 1


@pytest.mark.parametrize("render", PAGES)
def test_page_opens_without_an_error(render, tmp_path):
    app = open_page(render, tmp_path)
    assert not [e.value for e in [*app.exception, *app.error]]
    for chart in app.get("plotly_chart"):
        layout = json.loads(chart.proto.spec)["layout"]
        titles = [v["title"].get("text") for k, v in layout.items()
                  if k.startswith(("xaxis", "yaxis", "legend")) and v.get("title")]
        assert not [t for t in titles if t and RAW_NAME.match(t)], render


def test_quarter_picker_changes_the_answer(tmp_path):
    app = open_page("overview", tmp_path)
    answers = {}
    for quarter in ("Q4", "Q2", "Q1"):
        app = app.button_group[0].set_value(quarter).run()
        assert not app.exception
        answers[quarter] = " ".join(h.proto.body for h in app.get("html"))
    assert "Sales rose 6.2% to $1.10M in Q4 2017. Shoppers made 1.1% fewer trips but spent 7.4% more" in answers["Q4"]
    assert "Sales rose 1.9% to $1.04M in Q2 2017. Shoppers made 3.9% more trips but spent 1.9% less" in answers["Q2"]
    assert "the first quarter in the data" in answers["Q1"]


def test_audit_log_reads_well_with_one_question(tmp_path, monkeypatch):
    from retail import audit

    event = {"ts": "2026-12-24T15:04:00+00:00", "question": "Are coupons incremental?", "route": "both", "rows": 4,
             "latency_ms": 14, "error": None}
    for count, words in ((1, "One question so far, answered in 14 ms."),
                         (2, "The last 2 questions had a median answer time of 14 ms, and none")):
        monkeypatch.setattr(audit, "read_recent", lambda limit, n=count: [event] * n)
        app = open_page("audit_page", tmp_path)
        assert not app.exception
        assert words in " ".join(h.proto.body for h in app.get("html"))


def test_no_setting_streamlit_has_dropped():
    assert "use_container_width" not in SOURCE  # replaced by width="stretch"
