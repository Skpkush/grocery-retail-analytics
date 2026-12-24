"""Report pages (R3-04): every field a visual uses exists in the model, the drill-throughs are
wired, and the three user journeys in docs/report_guide.md give the reconciled numbers."""

from __future__ import annotations

import json
import re

import pytest
from conftest import ROOT, requires_promotions

from retail.reconcile import _flatten

PAGES = ROOT / "powerbi" / "Retail_Analytics.Report" / "definition" / "pages"
TABLES = ROOT / "powerbi" / "Retail_Analytics.SemanticModel" / "definition" / "tables"
VISIBLE = ["executive_overview", "revenue_drivers", "customer_analytics", "product_analytics",
           "store_performance", "promotion_effectiveness", "recommendations"]
DRILL = {"department_detail": ("Product", "department"), "segment_movement": ("RFM Migration", "to_segment"),
         "campaign_type_detail": ("Campaign Tests", "campaign_type")}
HOVER = "tooltip_department"


def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _page(name):
    return _json(PAGES / name / "page.json")


def _visuals(name):
    return {p.parent.name: _json(p) for p in (PAGES / name / "visuals").glob("*/visual.json")}


def _fields(node):
    """(kind, table, name) for every model field in a visual or page, filters included."""
    if isinstance(node, dict):
        for kind in ("Measure", "Column"):
            source = node.get(kind, {}).get("Expression", {}).get("SourceRef", {}) if kind in node else {}
            if "Entity" in source:
                yield kind, source["Entity"], node[kind]["Property"]
        for v in node.values():
            yield from _fields(v)
    elif isinstance(node, list):
        for v in node:
            yield from _fields(v)


def _model_fields():
    out = set()
    for path in TABLES.glob("*.tmdl"):
        text = path.read_text(encoding="utf-8")
        for kind in ("measure", "column"):
            for name in re.findall(rf"^\t{kind} ('[^']+'|\S+)", text, flags=re.M):
                out.add((kind.capitalize(), path.stem, name.strip("'")))
    return out


@pytest.mark.parametrize("page", [*VISIBLE, *DRILL, HOVER])
def test_every_field_on_the_page_is_in_the_model(page):
    used = set(_fields(_page(page)))
    for v in _visuals(page).values():
        used |= set(_fields(v))
    assert used <= _model_fields(), used - _model_fields()


def test_page_order_and_numbered_names():
    assert _json(PAGES / "pages.json")["pageOrder"] == [*VISIBLE, *DRILL, HOVER]
    for i, name in enumerate(VISIBLE, 1):
        page = _page(name)
        assert page["displayName"].startswith(f"{i}. ")
        assert page.get("visibility") != "HiddenInViewMode"


@pytest.mark.parametrize("name", DRILL)
def test_drill_through_target(name):
    page, (table, column) = _page(name), DRILL[name]
    assert page["visibility"] == "HiddenInViewMode"
    binding = page["pageBinding"]
    assert binding["type"] == "Drillthrough"
    assert list(_fields(binding["parameters"][0]["fieldExpr"])) == [("Column", table, column)]
    assert "back" in _visuals(name)
    # The page can be reached: a visible page has a visual with the drill-through field on it.
    assert any(("Column", table, column) in set(_fields(v["visual"].get("query", {})))
               for p in VISIBLE for v in _visuals(p).values())


def test_campaign_detail_ignores_the_clicked_test():
    """Right-clicking Type C's launch row must still show the placebo row."""
    assert _page("campaign_type_detail")["pageBinding"]["acceptsFilterContext"] == "None"
    for name in ("department_detail", "segment_movement"):  # these keep the chosen quarter
        assert _page(name)["pageBinding"].get("acceptsFilterContext", "Default") == "Default"


def test_department_clicks_leave_the_store_wide_cards_alone():
    """The trips effect is store-wide; Trips, % would silently become the department's."""
    blocked = {(i["source"], i["target"]) for i in _page("revenue_drivers")["visualInteractions"]
               if i["type"] == "NoFilter"}
    assert {(s, t) for s in ("departments", "bridge", "walk") for t in ("kpis", "headline")} <= blocked


def test_hover_page_is_a_tooltip_that_charts_use():
    page = _page(HOVER)
    assert page["type"] == "Tooltip" and page["visibility"] == "HiddenInViewMode"
    users = {(p, name) for p in VISIBLE for name, v in _visuals(p).items()
             if HOVER in json.dumps(v["visual"].get("visualContainerObjects", {}).get("visualTooltip", []))}
    assert users == {("revenue_drivers", "departments"), ("product_analytics", "departments")}
    # Product Analytics has no quarter, so a change against the prior quarter would mean nothing there.
    assert "QoQ" not in json.dumps(_visuals(HOVER))


@pytest.mark.parametrize("page", ["executive_overview", "revenue_drivers", "store_performance"])
def test_quarter_slicer_is_single_shared_and_starts_at_q4(page):
    slicer = _visuals(page)["quarter"]["visual"]
    assert slicer["syncGroup"]["groupName"] == "quarter"
    assert "'Q4 2017'" in json.dumps(slicer["objects"]["general"])
    assert slicer["objects"]["selection"][0]["properties"]["strictSingleSelect"]["expr"]["Literal"]["Value"] == "true"


@pytest.mark.parametrize("page", VISIBLE + list(DRILL))
def test_layout_alt_text_and_tooltips(page):
    visuals = _visuals(page)
    boxes = []
    for name, v in visuals.items():
        p = v["position"]
        assert p["x"] >= 0 and p["y"] >= 0 and p["x"] + p["width"] <= 1280 and p["y"] + p["height"] <= 720, name
        assert v["visual"]["visualContainerObjects"]["general"][0]["properties"]["altText"], name
        if v["visual"]["visualType"].endswith("Chart") and name != "weekly":  # its metric is the reader's choice
            assert v["visual"]["query"]["queryState"]["Tooltips"]["projections"], name
        boxes.append((name, p["x"], p["y"], p["x"] + p["width"], p["y"] + p["height"]))
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            apart = a[3] <= b[1] or b[3] <= a[1] or a[4] <= b[2] or b[4] <= a[2]
            assert apart, f"{a[0]} overlaps {b[0]}"


def test_national_estimates_are_labelled():
    promo = json.dumps(_visuals("promotion_effectiveness"))
    assert "national estimate" in promo and "estimates are national" in promo
    assert "National estimate" in json.dumps(_visuals("campaign_type_detail")["heading"])


# --- page headlines ---------------------------------------------------------------------

def _money(x):
    return f"${abs(x) / 1e6:.2f}M" if abs(x) >= 1e6 else f"${abs(x) / 1e3:.1f}K"


def test_every_headline_is_written_from_the_reconciled_numbers(dax):
    """Each headline is rebuilt here from values already compared with SQL."""
    lines = _json(ROOT / "reports" / "powerbi_headlines.json")
    q4, basket = dax["q4/Net Sales QoQ %"], dax["q4/Avg Basket QoQ %"]
    trips = (1 + q4) / (1 + basket) - 1
    assert lines["overview/Q4 2017"] == (f"Q4 2017 sales rose {q4:.1%} to {_money(dax['q4/Net Sales'])}: "
                                         f"{-trips:.1%} fewer trips, {basket:.1%} more spent on each.")
    bridge, change = _group(dax, "bridge/Q4 2017/total/"), _group(dax, "department_change/Q4 2017/")
    assert lines["drivers/Q4 2017"] == (
        f"Spend per trip added {_money(bridge['Basket Value Effect'])}; the number of trips took away "
        f"{_money(bridge['Trips Effect'])}. {max(change, key=change.get).capitalize()} rose {_money(max(change.values()))}, "
        f"{min(change, key=change.get).capitalize()} fell {_money(min(change.values()))}.")
    assert lines["drivers/Q2 2017"].startswith(
        f"Spend per trip took away {_money(dax['bridge/Q2 2017/total/Basket Value Effect'])}; the number of trips added "
        f"{_money(dax['bridge/Q2 2017/total/Trips Effect'])}.")
    stores = _group(dax, "store/Q4 2017/all/")
    assert lines["stores/Q4 2017"] == (
        f"{stores['Stores with 30+ Households']} of {stores['Stores with Sales']} stores had 30 or more panel households, "
        f"and they took {stores['Sales in Stores with 30+ Households %']:.1%} of sales.")
    assert lines["customers"] == (
        f"Champions are {dax['redesign/1. Champions/Segment Household Share %']:.1%} of households and "
        f"{dax['rfm_segment/1. Champions/Segment Sales Share %']:.1%} of sales. At-risk households still hold "
        f"{dax['rfm_segment/3. At risk/Segment Sales Share %']:.1%}.")
    grocery = dax["department/GROCERY/Net Sales"]
    assert lines["products"].startswith(f"Grocery brings in {grocery / dax['total/Net Sales']:.1%} of sales.")
    assert lines["department/GROCERY"].startswith(f"Grocery: {_money(grocery)} in sales, ")
    assert lines["segment/At risk, Q4 2017"] == (
        f"At risk: {sum(_group(dax, 'migration/December 2017/3. At risk/from ').values())} households, and "
        f"{dax['migration/December 2017/3. At risk/Moved In %']:.1%} of them arrived during the month.")
    fails = sum(dax[f"campaign/Type {t}/Placebo Check is Fails"] for t in "ABC")
    assert f"{fails} of 3 campaign types fail the placebo check" in lines["promotions"]
    assert "caused" not in json.dumps(lines) and "lift" not in json.dumps(lines)


# --- the three journeys, on the reconciled DAX values ---------------------------------

@pytest.fixture(scope="module")
def dax():
    return _flatten(_json(ROOT / "reports" / "powerbi_dax_results.json"))


def _group(dax, prefix):
    return {k.removeprefix(prefix): v for k, v in dax.items() if k.startswith(prefix)}


def test_journey_1_q4_growth_traces_to_departments(dax):
    total = dax["bridge/Q4 2017/total/Sales Change"]
    departments = _group(dax, "department_change/Q4 2017/")
    assert sum(departments.values()) == pytest.approx(total)
    top = sorted(departments, key=departments.get, reverse=True)
    assert top[:2] == ["GROCERY", "DRUG GM"]
    assert min(departments, key=departments.get) == "PRODUCE"
    trips, basket = dax["bridge/Q4 2017/total/Trips Effect"], dax["bridge/Q4 2017/total/Basket Value Effect"]
    assert trips < 0 < basket and trips + basket == pytest.approx(total)


def test_journey_2_at_risk_traces_to_the_prior_segment(dax):
    came_from = _group(dax, "migration/December 2017/3. At risk/from ")
    shares = _group(dax, "prior_segment_share/December 2017/3. At risk/from ")
    assert sum(came_from.values()) == 259 and sum(shares.values()) == pytest.approx(1)
    assert max(came_from, key=came_from.get) == "2. Loyal"
    for segment, households in came_from.items():
        assert shares[segment] == pytest.approx(households / 259)


def test_journey_3_type_c_traces_to_its_failed_placebo(dax):
    assert dax["campaign/Type C/Launch Effect"] > 0 > dax["campaign/Type C/Placebo Effect"]
    assert all(dax[f"campaign/Type {t}/Placebo Check is Fails"] == 1 for t in "ABC")
    reading = (TABLES / "Campaign Tests.tmdl").read_text(encoding="utf-8")
    assert "Can't be read as a campaign effect" in reading


@requires_promotions
def test_report_guide_quotes_the_reconciled_numbers(dax):
    guide = (ROOT / "docs" / "report_guide.md").read_text(encoding="utf-8")
    d = _group(dax, "department_change/Q4 2017/")
    for value in (f"+${dax['bridge/Q4 2017/total/Sales Change']:,.0f}", f"+${d['GROCERY']:,.0f}",
                  f"+${d['DRUG GM']:,.0f}", f"−${-dax['bridge/Q4 2017/total/Trips Effect']:,.0f}",
                  f"{dax['migration/December 2017/3. At risk/Moved In %']:.1%}",
                  f"{dax['migration/December 2017/3. At risk/from 2. Loyal']} came from Loyal",
                  f"+${dax['campaign/Type C/Launch Effect']:.2f}",
                  f"−${-dax['campaign/Type C/Placebo Effect']:.2f}",
                  f"{dax['store/Q4 2017/all/Stores with 30+ Households']} of "
                  f"{dax['store/Q4 2017/all/Stores with Sales']} stores"):
        assert value in guide, value
