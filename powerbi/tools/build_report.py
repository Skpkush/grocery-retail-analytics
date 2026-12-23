"""Generate the Power BI report (PBIR) for Retail_Analytics.pbip.

Report-as-code: every page, visual, binding, tooltip, filter and format is
declared here, following docs/powerbi_design_guide.md, so the report is
reviewable in a diff and rebuilds identically. The Business Recommendations
page and the promotion interval subtitle are generated from reports/*.json, the
same sources as the README and the app, so no number is typed by hand.

    python powerbi/tools/build_report.py              # regenerate every page
    python powerbi/tools/build_report.py --sync-text  # update wording and page names only
    python powerbi/tools/build_report.py --pages revenue_drivers,store_performance
                                                      # (re)write only the named pages

Warning: a full build regenerates every page. Do not run it after designing by
hand in Power BI Desktop, or the manual design will be overwritten. --pages adds or
replaces only the pages it names and refreshes the page order. --sync-text
changes only the text this file owns (titles, subtitles, labels, the
recommendation cards) in the saved report and leaves layout and formatting alone.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "powerbi" / "Retail_Analytics.Report"
DEFINITION = REPORT_DIR / "definition"
FINDINGS_PATH = ROOT / "reports" / "findings.json"
STATS_PATH = ROOT / "reports" / "stats_results.json"
SENSITIVITY_PATH = ROOT / "reports" / "sensitivity.json"
CUSTOM_THEME = ROOT / "powerbi" / "theme" / "grocery_retail_theme.json"
BASE_THEME = "CY26SU04"
BASE_THEME_SOURCE = Path(r"C:\Program Files\Microsoft Power BI Desktop\bin\WebView2Resources"
                         rf"\minerva\sharedresources\BaseThemes\{BASE_THEME}.json")
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"

# Design-guide palette (section 2)
TEAL, TEAL_100, AMBER = "#0F766E", "#CCFBF1", "#D97706"
INK, SLATE, MUTED, BORDER = "#0F172A", "#475569", "#94A3B8", "#E2E8F0"
WHITE, CANVAS, HEADER_BAND = "#FFFFFF", "#EEF2F6", "#F1F5F9"
GRADIENT_MAX = "#99F6E4"
NAVY, NAVY_LIGHT, RAIL_TEXT, GREY = "#0B1F2E", "#16344A", "#B6C6D3", "#CBD5E1"

# Layout grid (section 4): a navy menu on the left, content to its right.
RAIL, LEFT, RIGHT, GAP = 176, 194, 1264, 14
WIDTH = RIGHT - LEFT


def write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


# --- fields, literals, filters --------------------------------------------------

def measure(name: str, table: str = "Sales") -> dict:
    return {"Measure": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def column(table: str, name: str) -> dict:
    return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}}


def first_value(table: str, name: str) -> dict:
    """Text column on a card: the first value (a card can't show an unaggregated column)."""
    return {"Aggregation": {"Expression": column(table, name), "Function": 3}}  # 3 = Min


def ref(field: dict) -> str:
    if "Aggregation" in field:
        return f"Min({ref(field['Aggregation']['Expression'])})"
    kind = "Measure" if "Measure" in field else "Column"
    return f"{field[kind]['Expression']['SourceRef']['Entity']}.{field[kind]['Property']}"


# Friendly column headers ("Rename for this visual"); measures already have business names.
DISPLAY_NAMES = {
    "quarter_name": "Quarter", "rfm_segment": "RFM segment", "deal_segment": "Deal segment",
    "product_category": "Category", "department": "Department", "product_type": "Product type",
    "category_a": "Category A", "category_b": "Category B", "baskets_together": "Baskets together",
    "support_pct": "Support %", "campaign_type": "Campaign type", "test": "Test",
    "effect_per_household_week": "Effect ($/household/week)", "ci_low": "95% CI low",
    "ci_high": "95% CI high", "p_value": "p-value", "significant": "Significant",
    "income_band": "Income band", "household_comp": "Household composition", "retail_week": "Retail week",
    "promotion": "Promotion", "store_name": "Store", "month_name": "Month",
    "from_segment": "Segment a month earlier", "to_segment": "Segment at month-end",
    "Bridge Sales Change": "Sales change", "Bridge Trips Effect": "From trips",
    "Bridge Basket Value Effect": "From basket value", "Net Sales QoQ %": "Sales vs prior quarter",
    "Migrating Households": "Households", "Prior Segment Share %": "Share of segment",
    # Measure names stay as they are in the model (DAX and reconciliation use them); the
    # visuals show what they measure (R1-08 wording: observed association, not lift).
    "Promotion Lift %": "Sales difference %", "Lift CI Low %": "95% CI low %",
    "Lift CI High %": "95% CI high %", "Habitual Redemption %": "Redeemed after a covered purchase %",
}

# Wording owned by this file, shared by the full build and --sync-text.
PROMO_SUBTITLE = ("Promotion results are observed associations, not causal effects. Promotion and campaign "
                  "estimates are national: they are the same whichever stores a user may see.")
TESTS_TITLE = "Campaign impact test (difference-in-differences, $ per household per week, national estimate)"
TESTS_CAPTION = ("A significant placebo (amber) means targeted households were already trending differently before "
                 "launch, so the launch effect is not a causal estimate. Right-click a row > Drill through.")
PROMO_CHART_TITLE = "Sales in promoted vs unpromoted weeks, same product and store"
HABITUAL_LABEL = "Redeemed after buying a covered product"
HABITUAL_CHART_TITLE = "Redeemed after buying a covered product in the prior 56 days, by campaign type (proxy)"
LIMITATION_RANDOMISED = ("- Promotions and campaigns are not randomised: promotion results are observed "
                         "associations, and campaign effects are not identified.")


def projection(field: dict) -> dict:
    if "Aggregation" in field:
        inner = projection(field["Aggregation"]["Expression"])
        return {**inner, "field": field, "queryRef": ref(field), "nativeQueryRef": f"First {inner['nativeQueryRef']}"}
    kind = "Measure" if "Measure" in field else "Column"
    prop = field[kind]["Property"]
    out = {"field": field, "queryRef": ref(field), "nativeQueryRef": prop}
    if prop in DISPLAY_NAMES:
        out["displayName"] = DISPLAY_NAMES[prop]
    return out


def lit(value) -> dict:
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, (int, float)):
        text = f"{value}D"
    else:
        text = "'" + str(value).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": text}}}


def color(hex_value: str) -> dict:
    return {"solid": {"color": lit(hex_value)}}


def color_from(field: dict) -> dict:
    """Conditional colour: 'field value' formatting driven by a colour measure."""
    return {"solid": {"color": {"expr": field}}}


def gradient(field: dict) -> dict:
    """White-to-teal background scale on a numeric column (design guide, step 6)."""
    return {"solid": {"color": {"expr": {"FillRule": {
        "Input": field,
        "FillRule": {"linearGradient2": {
            "min": {"color": {"Literal": {"Value": f"'{WHITE}'"}}},
            "max": {"color": {"Literal": {"Value": f"'{GRADIENT_MAX}'"}}},
            "nullColoringStrategy": {"strategy": {"Literal": {"Value": "'asZero'"}}},
        }},
    }}}}}


ALL_POINTS = {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}


def in_filter(name: str, table: str, field: str, values: list, alias: str) -> dict:
    def literal(v):
        return "true" if v is True else ("false" if v is False else f"'{v}'")
    return {
        "name": name, "field": column(table, field), "type": "Categorical",
        "filter": {"Version": 2, "From": [{"Name": alias, "Entity": table, "Type": 0}],
                   "Where": [{"Condition": {"In": {
                       "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": alias}},
                                                   "Property": field}}],
                       "Values": [[{"Literal": {"Value": literal(v)}}] for v in values]}}}]},
    }


def surveyed() -> dict:
    return in_filter("Surveyed", "Household", "has_demographics", [True], "h")


# --- container formatting (title, background, border, alt text) -----------------

def container(title: str | None, alt: str, subtitle: str | None = None, *, background: str | None = WHITE,
              border: bool = True, radius: int = 10, padding: int | None = None) -> dict:
    objs: dict = {"general": [{"properties": {"altText": lit(alt)}}]}
    if title:
        objs["title"] = [{"properties": {"show": lit(True), "text": lit(title), "fontSize": lit(12),
                                         "fontColor": color(INK), "fontFamily": lit("Segoe UI Semibold"),
                                         "alignment": lit("left"), "titleWrap": lit(True)}}]
    else:
        objs["title"] = [{"properties": {"show": lit(False)}}]
    if subtitle:
        objs["subTitle"] = [{"properties": {"show": lit(True), "text": lit(subtitle), "fontSize": lit(9),
                                            "fontColor": color(SLATE), "titleWrap": lit(True)}}]
    if background is None:
        objs["background"] = [{"properties": {"show": lit(False), "color": color(WHITE), "transparency": lit(100)}}]
    else:
        objs["background"] = [{"properties": {"show": lit(True), "color": color(background),
                                               "transparency": lit(0)}}]
    objs["border"] = [{"properties": {"show": lit(border), "color": color(WHITE), "radius": lit(radius)}}]
    objs["dropShadow"] = [{"properties": {"show": lit(border), "preset": lit("Custom"), "position": lit("Outer"),
                                          "color": color(NAVY), "transparency": lit(88), "shadowSpread": lit(0),
                                          "shadowBlur": lit(8), "angle": lit(90), "shadowDistance": lit(2)}}]
    if padding is not None:
        objs["padding"] = [{"properties": {k: lit(padding) for k in ("top", "bottom", "left", "right")}}]
    return objs


# --- pages and visuals ------------------------------------------------------------

class Page:
    def __init__(self, name, display, filters=None, binding=None, hidden=False, tooltip=False):
        self.tooltip = tooltip
        self.name, self.display, self.filters, self.binding, self.hidden = name, display, filters or [], binding, hidden
        self.visuals, self.interactions = [], []

    def add(self, name, x, y, w, h, visual, filters=None):
        container_json = {
            "$schema": f"{SCHEMA}/item/report/definition/visualContainer/1.0.0/schema.json",
            "name": name,
            "position": {"x": x, "y": y, "z": len(self.visuals) * 1000, "width": w, "height": h,
                         "tabOrder": len(self.visuals) * 1000},
            "visual": visual,
        }
        if filters:
            container_json["filterConfig"] = {"filters": filters}
        self.visuals.append(container_json)

    def no_filter(self, source: str, targets: list[str]):
        self.interactions += [{"source": source, "target": t, "type": "NoFilter"} for t in targets]

    def save(self):
        page_dir = DEFINITION / "pages" / self.name
        page = {"$schema": f"{SCHEMA}/item/report/definition/page/1.0.0/schema.json",
                "name": self.name, "displayName": self.display, "displayOption": "FitToPage",
                "height": 720, "width": 1280,
                "objects": {"background": [{"properties": {"color": color(CANVAS), "transparency": lit(0)}}],
                            "outspace": [{"properties": {"color": color(CANVAS)}}]}}
        if self.filters:
            page["filterConfig"] = {"filters": self.filters}
        if self.binding:
            page["pageBinding"] = self.binding
        if self.hidden:
            page["visibility"] = "HiddenInViewMode"
        if self.tooltip:
            page |= {"type": "Tooltip", "displayOption": "ActualSize", "width": 480, "height": 188}
        if self.interactions:
            page["visualInteractions"] = self.interactions
        write(page_dir / "page.json", page)
        for v in self.visuals:
            write(page_dir / "visuals" / v["name"] / "visual.json", v)


def run(text: str, size: str = "10pt", bold: bool = False, colour: str = INK) -> dict:
    style = {"fontSize": size, "color": colour, "fontFamily": "Segoe UI"}
    if bold:
        style["fontWeight"] = "bold"
    return {"value": text, "textStyle": style}


def textbox(paragraphs: list[list[dict]], alt: str, *, card: bool = False, background: str | None = None) -> dict:
    if card:
        objs = container(None, alt, background=WHITE, border=True, radius=8, padding=12)
    else:
        objs = container(None, alt, background=background, border=False, radius=0, padding=0)
    return {"visualType": "textbox",
            "objects": {"general": [{"properties": {"paragraphs": [{"textRuns": r} for r in paragraphs]}}]},
            "visualContainerObjects": objs}


MILLIONS_MEASURES = {"Net Sales"}  # shown as $1.10M; everything else unabbreviated


def measure_at_least(name: str, measure_name: str, value: int) -> dict:
    """Visual-level filter: keep only rows where a Sales measure is at least `value`."""
    return {"name": name, "field": measure(measure_name), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "s", "Entity": "Sales", "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {
                           "ComparisonKind": 2,  # greater than or equal
                           "Left": {"Measure": {"Expression": {"SourceRef": {"Source": "s"}},
                                                "Property": measure_name}},
                           "Right": {"Literal": {"Value": f"{value}L"}}}}}]}}


def share_at_least(name: str, measure_name: str, share: float) -> dict:
    """Visual-level filter: keep only rows where a share of the viewer's own sales is at least `share`.

    A fixed dollar limit suits all stores together but empties the chart for a store manager,
    who sees one store through row-level security."""
    made = measure_at_least(name, measure_name, 0)
    made["filter"]["Where"][0]["Condition"]["Comparison"]["Right"] = {"Literal": {"Value": f"{share}D"}}
    return made


def quarter_slicer() -> dict:
    """One quarter at a time, Q4 2017 by default, shared by the pages that use it."""
    field = column("Date", "quarter_name")
    chosen = in_filter("x", "Date", "quarter_name", ["Q4 2017"], "d")["filter"]
    return {"visualType": "slicer",
            "query": {"queryState": {"Values": {"projections": [{**projection(field), "active": True}]}}},
            "objects": {"data": [{"properties": {"mode": lit("Dropdown")}}],
                        "general": [{"properties": {"filter": {"filter": chosen}}}],
                        "selection": [{"properties": {"strictSingleSelect": lit(True)}}],
                        "header": [{"properties": {"show": lit(False)}}],
                        "items": [{"properties": {"fontColor": color(INK), "textSize": lit(12)}}]},
            "visualContainerObjects": container(None, "Choose the quarter; it is compared with the quarter before", padding=6),
            "syncGroup": {"groupName": "quarter", "fieldChanges": True, "filterChanges": True},
            "drillFilterOtherVisuals": True}


def comparable_quarters() -> dict:
    """Quarters with a quarter before them in the data (2017 starts at Q1)."""
    return in_filter("ComparableQuarters", "Date", "quarter_name", ["Q2 2017", "Q3 2017", "Q4 2017"], "d")


def scatter(category, x, y, size, title, *, subtitle=None, tooltips=None, x_title="", y_title="", alt=None) -> dict:
    state = {"Category": {"projections": [projection(category)]}, "X": {"projections": [projection(x)]},
             "Y": {"projections": [projection(y)]}, "Size": {"projections": [projection(size)]}}
    if tooltips:
        state["Tooltips"] = {"projections": [projection(t) for t in tooltips]}

    def axis(text):
        return [{"properties": {"showAxisTitle": lit(True), "titleText": lit(text), "titleFontSize": lit(9)}}]
    return {"visualType": "scatterChart", "query": {"queryState": state},
            "objects": {"dataPoint": [{"properties": {"fill": color(TEAL)}}], "categoryAxis": axis(x_title),
                        "valueAxis": axis(y_title), "legend": [{"properties": {"show": lit(False)}}]},
            "visualContainerObjects": container(title, alt or title, subtitle), "drillFilterOtherVisuals": True}


def sort(field: dict, descending: bool) -> dict:
    return {"sort": [{"field": field, "direction": "Descending" if descending else "Ascending"}],
            "isDefaultSort": False}


def chart(kind, category, values, title, *, line=None, tooltips=None, sort_by=None, descending=True,
          subtitle=None, bar_color: dict | None = None, second_color: str | None = None,
          thousands: bool = False, alt: str | None = None, first_color: str = TEAL, names=(), label_room: int = 40,
          interval: tuple[dict, dict] | None = None, tooltip_page: str | None = None) -> dict:
    state = {"Category": {"projections": [projection(category)]},
             "Y": {"projections": [projection(v) for v in values]}}
    for shown, name in zip(state["Y"]["projections"], names, strict=False):
        shown["displayName"] = name
    if line:
        state["Y2"] = {"projections": [projection(v) for v in line]}
    if tooltips:
        state["Tooltips"] = {"projections": [projection(t) for t in tooltips]}
    query = {"queryState": state}
    if sort_by:
        query["sortDefinition"] = sort(sort_by, descending)
    data_point = [{"properties": {"fill": color(TEAL)}}]
    if bar_color:  # conditional colour per category (field value)
        data_point.append({"properties": {"fill": bar_color}, "selector": ALL_POINTS})
    if second_color:  # two measures side by side
        data_point = [{"properties": {"fill": color(c)}, "selector": {"metadata": ref(v)}}
                      for v, c in zip(values, (first_color, second_color), strict=True)]
    if line:  # rolling average / comparison series in amber
        data_point += [{"properties": {"fill": color(AMBER)}, "selector": {"metadata": ref(f)}} for f in line]
    labels = {"show": lit(not line), "color": color(SLATE), "fontSize": lit(9)}
    if kind in ("clusteredBarChart", "clusteredColumnChart"):
        labels["labelPosition"] = lit("OutsideEnd")  # never draw a label inside a bar
    objects = {"dataPoint": data_point, "labels": [{"properties": labels}],
               "categoryAxis": [{"properties": {"showAxisTitle": lit(False), "maxMarginFactor": lit(label_room)}}],
               "valueAxis": [{"properties": {"showAxisTitle": lit(False)}}]}
    if kind == "clusteredBarChart":
        objects["valueAxis"] = [{"properties": {"show": lit(False), "gridlineShow": lit(False),
                                                "showAxisTitle": lit(False)}}]
    if thousands:  # $610K, where the automatic unit would round to $0.61M
        objects["labels"][0]["properties"]["labelDisplayUnits"] = lit(1000)
        objects["valueAxis"][0]["properties"]["labelDisplayUnits"] = lit(1000)
    if second_color:
        objects["legend"] = [{"properties": {"show": lit(True), "position": lit("Top")}}]
    if kind in ("lineChart", "lineClusteredColumnComboChart"):
        objects["lineStyles"] = [{"properties": {"strokeWidth": lit(3), "showMarker": lit(False)}}]
        objects["legend"] = [{"properties": {"show": lit(bool(line)), "position": lit("Top")}}]
    if interval:
        objects["error"] = error_bars(values[0], *interval)
    frame = container(title, alt or title, subtitle)
    if tooltip_page:
        frame["visualTooltip"] = [{"properties": {"show": lit(True), "type": lit("Canvas"), "section": lit(tooltip_page)}}]
    return {"visualType": kind, "query": query, "objects": objects, "visualContainerObjects": frame,
            "drillFilterOtherVisuals": True}


def error_bars(value: dict, low: dict, high: dict) -> list[dict]:
    """95% interval drawn on the bars, from two measures."""
    where = {"data": [{"dataViewWildcard": {"matchingOption": 0}}], "metadata": ref(value), "highlightMatching": 1}
    return [{"properties": {"enabled": lit(True), "barShow": lit(True), "barMatchSeriesColor": lit(False), "barColor": color(INK),
                            "barWidth": lit(2), "markerShow": lit(True), "markerSize": lit(6), "tooltipShow": lit(True)},
             "selector": {"metadata": ref(value)}},
            {"properties": {"errorRange": {"kind": "ErrorRange", "explicit": {
                "isRelative": lit(False), "upperBound": {"expr": high}, "lowerBound": {"expr": low}}}}, "selector": where}]


def walk() -> dict:
    """Sales from quarter to quarter, split into the departments that moved them most."""
    return {"visualType": "waterfallChart",
            "query": {"queryState": {
                "Category": {"projections": [{**projection(column("Date", "quarter_name")), "active": True}]},
                "Breakdown": {"projections": [projection(column("Product", "department"))]},
                "Y": {"projections": [projection(measure("Net Sales"))]},
                "Tooltips": {"projections": [projection(measure("Baskets")), projection(measure("Avg Basket Value"))]}},
                "sortDefinition": sort(column("Date", "quarter_name"), False)},
            "objects": {"sentimentColors": [{"properties": {"increaseFill": color(TEAL), "decreaseFill": color(AMBER),
                                                            "totalFill": color(NAVY), "otherFill": color(MUTED)}}],
                        "breakdown": [{"properties": {"maxBreakdowns": lit(3)}}],
                        "legend": [{"properties": {"show": lit(False)}}],
                        "labels": [{"properties": {"show": lit(True), "labelDisplayUnits": lit(1000), "labelPrecision": lit(1),
                                                   "fontSize": lit(7), "color": color(SLATE)}}],
                        "valueAxis": [{"properties": {"start": {"expr": measure("Axis Start Sales")},
                                                      "end": {"expr": measure("Axis End Sales")}, "showAxisTitle": lit(False), "labelDisplayUnits": lit(1000),
                                                      "gridlineColor": color(BORDER)}}],
                        "categoryAxis": [{"properties": {"showAxisTitle": lit(False), "fontSize": lit(8)}}]},
            "visualContainerObjects": container("How did sales move through the year?", "Waterfall of net sales by quarter, split "
                                                "into the departments that changed most",
                                                "Quarter totals and the three departments that changed most. The axis doesn't start at zero."),
            "drillFilterOtherVisuals": True}


def cell_selector(target: str) -> dict:
    """Per-cell conditional formatting needs a data scope as well as the column."""
    return {**ALL_POINTS, "metadata": target}


def table(fields, title, *, sort_by=None, descending=True, gradients=(), back_colors=None, font_colors=None,
          totals: bool = True, alt: str | None = None, headers: dict | None = None,
          thousands=(), bars=(), subtitle: str | None = None, widths=(),
          row_padding: int | None = None) -> dict:
    query = {"queryState": {"Values": {"projections": [projection(f) for f in fields]}}}
    for proj in query["queryState"]["Values"]["projections"]:  # shorter headers for this table only
        if proj["nativeQueryRef"] in (headers or {}):
            proj["displayName"] = headers[proj["nativeQueryRef"]]
    if sort_by:
        query["sortDefinition"] = sort(sort_by, descending)
    values = []
    for f in gradients:
        values.append({"properties": {"backColor": gradient(f)}, "selector": cell_selector(ref(f))})
    for target, colour_measure in (back_colors or {}).items():
        values.append({"properties": {"backColor": color_from(colour_measure)}, "selector": cell_selector(target)})
    for target, colour_measure in (font_colors or {}).items():
        values.append({"properties": {"fontColor": color_from(colour_measure)},
                       "selector": cell_selector(target)})
    objects = {"columnHeaders": [{"properties": {"backColor": color(HEADER_BAND), "fontColor": color(INK),
                                                 "fontFamily": lit("Segoe UI Semibold"), "fontSize": lit(10)}}],
               "grid": [{"properties": {"gridVertical": lit(False), "gridHorizontal": lit(True),
                                        "gridHorizontalColor": color(BORDER)}}]}
    if values:
        objects["values"] = values
    columns: dict[str, dict] = {}
    for f in thousands:  # $346K: short, and the same in every regional setting
        columns.setdefault(ref(f), {}).update({"labelDisplayUnits": lit(1000), "labelPrecision": lit(1)})
    for f in bars:
        columns.setdefault(ref(f), {})["dataBars"] = {
            "positiveColor": color("#A7D7D2"), "negativeColor": color("#F6D3A4"), "axisColor": color(GREY),
            "reverseDirection": lit(False), "hideText": lit(False)}
    if columns:
        objects["columnFormatting"] = [{"properties": v, "selector": {"metadata": k}} for k, v in columns.items()]
    if row_padding is not None:
        objects["grid"] = [{"properties": {"rowPadding": lit(row_padding)}}]
    if widths:
        objects["columnWidth"] = [{"properties": {"value": lit(float(w))}, "selector": {"metadata": ref(f)}}
                                  for f, w in zip(fields, widths, strict=True)]
    if not totals:
        objects["total"] = [{"properties": {"totals": lit(False)}}]
    return {"visualType": "tableEx", "query": query, "objects": objects,
            "visualContainerObjects": container(title, alt or title, subtitle), "drillFilterOtherVisuals": True}


def navigator() -> dict:
    """Vertical page menu on the navy rail; it lists the visible pages in order."""
    def state(name, fill, text, *, bold=False):
        return ({"properties": {"fillColor": color(fill), "show": lit(True), "transparency": lit(0)}, "selector": {"id": name}},
                {"properties": {"fontColor": color(text), "fontSize": lit(10), "bold": lit(bold),
                                "fontFamily": lit("Segoe UI"), "horizontalAlignment": lit("left"),
                                "leftMargin": lit(14)}, "selector": {"id": name}})
    states = [state("default", NAVY, RAIL_TEXT), state("hover", NAVY_LIGHT, WHITE), state("press", NAVY_LIGHT, WHITE),
              state("selected", TEAL, WHITE, bold=True)]
    return {"visualType": "pageNavigator",
            "objects": {
                "layout": [{"properties": {"orientation": lit(1), "cellPadding": lit(4)}}],
                "fill": [s[0] for s in states], "text": [s[1] for s in states],
                "outline": [{"properties": {"show": lit(False)}, "selector": {"id": "default"}}],
                "shape": [{"properties": {"tileShape": lit("rectangleRounded"), "rectangleRoundedCurve": lit(6)},
                           "selector": {"id": "default"}}],
                "pages": [{"properties": {"showHiddenPages": lit(False), "showTooltipPages": lit(False)}}],
            },
            "visualContainerObjects": container(None, "Page menu", background=NAVY, border=False, radius=0, padding=8)}


def rail_text(paragraphs, alt: str) -> dict:
    v = textbox(paragraphs, alt, background=NAVY)
    v["visualContainerObjects"]["padding"] = [{"properties": {"top": lit(16), "bottom": lit(12), "left": lit(18),
                                                              "right": lit(10)}}]
    return v


def add_rail(page) -> None:
    page.add("rail_brand", 0, 0, RAIL, 92, rail_text(
        [[run("Grocery Retail", "14pt", bold=True, colour=WHITE)], [run("Customer panel analytics", "9pt", colour=RAIL_TEXT)]],
        "Grocery Retail, customer panel analytics"))
    page.add("navigation", 0, 92, RAIL, 330, navigator())
    page.add("rail_scope", 0, 422, RAIL, 298, rail_text(
        [[run(" ", "60pt", colour=NAVY)], [run("Data", "9pt", bold=True, colour=WHITE)],
         [run("2,469 loyalty households", "8.5pt", colour=RAIL_TEXT)], [run("January to December 2017", "8.5pt", colour=RAIL_TEXT)],
         [run("Fuel and gift cards excluded", "8.5pt", colour=RAIL_TEXT)], [run("Totals match the SQL checks", "8.5pt", colour=RAIL_TEXT)]],
        "Data scope: 2,469 loyalty households, January to December 2017, fuel and gift cards excluded"))


NO_PADDING = [{"properties": {"paddingSelection": lit("Custom"), "topMargin": lit(0), "bottomMargin": lit(0),
                              "leftMargin": lit(0), "rightMargin": lit(0)}, "selector": {"id": "default"}}]
CARD_VALUE = {"data": [{"dataViewWildcard": {"matchingOption": 0}}]}


def headline(field: dict, *, size: int = 12) -> dict:
    """The page's answer in one sentence, written by a DAX measure so it follows the filters."""
    name = field["Measure"]["Property"]
    return {"visualType": "cardVisual",
            "query": {"queryState": {"Data": {"projections": [projection(field)]}}},
            "objects": {
                "value": [{"properties": {"fontSize": lit(size), "fontFamily": lit("Segoe UI Semibold"), "fontColor": color(TEAL),
                                          "horizontalAlignment": lit("left"), "textWrap": lit(True)}, "selector": {"id": "default"}}],
                "label": [{"properties": {"show": lit(False)}, "selector": {"id": "default"}}],
                "layout": [{"properties": {"style": lit("Cards"), "backgroundShow": lit(False)}},
                           {"properties": {"paddingUniform": lit(0)}, "selector": {"id": "default"}}],
                "outline": [{"properties": {"show": lit(False)}, "selector": {"id": "default"}}],
                "fillCustom": [{"properties": {"show": lit(True), "fillColor": color(CANVAS)}, "selector": {"id": "default"}}],
                "padding": NO_PADDING},
            "visualContainerObjects": container(None, f"Page headline, from the measure {name}", background=CANVAS, border=False, radius=0,
                                                padding=0),
            "drillFilterOtherVisuals": True}


AUTO_UNITS = 0  # Power BI picks thousands or millions from the value: $1.10M for all stores, $34.34K for one


def kpi_strip(items, *, size: int = 20, label_size: int = 10) -> dict:
    """KPI tiles in one visual (one query): value, change with colour, and a mini trend.

    items: (measure, label, change measure, colour measure, SVG measure, units, decimals)
    """
    objects = {
        "layout": [{"properties": {"style": lit("Cards"), "columnCount": lit(len(items)), "rowCount": lit(1),
                                   "cellPadding": lit(GAP), "orientation": lit(0)}},
                   {"properties": {"paddingUniform": lit(8), "backgroundShow": lit(False)}, "selector": {"id": "default"}}],
        "padding": NO_PADDING,
        "shapeCustomRectangle": [{"properties": {"tileShape": lit("rectangleRoundedByPixel"), "rectangleRoundedCurve": lit(10)},
                                  "selector": {"id": "default"}}],
        "fillCustom": [{"properties": {"show": lit(True), "fillColor": color(WHITE), "transparency": lit(0)}, "selector": {"id": "default"}}],
        "outline": [{"properties": {"show": lit(False)}, "selector": {"id": "default"}}],
        "accentBar": [{"properties": {"show": lit(True), "position": lit("Left"), "color": color(TEAL), "width": lit(4)},
                       "selector": {"id": "default"}}],
        "label": [{"properties": {"show": lit(True), "position": lit("aboveValue"), "fontSize": lit(label_size), "fontColor": color(SLATE),
                                  "fontFamily": lit("Segoe UI"), "horizontalAlignment": lit("left")}, "selector": {"id": "default"}}],
        "value": [{"properties": {"fontSize": lit(size), "fontFamily": lit("Segoe UI Semibold"), "fontColor": color(INK),
                                  "horizontalAlignment": lit("left")}, "selector": {"id": "default"}}],
        "referenceLabel": [{"properties": {"backgroundShow": lit(False), "paddingUniform": lit(0)}, "selector": {"id": "default"}}],
        "referenceLabelTitle": [], "referenceLabelValue": [], "image": [],
        "referenceLabelLayout": [{"properties": {"position": lit("below"), "style": lit("sentence"),
                                                 "horizontalAlignment": lit("left")}, "selector": {"id": "default"}}],
        "divider": [{"properties": {"show": lit(False)}, "selector": {"id": "default"}}],
    }
    if any(len(i) > 4 and i[4] for i in items):
        objects["image"].append({"properties": {"show": lit(True), "imageType": lit("imageUrl"), "position": lit("Right"),
                                                "fit": lit("Fit"), "fixedSize": lit(True), "size": lit(80), "imageAreaSize": lit(42),
                                                "padding": lit(0)},
                                 "selector": {"id": "default"}})
    projections = []
    for i, item in enumerate(items):
        name, label, change, colour, spark, units, decimals = (*item, *[None] * (7 - len(item)))
        field = name if isinstance(name, dict) else measure(name)
        projections.append({**projection(field), "displayName": label})
        meta = {"metadata": ref(field)}
        shown = {"labelDisplayUnits": lit(1 if units is None else units)}
        if decimals is not None:
            shown["labelPrecision"] = lit(decimals)
        if colour and not change:  # the value itself is a change: colour it
            shown["fontColor"] = color_from(measure(colour))
        objects["value"].append({"properties": shown, "selector": meta})
        if change:
            rid = {"metadata": ref(field), "id": f"change-{i}", "order": 0}
            objects["referenceLabel"].append({"properties": {"value": {"expr": measure(change)}}, "selector": {**CARD_VALUE, **rid}})
            objects["referenceLabelTitle"].append({"properties": {"show": lit(True), "titleContentType": lit("custom"),
                                                                  "titleText": lit("vs prior quarter"), "titleFontSize": lit(8),
                                                                  "titleFontColor": color(MUTED)}, "selector": rid})
            objects["referenceLabelValue"].append({"properties": {"valueFontSize": lit(11), "valueFontFamily": lit("Segoe UI Semibold"),
                                                                  "valueFontColor": color_from(measure(colour))}, "selector": rid})
        if spark:
            objects["image"].append({"properties": {"imageUrl": {"expr": measure(spark)}}, "selector": {**CARD_VALUE, **meta}})
    return {"visualType": "cardVisual", "query": {"queryState": {"Data": {"projections": projections}}},
            "objects": {k: v for k, v in objects.items() if v},
            "visualContainerObjects": container(None, "Key figures: " + ", ".join(i[1] for i in items), background=CANVAS,
                                                border=False, radius=0, padding=0),
            "drillFilterOtherVisuals": True}


def metric_switch() -> dict:
    """Buttons for the Metric field parameter: they change what the trend chart measures."""
    field = column("Metric", "Metric")
    chosen = in_filter("x", "Metric", "Metric", ["Net Sales"], "m")["filter"]
    return {"visualType": "advancedSlicerVisual",
            "query": {"queryState": {"Values": {"projections": [{**projection(field), "active": True}]}}},
            "objects": {
                "general": [{"properties": {"filter": {"filter": chosen}}}],
                "selection": [{"properties": {"strictSingleSelect": lit(True), "singleSelect": lit(True)}}],
                "layout": [{"properties": {"orientation": lit(0), "columnCount": lit(5), "rowCount": lit(1), "cellPadding": lit(6)}}],
                "shapeCustomRectangle": [{"properties": {"tileShape": lit("pill")}, "selector": {"id": "default"}}],
                "fillCustom": [{"properties": {"show": lit(True), "fillColor": color(WHITE)}, "selector": {"id": "default"}},
                               {"properties": {"show": lit(True), "fillColor": color(TEAL)}, "selector": {"id": "selection:selected"}}],
                "outline": [{"properties": {"show": lit(True), "lineColor": color(GREY), "weight": lit(1)}, "selector": {"id": "default"}}],
                "value": [{"properties": {"fontSize": lit(9), "fontColor": color(SLATE), "horizontalAlignment": lit("center")},
                           "selector": {"id": "default"}},
                          {"properties": {"fontColor": color(WHITE)}, "selector": {"id": "selection:selected"}}],
                "padding": [{"properties": {"paddingSelection": lit("Custom"), "topMargin": lit(2), "bottomMargin": lit(2),
                                            "leftMargin": lit(4), "rightMargin": lit(4)}, "selector": {"id": "default"}}]},
            "visualContainerObjects": container(None, "Choose the measure the trend chart shows", background=None, border=False, padding=0),
            "drillFilterOtherVisuals": True}


def trend() -> dict:
    """Weekly trend of the chosen metric with its 4-week average (field parameter x calculation group)."""
    comparison = column("Time Comparison", "Comparison")

    def series(name, hex_value, width, style="solid"):
        sel = {"data": [{"scopeId": {"Comparison": {"ComparisonKind": 0, "Left": comparison,
                                                    "Right": {"Literal": {"Value": f"'{name}'"}}}}}]}
        return ({"properties": {"fill": color(hex_value)}, "selector": sel},
                {"properties": {"strokeWidth": lit(width), "lineStyle": lit(style)}, "selector": sel})
    lines = [series("Current", TEAL, 2), series("Rolling 4-Week Average", AMBER, 3)]
    return {"visualType": "lineChart",
            "query": {"queryState": {
                "Category": {"projections": [{**projection(column("Date", "retail_week")), "active": True}]},
                "Series": {"projections": [projection(comparison)]},
                "Y": {"projections": [projection(measure("Net Sales"))],
                      "fieldParameters": [{"parameterExpr": column("Metric", "Metric"), "index": 0, "length": 1}]}},
                "sortDefinition": sort(column("Date", "retail_week"), False)},
            "objects": {"dataPoint": [x[0] for x in lines], "lineStyles": [x[1] for x in lines],
                        "legend": [{"properties": {"show": lit(True), "position": lit("Top"), "showTitle": lit(False)}}],
                        "labels": [{"properties": {"show": lit(False)}}],
                        "categoryAxis": [{"properties": {"showAxisTitle": lit(True), "titleText": lit("Retail week"),
                                                         "titleFontSize": lit(9)}}],
                        "valueAxis": [{"properties": {"showAxisTitle": lit(False), "gridlineColor": color(BORDER)}}]},
            "visualContainerObjects": container("Weekly trend, 2017", "Line chart by retail week of the chosen metric with its "
                                                "4-week average", "Full weeks only. Choose a metric above; the amber line is its 4-week average."),
            "drillFilterOtherVisuals": True}


def full_weeks() -> dict:
    return {"name": "FullWeeks", "field": column("Date", "days_in_week"), "type": "Categorical",
            "filter": {"Version": 2, "From": [{"Name": "d", "Entity": "Date", "Type": 0}], "Where": [{"Condition": {"In": {
                "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": "days_in_week"}}],
                "Values": [[{"Literal": {"Value": "7L"}}]]}}}]}}


def back_button() -> dict:
    return {"visualType": "actionButton",
            "objects": {"icon": [{"properties": {"show": lit(True), "shapeType": lit("back"),
                                                 "lineColor": color(TEAL), "lineWeight": lit(2)},
                                  "selector": {"id": "default"}}],
                        "text": [{"properties": {"show": lit(True), "text": lit("Back"), "fontColor": color(TEAL),
                                                 "fontSize": lit(10)}, "selector": {"id": "default"}}],
                        "fill": [{"properties": {"show": lit(True), "fillColor": color(WHITE)},
                                  "selector": {"id": "default"}}],
                        "outline": [{"properties": {"show": lit(True), "lineColor": color(BORDER),
                                                    "roundEdge": lit(6)}, "selector": {"id": "default"}}]},
            "visualContainerObjects": {**container(None, "Back to the previous page", background=None,
                                                   border=False, padding=0),
                                       "visualLink": [{"properties": {"show": lit(True), "type": lit("Back")}}]}}


def add_header(page: Page, title: str, answer: str | None, *, note: str | None = None, quarter: bool = False,
               back: bool = False):
    """Menu, page title (a question or topic) and the headline that answers it."""
    add_rail(page)
    side = 160 if quarter or back else 0
    lines = [[run(title, "20pt", bold=True)]] + ([[run(note, "10pt", colour=SLATE)]] if note else [])
    page.add("heading", LEFT, 12, WIDTH - side - (GAP if side else 0), 60 if note else 36, textbox(
        lines, alt=f"Page title: {title}. {note or ''}".strip()))
    if answer:
        table_name = "Sales"
        if "/" in answer:
            table_name, answer = answer.split("/")
        page.add("headline", LEFT, 48, WIDTH - side - (GAP if side else 0), 30, headline(measure(answer, table_name)))
    if quarter:
        page.add("quarter", RIGHT - 160, 20, 160, 44, quarter_slicer(), filters=[comparable_quarters()])
    if back:
        page.add("back", RIGHT - 110, 22, 110, 36, back_button())


# --- report -------------------------------------------------------------------------

def card_text(finding: dict) -> dict:
    """A finding's card text: the short 'card' version when findings.json has one."""
    card = finding.get("card", {})
    return {k: card.get(k, finding[k]) for k in ("evidence", "recommendation", "caveat")}


def lift_subtitle() -> str:
    note = "Observed association, not a causal effect: promotions are not randomly assigned."
    if not SENSITIVITY_PATH.exists():
        return note
    pop = json.loads(SENSITIVITY_PATH.read_text(encoding="utf-8"))["promotions"]["published_population"]
    labels = {"display_mailer": "display + mailer", "display_only": "display only", "mailer_only": "mailer only"}
    parts = [f"{label} {pop[k]['ci95_products_resampled'][0]:.0f}-{pop[k]['ci95_products_resampled'][1]:.0f}%"
             for k, label in labels.items()]
    return "95% CI, products resampled: " + "; ".join(parts) + ". " + note


def build_pages() -> list[Page]:
    pages = []

    # 1. Executive Overview -------------------------------------------------------
    p = Page("executive_overview", "1. Executive Overview")
    add_header(p, "How is the business doing?", "Headline Overview", quarter=True)
    p.add("kpis", LEFT, 86, WIDTH, 122, kpi_strip([
        ("Net Sales", "Net sales", "Net Sales QoQ %", "Color Sales QoQ", "Spark Net Sales", AUTO_UNITS, 2),
        ("Baskets", "Trips", "Baskets QoQ %", "Color Baskets QoQ", "Spark Baskets", None, None),
        ("Avg Basket Value", "Spend per trip", "Avg Basket QoQ %", "Color Basket Value QoQ", "Spark Avg Basket Value", None, None),
        ("Households", "Households", "Households QoQ %", "Color Households QoQ", "Spark Households", None, None),
        ("Discount Rate %", "Discount rate", "Discount Rate Change pts", "Color Discount Change", "Spark Discount Rate", None, None)]))
    p.add("metric", LEFT, 218, 690, 32, metric_switch(), filters=[in_filter("Metrics", "Metric", "Metric", [
        "Net Sales", "Trips", "Households", "Spend per Trip", "Discount Rate %"], "m")])
    p.add("weekly", LEFT, 258, 690, 446, trend(), filters=[full_weeks(), in_filter(
        "Lines", "Time Comparison", "Comparison", ["Current", "Rolling 4-Week Average"], "t")])
    side = LEFT + 690 + GAP
    p.add("departments", side, 218, RIGHT - side, 246, chart(
        "clusteredBarChart", column("Product", "department"), [measure("Bridge Sales Change")],
        "What moved sales?", subtitle="Change from the quarter before, by department",
        tooltips=[measure("Net Sales"), measure("Bridge Trips Effect"), measure("Bridge Basket Value Effect")],
        sort_by=measure("Bridge Sales Change"), thousands=True, bar_color=color_from(measure("Color Bridge Change")),
        alt="Bar chart of the change in net sales by department; rises in teal, falls in amber."),
        filters=[share_at_least("BigMoves", "Sales Change Share %", 0.0018)])
    p.add("segments", side, 478, RIGHT - side, 226, chart(
        "clusteredBarChart", column("Household", "rfm_segment"), [measure("Segment Sales Share %")],
        "Who buys?", subtitle="Share of the quarter's sales by RFM segment",
        tooltips=[measure("Households"), measure("Sales per Household")],
        sort_by=column("Household", "rfm_segment"), descending=False, bar_color=color_from(measure("Color RFM Segment")),
        alt="Bar chart of share of sales by RFM segment; Champions in teal, At risk in amber."))
    p.no_filter("quarter", ["weekly"])
    p.no_filter("weekly", ["kpis", "headline", "departments", "segments"])
    pages.append(p)

    # 2. Revenue Drivers ----------------------------------------------------------
    p = Page("revenue_drivers", "2. Revenue Drivers")
    add_header(p, "Why did sales change?", "Headline Drivers", quarter=True)
    p.add("kpis", LEFT, 88, WIDTH, 84, kpi_strip([
        ("Bridge Sales Change", "Sales change", None, "Color Sales QoQ", None, 1000, 1),
        ("Bridge Trips Effect", "From number of trips", None, "Color Baskets QoQ", None, 1000, 1),
        ("Bridge Basket Value Effect", "From spend per trip", None, "Color Basket Value QoQ", None, 1000, 1),
        ("Baskets QoQ %", "Trips", None, "Color Baskets QoQ"),
        ("Avg Basket QoQ %", "Spend per trip", None, "Color Basket Value QoQ")]))
    p.add("departments", LEFT, 186, 400, 268, chart(
        "clusteredBarChart", column("Product", "department"), [measure("Bridge Sales Change")],
        "Which departments moved sales?", subtitle="Right-click a bar > Drill through > Department Detail",
        tooltips=[measure("Net Sales"), measure("Bridge Trips Effect"), measure("Bridge Basket Value Effect")],
        sort_by=measure("Bridge Sales Change"), thousands=True, bar_color=color_from(measure("Color Bridge Change")),
        tooltip_page="tooltip_department",
        alt="Bar chart of the change in net sales by department, largest rise first; falls in amber."),
        filters=[share_at_least("BigMoves", "Sales Change Share %", 0.0013)])
    p.add("walk", LEFT + 414, 186, WIDTH - 414, 268, walk())
    p.add("by_quarter", LEFT, 468, 320, 236, chart(
        "clusteredColumnChart", column("Date", "quarter_name"),
        [measure("Bridge Trips Effect"), measure("Bridge Basket Value Effect")],
        "Trips or spend per trip?", subtitle="Effect on sales, every quarter",
        tooltips=[measure("Bridge Sales Change"), measure("Net Sales")],
        sort_by=column("Date", "quarter_name"), descending=False, second_color=AMBER, thousands=True,
        alt="Column chart of the trips effect (teal) and basket value effect (amber) for each quarter of 2017."),
        filters=[comparable_quarters()])
    p.add("bridge", LEFT + 334, 468, 420, 236, table(
        [column("Product", "department"), measure("Net Sales"), measure("Bridge Sales Change"),
         measure("Bridge Trips Effect"), measure("Bridge Basket Value Effect")],
        "Every department, split the same way",
        sort_by=measure("Bridge Sales Change"), headers={"Net Sales": "Sales", "Bridge Sales Change": "Change",
                                                         "Bridge Trips Effect": "Trips", "Bridge Basket Value Effect": "Spend"},
        thousands=[measure("Net Sales"), measure("Bridge Sales Change"), measure("Bridge Trips Effect"),
                   measure("Bridge Basket Value Effect")], bars=[measure("Bridge Sales Change")],
        alt="Table of net sales, sales change, trips effect and basket value effect by department, with totals."))
    p.add("segments", LEFT + 768, 468, WIDTH - 768, 236, chart(
        "clusteredBarChart", column("RFM Migration", "to_segment"),
        [measure("Migrating Households", "RFM Migration")],
        "Which customers were left?", subtitle="Households by segment at quarter end. Right-click > Drill through",
        tooltips=[measure("Moved In %", "RFM Migration")],
        sort_by=column("RFM Migration", "to_segment"), descending=False,
        alt="Bar chart of households in each RFM segment at the end of the chosen quarter."))
    p.no_filter("quarter", ["by_quarter", "walk"])
    # The effects count store-wide trips; Trips would count only the clicked department's.
    for source in ("departments", "bridge", "walk"):
        p.no_filter(source, ["kpis", "headline"])
    for source in ("departments", "bridge", "by_quarter", "segments"):
        p.no_filter(source, ["walk"])
    pages.append(p)

    # 3. Customer Analytics -------------------------------------------------------
    p = Page("customer_analytics", "3. Customer Analytics")
    add_header(p, "Which customers matter most?", "Headline Customers")
    p.add("kpis", LEFT, 88, WIDTH, 84, kpi_strip([
        ("Households", "Shopping households"), ("Repeat Household Rate %", "Made two or more trips"),
        ("Baskets per Household", "Trips per household"), ("Sales per Household", "Sales per household"),
        ("Top 10% Household Share", "Sales from the top 10%")]))
    p.add("rfm_bar", LEFT, 186, 460, 292, chart(
        "clusteredBarChart", column("Household", "rfm_segment"),
        [measure("Segment Household Share %"), measure("Segment Sales Share %")],
        "Who brings in the sales?", subtitle="Share of households against share of sales, by RFM segment",
        tooltips=[measure("Households"), measure("Sales per Household"), measure("Baskets per Household")],
        sort_by=column("Household", "rfm_segment"), descending=False, first_color=GREY, second_color=TEAL, names=("Share of households", "Share of sales"),
        alt="Bar chart by RFM segment: share of households in grey, share of sales in teal."))
    p.add("rfm_table", LEFT + 474, 186, WIDTH - 474, 292, table(
        [column("Household", "rfm_segment"), measure("Households"), measure("Sales per Household"),
         measure("Baskets per Household"), measure("Avg Basket Value"), measure("Discount Rate %"),
         measure("Segment Sales Share %")],
        "What each segment is worth", sort_by=column("Household", "rfm_segment"), descending=False,
        headers={"rfm_segment": "Segment", "Sales per Household": "Sales/hh", "Baskets per Household": "Trips/hh",
                 "Avg Basket Value": "Spend/trip", "Discount Rate %": "Discount", "Segment Sales Share %": "Sales share"},
        bars=[measure("Sales per Household"), measure("Segment Sales Share %")],
        subtitle="Recency, frequency and spend quintiles at 1 January 2018", row_padding=2))
    p.add("income", LEFT, 492, 460, 212, chart(
        "clusteredColumnChart", column("Household", "income_band"), [measure("Sales per Household")],
        "Do higher-income households spend more?", subtitle="Sales per household, surveyed households only",
        tooltips=[measure("Households"), measure("Private Label Share %")],
        sort_by=measure("Sales per Household"), alt="Column chart of annual sales per household by income band."),
        filters=[surveyed()])
    p.add("composition", LEFT + 474, 492, WIDTH - 474, 212, chart(
        "clusteredBarChart", column("Household", "household_comp"), [measure("Sales per Household")],
        "Do households with children spend more?", subtitle="Sales per household, surveyed households only",
        tooltips=[measure("Households"), measure("Avg Basket Value")],
        sort_by=measure("Sales per Household"), alt="Bar chart of annual sales per household by household composition."),
        filters=[surveyed()])
    pages.append(p)

    # 4. Product Analytics ------------------------------------------------------
    p = Page("product_analytics", "4. Product Analytics")
    add_header(p, "What sells, and what sells together?", "Headline Products")
    p.add("departments", LEFT, 88, 400, 300, chart(
        "clusteredBarChart", column("Product", "department"), [measure("Net Sales")],
        "Sales by department", subtitle="Right-click a bar > Drill through > Department Detail",
        tooltips=[measure("Category Sales Share %"), measure("Product Penetration %"),
                  measure("Private Label Share %"), measure("Discount Rate %")],
        sort_by=measure("Net Sales"), thousands=True, tooltip_page="tooltip_department"),
        filters=[share_at_least("Larger", "Category Sales Share %", 0.005)])
    p.add("reach", LEFT + 414, 88, WIDTH - 414, 300, scatter(
        column("Product", "product_category"), measure("Product Penetration %"), measure("Net Sales"),
        measure("Private Label Share %"), "Which categories reach the most households?",
        subtitle="Each dot is a category; larger dots have a higher own-brand share. Categories with at least 0.12% of sales.",
        tooltips=[measure("Category Sales Share %"), measure("Discount Rate %")],
        x_title="Share of households buying", y_title="Net sales",
        alt="Scatter chart of categories: share of households buying across, net sales up, dot size own-brand share."),
        filters=[share_at_least("Larger", "Category Sales Share %", 0.0012)])
    p.add("categories", LEFT, 402, 520, 302, table(
        [column("Product", "product_category"), measure("Net Sales"), measure("Category Sales Share %"),
         measure("Product Penetration %"), measure("Private Label Share %")],
        "Top categories", sort_by=measure("Net Sales"), thousands=[measure("Net Sales")],
        headers={"Net Sales": "Sales", "Category Sales Share %": "Share", "Product Penetration %": "Households",
                 "Private Label Share %": "Own brand"},
        bars=[measure("Net Sales"), measure("Product Penetration %")], widths=(174, 80, 54, 82, 74),
        subtitle="Households: the share of all households that bought from the category"))
    p.add("affinity", LEFT + 534, 402, WIDTH - 534, 302, table(
        [column("Basket Affinity", "category_a"), column("Basket Affinity", "category_b"),
         measure("Affinity Lift", "Basket Affinity"), column("Basket Affinity", "baskets_together")],
        "Bought together more often than chance",
        sort_by=measure("Affinity Lift", "Basket Affinity"), totals=False,
        headers={"category_a": "Category", "category_b": "Bought with", "Affinity Lift": "Times chance",
                 "baskets_together": "Baskets"},
        bars=[measure("Affinity Lift", "Basket Affinity")], widths=(150, 196, 76, 60),
        subtitle="All stores. 4.6 means the pair shares a basket 4.6 times as often as chance would give"))
    pages.append(p)

    # 5. Store Performance ----------------------------------------------------------
    p = Page("store_performance", "5. Store Performance")
    add_header(p, "Which stores do these households use?", "Headline Stores", quarter=True)
    p.add("kpis", LEFT, 88, WIDTH, 84, kpi_strip([
        ("Net Sales", "Net sales", None, None, None, AUTO_UNITS, 2), ("Stores with Sales", "Stores with sales"),
        ("Stores with 30+ Households", "With 30+ households"),
        ("Sales in Stores with 30+ Households %", "Their share of sales"), ("Avg Basket Value", "Spend per trip")]))
    enough = measure_at_least("EnoughHouseholds", "Households", 30)
    p.add("scatter", LEFT, 186, 460, 268, scatter(
        column("Store", "store_name"), measure("Households"), measure("Avg Basket Value"), measure("Net Sales"),
        "Reach against spend per trip", subtitle="Larger dots sell more. Click a store to filter the page.",
        tooltips=[measure("Net Sales QoQ %"), measure("Baskets per Household")],
        x_title="Panel households", y_title="Spend per trip",
        alt="Scatter chart of stores: panel households across, average basket value up, bubble size net sales."),
        filters=[enough])
    p.add("stores", LEFT + 474, 186, WIDTH - 474, 268, table(
        [column("Store", "store_name"), measure("Net Sales"), measure("Store Sales Share %"),
         measure("Net Sales QoQ %"), measure("Households"), measure("Baskets per Household"),
         measure("Avg Basket Value")],
        "Stores with 30 or more panel households", sort_by=measure("Net Sales"), thousands=[measure("Net Sales")],
        headers={"Net Sales": "Sales", "Store Sales Share %": "Share", "Net Sales QoQ %": "vs prior qtr",
                 "Baskets per Household": "Trips/hh", "Avg Basket Value": "Spend/trip"},
        bars=[measure("Net Sales")], font_colors={"Sales.Net Sales QoQ %": measure("Color Sales QoQ")},
        subtitle="Panel sales only, so this is not a store's true size",
        alt="Table of stores by net sales, with share, growth, households, trips per household and basket value."),
        filters=[enough])
    p.add("departments", LEFT, 468, 460, 236, chart(
        "clusteredBarChart", column("Product", "department"), [measure("Net Sales")],
        "What do they buy there?", subtitle="Net sales by department: all stores, or the store you click",
        tooltips=[measure("Net Sales QoQ %"), measure("Private Label Share %"), measure("Discount Rate %")],
        sort_by=measure("Net Sales"), thousands=True, alt="Bar chart of net sales by department."))
    p.add("by_month", LEFT + 474, 468, WIDTH - 474, 236, chart(
        "clusteredColumnChart", column("Date", "month_name"), [measure("Net Sales")],
        "How do sales move month by month?", subtitle="Full year: all stores, or the store you click",
        tooltips=[measure("Baskets"), measure("Households"), measure("Net Sales MoM %")],
        sort_by=column("Date", "month_name"), descending=False, thousands=True,
        alt="Column chart of net sales by month for 2017."))
    p.no_filter("quarter", ["by_month"])
    p.no_filter("scatter", ["headline"])
    p.no_filter("stores", ["headline"])
    pages.append(p)

    # 6. Promotion Effectiveness ------------------------------------------------
    p = Page("promotion_effectiveness", "6. Promotion Effectiveness")
    add_header(p, "Do promotions and campaigns work?", "Campaign Tests/Headline Promotions")
    p.add("kpis", LEFT, 88, WIDTH, 84, kpi_strip([
        ("Promo Sales Share %", "Sales sold on loyalty discount"), ("Discount Rate %", "Retailer discount rate"),
        ("Habitual Redemption %", HABITUAL_LABEL), ("Scored Redemptions", "Coupon redemptions scored")], label_size=9))
    ct = "Campaign Tests"
    p.add("lift", LEFT, 186, 528, 250, chart(
        "clusteredColumnChart", column("Promotion Lift", "promotion"), [measure("Promotion Lift %", "Promotion Lift")],
        PROMO_CHART_TITLE, subtitle=lift_subtitle(),
        tooltips=[measure("Lift CI Low %", "Promotion Lift"), measure("Lift CI High %", "Promotion Lift")],
        sort_by=measure("Promotion Lift %", "Promotion Lift"),
        interval=(measure("Lift CI Low %", "Promotion Lift"), measure("Lift CI High %", "Promotion Lift"))))
    effects = chart("clusteredColumnChart", column(ct, "campaign_type"), [measure("Campaign Effect", ct)],
                    "Did spending already differ before launch?",
                    subtitle="$ per household per week, with 95% intervals. Amber is the placebo: before launch it should be zero.",
                    tooltips=[measure("Effect CI Low", ct), measure("Effect CI High", ct)],
                    sort_by=column(ct, "campaign_type"), descending=False,
                    interval=(measure("Effect CI Low", ct), measure("Effect CI High", ct)),
                    alt="Column chart of launch effect and placebo effect by campaign type, with 95% intervals.")
    effects["query"]["queryState"]["Series"] = {"projections": [projection(column(ct, "test"))]}
    effects["objects"]["dataPoint"] = [
        {"properties": {"fill": color(c)}, "selector": {"data": [{"scopeId": {"Comparison": {
            "ComparisonKind": 0, "Left": column(ct, "test"), "Right": {"Literal": {"Value": f"'{name}'"}}}}}]}}
        for name, c in (("Launch effect", MUTED), ("Placebo (pre-launch)", AMBER))]
    effects["objects"]["labels"] = [{"properties": {"show": lit(False)}}]  # the table below has the values
    effects["objects"]["legend"] = [{"properties": {"show": lit(True), "position": lit("Top"), "showTitle": lit(False)}}]
    p.add("effects", LEFT + 542, 186, WIDTH - 542, 250, effects)
    p.add("tests", LEFT, 450, 496, 214, table(
        [column(ct, "campaign_type"), column(ct, "test"), column(ct, "effect_per_household_week"), column(ct, "ci_low"),
         column(ct, "ci_high"), column(ct, "p_value"), column(ct, "significant")],
        TESTS_TITLE, sort_by=column(ct, "campaign_type"), descending=False, totals=False,
        headers={"campaign_type": "Type", "effect_per_household_week": "Effect", "ci_low": "CI low", "ci_high": "CI high"},
        back_colors={"Campaign Tests.significant": measure("Color Placebo Highlight", ct)},
        font_colors={"Campaign Tests.effect_per_household_week": measure("Color Effect", ct)}, row_padding=0))
    p.add("deal", LEFT + 510, 450, 330, 214, chart(
        "clusteredBarChart", column("Household", "deal_segment"), [measure("Segment Sales Share %")],
        "Who depends on deals?", subtitle="Share of sales by household deal segment", label_room=50,
        tooltips=[measure("Households"), measure("Sales per Household")],
        sort_by=column("Household", "deal_segment"), descending=False))
    p.add("habitual", LEFT + 854, 450, WIDTH - 854, 214, chart(
        "clusteredColumnChart", column("Coupon Redemptions", "campaign_type"), [measure("Habitual Redemption %")],
        "Bought before redeeming?", subtitle=HABITUAL_CHART_TITLE, alt=HABITUAL_CHART_TITLE,
        tooltips=[measure("Scored Redemptions"), measure("Habitual Redemptions")],
        sort_by=column("Coupon Redemptions", "campaign_type"), descending=False))
    p.add("caption", LEFT, 668, WIDTH, 44, textbox(
        [[run(TESTS_CAPTION, "8.5pt", colour=SLATE)], [run(PROMO_SUBTITLE, "8.5pt", colour=SLATE)]],
        alt="What the placebo test shows, and what these estimates can't show"))
    pages.append(p)

    # 7. Business Recommendations -----------------------------------------------
    p = Page("recommendations", "7. Business Recommendations")
    add_header(p, "What should we do next?", None,
               note="Five findings, each with its evidence, action, caveat and confidence. No savings or ROI are claimed.")
    findings = json.loads(FINDINGS_PATH.read_text(encoding="utf-8")) if FINDINGS_PATH.exists() else []
    half = (WIDTH - GAP) // 2
    rows = ((74, 194), (273, 228), (506, 210))  # top and height; the longest cards are in the middle
    spots = [(LEFT + (i % 2) * (half + GAP), *rows[i // 2]) for i in range(6)]
    for i, (f, (x, y, h)) in enumerate(zip(findings, spots, strict=False)):
        conf = f["confidence"].split(":")[0]
        accent = TEAL if conf.startswith("High") else (AMBER if conf.startswith("Moderate") else MUTED)
        p.add(f"accent_{i}", x, y, 6, h, textbox([[run(" ", "6pt")]], alt=f"{conf} confidence marker", background=accent))
        text = card_text(f)
        p.add(f"finding_{i}", x + 6, y, half - 6, h, textbox([
            [run(f"{i + 1}. {f['title']}", "11.5pt", bold=True, colour=INK)],
            [run(text["evidence"], "8.5pt")],
            [run("Action: ", "8.5pt", bold=True, colour=TEAL), run(text["recommendation"], "8.5pt")],
            [run("Caveat: ", "8.5pt", bold=True), run(text["caveat"], "8.5pt", colour=SLATE)],
            [run("Confidence: ", "8.5pt", bold=True), run(conf, "8.5pt", bold=True, colour=accent if accent != MUTED else SLATE)],
        ], alt=f"Finding {i + 1}: {f['title']}", card=True))
    x, y, h = spots[5]
    p.add("accent_limits", x, y, 6, h, textbox([[run(" ", "6pt")]], alt="Limitations marker", background=NAVY))
    p.add("limitations", x + 6, y, half - 6, h, textbox([
        [run("Limitations", "11.5pt", bold=True, colour=INK)],
        [run("- A loyalty panel of 2,469 households, not total store sales.", "9pt")],
        [run("- One year (2017). No cost or margin data, so no profitability analysis.", "9pt")],
        [run(LIMITATION_RANDOMISED, "9pt")],
        [run("- Demographics cover 32% of households.", "9pt")],
        [run("Side bar: teal = high confidence, amber = moderate, grey = cannot conclude.", "9pt", colour=SLATE)],
        [run("Methods and data quality: docs/methodology.md, docs/data_quality.md.", "9pt", colour=SLATE)],
    ], alt="Limitations of the analysis", card=True))
    pages.append(p)

    # 8. Department Detail (drill-through target, hidden from tabs) --------------
    drill_filter = {"name": "DrillDepartment", "field": column("Product", "department"), "type": "Categorical",
                    "howCreated": "Drillthrough"}
    p = Page("department_detail", "Department Detail", filters=[drill_filter], hidden=True, binding={
        "name": "DepartmentDrillthrough", "type": "Drillthrough",
        "parameters": [{"name": "DepartmentParam", "boundFilter": "DrillDepartment",
                        "fieldExpr": column("Product", "department")}]})
    add_header(p, "Department detail", "Headline Department", back=True)
    p.add("kpis", LEFT, 88, WIDTH, 84, kpi_strip([
        ("Net Sales", "Net sales", None, None, None, 1000, 1), ("Category Sales Share %", "Share of all sales"),
        ("Product Penetration %", "Households buying"), ("Private Label Share %", "Own-brand share"),
        ("Discount Rate %", "Discount rate")]))
    p.add("trend", LEFT, 186, 520, 518, chart(
        "lineChart", column("Date", "retail_week"), [measure("Net Sales")], "Weekly net sales",
        subtitle="Filters from the page you came from still apply, so a quarter can start or end on a part week.", tooltips=[measure("Baskets"), measure("Households")],
        sort_by=column("Date", "retail_week"), descending=False, thousands=True), filters=[full_weeks()])
    p.add("cats", LEFT + 534, 186, WIDTH - 534, 518, table(
        [column("Product", "product_category"), measure("Net Sales"), measure("Product Penetration %"),
         measure("Private Label Share %"), measure("Discount Rate %")],
        "Categories in this department", sort_by=measure("Net Sales"), thousands=[measure("Net Sales")],
        headers={"Net Sales": "Sales", "Product Penetration %": "Households", "Private Label Share %": "Own brand",
                 "Discount Rate %": "Discount"}, bars=[measure("Net Sales")],
        widths=(172, 80, 84, 80, 72)))
    pages.append(p)

    # 9. Segment Movement (drill-through target) -----------------------------------
    drill_filter = {"name": "DrillSegment", "field": column("RFM Migration", "to_segment"), "type": "Categorical",
                    "howCreated": "Drillthrough"}
    p = Page("segment_movement", "Segment Movement", filters=[drill_filter], hidden=True, binding={
        "name": "SegmentDrillthrough", "type": "Drillthrough",
        "parameters": [{"name": "SegmentParam", "boundFilter": "DrillSegment",
                        "fieldExpr": column("RFM Migration", "to_segment")}]})
    rm = "RFM Migration"
    add_header(p, "Where did these households come from?", "RFM Migration/Headline Segment", back=True)
    p.add("origin", LEFT, 88, 620, 616, chart(
        "clusteredBarChart", column(rm, "from_segment"), [measure("Migrating Households", rm)], "Segment a month earlier",
        subtitle="The same segment means the household stayed. Monthly segments use a 3-month window, so counts differ "
                 "from Customer Analytics.",
        tooltips=[measure("Prior Segment Share %", rm)], sort_by=measure("Migrating Households", rm),
        alt="Bar chart of the segment these households were in a month earlier."))
    p.add("origin_table", LEFT + 634, 88, WIDTH - 634, 330, table(
        [column(rm, "from_segment"), measure("Migrating Households", rm), measure("Prior Segment Share %", rm)],
        "The same, as shares", sort_by=measure("Migrating Households", rm), bars=[measure("Prior Segment Share %", rm)],
        headers={"Prior Segment Share %": "Share"}, widths=(170, 110, 110)))
    p.add("months", LEFT + 634, 432, WIDTH - 634, 272, table(
        [column("Date", "month_name"), measure("Migrating Households", rm), measure("Moved In %", rm)],
        "Month by month in the quarter", sort_by=column("Date", "month_name"), descending=False, totals=False, widths=(150, 120, 120)))
    pages.append(p)

    # 10. Campaign Type Detail (drill-through target) --------------------------------
    # The tests table has one row per type and test, so the clicked row would also filter
    # to its test and hide the placebo: this page takes the campaign type only.
    drill_filter = {"name": "DrillCampaignType", "field": column(ct, "campaign_type"),
                    "type": "Categorical", "howCreated": "Drillthrough"}
    p = Page("campaign_type_detail", "Campaign Type Detail", filters=[drill_filter], hidden=True, binding={
        "name": "CampaignTypeDrillthrough", "type": "Drillthrough", "acceptsFilterContext": "None",
        "parameters": [{"name": "CampaignTypeParam", "boundFilter": "DrillCampaignType",
                        "fieldExpr": column(ct, "campaign_type")}]})
    add_header(p, "Can this campaign's effect be trusted?", None, back=True,
               note="The launch effect beside its placebo test. National estimate: the same whichever stores a user may see.")
    p.add("reading", LEFT, 82, WIDTH, 30, headline(measure("Campaign Reading", ct)))
    p.add("kpis", LEFT, 118, WIDTH, 84, kpi_strip([
        (first_value(ct, "campaign_type"), "Campaign type"),
        (measure("Launch Effect", ct), "Launch effect, $ per household a week"),
        (measure("Placebo Effect", ct), "Placebo effect, $ per household a week"),
        (measure("Placebo Check", ct), "Placebo check")], label_size=9))
    effects = chart(
        "clusteredColumnChart", column(ct, "test"), [measure("Campaign Effect", ct)],
        "Effect per household per week", subtitle="With 95% intervals. Grey: the placebo (amber) failed, so don't read the "
                                                  "launch effect as real.",
        tooltips=[column(ct, "ci_low"), column(ct, "ci_high"), column(ct, "p_value")],
        sort_by=column(ct, "test"), descending=False, bar_color=color_from(measure("Color Campaign Test", ct)),
        interval=(measure("Effect CI Low", ct), measure("Effect CI High", ct)))
    effects["objects"]["labels"] = [{"properties": {"show": lit(False)}}]  # the cards above have the values
    p.add("effects", LEFT, 216, 430, 488, effects)
    p.add("tests", LEFT + 444, 216, WIDTH - 444, 180, table(
        [column(ct, "test"), column(ct, "effect_per_household_week"), column(ct, "ci_low"), column(ct, "ci_high"),
         column(ct, "p_value"), column(ct, "significant")],
        "Both tests, with 95% intervals", sort_by=column(ct, "test"), descending=False, totals=False,
        headers={"effect_per_household_week": "Effect"},
        back_colors={"Campaign Tests.significant": measure("Color Placebo Highlight", ct)}))
    p.add("method", LEFT + 444, 410, WIDTH - 444, 294, textbox([
        [run("What the placebo test does", "12pt", bold=True, colour=INK)],
        [run("It pretends the campaign started earlier, in weeks when nothing had been sent, and measures the "
             "effect again. The right answer is zero.", "10pt")],
        [run("If it is not zero, targeted and other households were already moving apart, so the launch effect "
             "mixes the campaign with that earlier difference.", "10pt")],
        [run("Method and event study: docs/methodology.md, docs/experiment_design.md.", "9pt", colour=SLATE)],
    ], alt="Explanation of the placebo test", card=True))
    pages.append(p)

    # 11. Hover page for departments -------------------------------------------------
    # No change against the prior quarter here: Product Analytics shows the whole year.
    p = Page("tooltip_department", "Department tooltip", hidden=True, tooltip=True)
    p.add("headline", 10, 6, 460, 28, headline(measure("Headline Department"), size=10))
    p.add("sales", 10, 38, 460, 72, kpi_strip([("Net Sales", "Net sales; the line is the full year", None, None, "Spark Net Sales",
                                                1000, 1)], size=16, label_size=9))
    p.add("kpis", 10, 118, 460, 62, kpi_strip([
        ("Product Penetration %", "Households buying"), ("Private Label Share %", "Own-brand share"),
        ("Discount Rate %", "Discount rate")], size=13, label_size=9))
    pages.append(p)
    return pages


# --- wording sync for a report saved by Power BI Desktop ----------------------------

def _dump_saved(data: dict) -> str:
    """Power BI Desktop's own layout: 2-space indent, CRLF, no final newline."""
    return json.dumps(data, indent=2, ensure_ascii=False).replace("\n", "\r\n")


def _strings(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _strings(v, (*path, k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _strings(v, (*path, i))
    elif isinstance(node, str):
        yield path, node


def _save_edit(path: Path, before: dict, after: dict) -> bool:
    """Write `after`, changing as little of the saved file as possible.

    A file Desktop saves in the same layout json.dumps produces is rewritten whole.
    Otherwise (for example coordinates with more digits than Python prints after a
    visual was moved by hand), only the changed strings are replaced in the text,
    and the result must parse to exactly `after`.
    """
    raw = path.read_bytes().decode("utf-8")
    if after == before:
        return False
    if _dump_saved(before) == raw:
        text = _dump_saved(after)
    else:
        old, new = dict(_strings(before)), dict(_strings(after))
        if old.keys() != new.keys():
            raise SystemExit(f"{path}: the edit adds fields; the file layout can't be kept.")
        text = raw
        for key in old:
            if old[key] != new[key]:
                text = text.replace(json.dumps(old[key], ensure_ascii=False),
                                    json.dumps(new[key], ensure_ascii=False))
        if json.loads(text) != after:
            raise SystemExit(f"{path}: in-place text edit did not give the intended result.")
    path.write_bytes(text.encode("utf-8"))
    return True


def _set_container_text(v: dict, obj: str, value: str) -> None:
    v["visual"]["visualContainerObjects"][obj][0]["properties"]["text"] = lit(value)


def _set_alt(v: dict, value: str) -> None:
    v["visual"]["visualContainerObjects"]["general"][0]["properties"]["altText"] = lit(value)


def _set_display_names(v: dict) -> None:
    for role in v["visual"]["query"]["queryState"].values():
        for proj in role["projections"]:
            if proj["nativeQueryRef"] in DISPLAY_NAMES:
                proj["displayName"] = DISPLAY_NAMES[proj["nativeQueryRef"]]


def _runs(v: dict) -> list[list[dict]]:
    return [para["textRuns"] for para in v["visual"]["objects"]["general"][0]["properties"]["paragraphs"]]


def sync_text() -> list[Path]:
    """Apply this file's wording to the saved report without touching layout or formatting."""
    pages = DEFINITION / "pages"
    edits: dict[str, callable] = {}

    def lift_edit(v):
        _set_container_text(v, "title", PROMO_CHART_TITLE)
        _set_container_text(v, "subTitle", lift_subtitle())
        _set_alt(v, PROMO_CHART_TITLE)
        _set_display_names(v)
    edits["promotion_effectiveness/lift"] = lift_edit

    def habitual_edit(v):
        _set_container_text(v, "subTitle", HABITUAL_CHART_TITLE)
        _set_alt(v, HABITUAL_CHART_TITLE)
        _set_display_names(v)
    edits["promotion_effectiveness/habitual"] = habitual_edit

    def kpi_edit(v):
        v["visual"]["query"]["queryState"]["Data"]["projections"][2]["displayName"] = HABITUAL_LABEL
    edits["promotion_effectiveness/kpis"] = kpi_edit

    def limitations_edit(v):
        runs = _runs(v)
        line = next(r for r in runs if "randomised" in r[0]["value"])
        line[0]["value"] = LIMITATION_RANDOMISED
    edits["recommendations/limitations"] = limitations_edit

    def tests_edit(v):
        _set_container_text(v, "title", TESTS_TITLE)
        _set_alt(v, TESTS_TITLE)
    edits["promotion_effectiveness/tests"] = tests_edit

    def caption_edit(v):
        _runs(v)[0][0]["value"], _runs(v)[1][0]["value"] = TESTS_CAPTION, PROMO_SUBTITLE
    edits["promotion_effectiveness/caption"] = caption_edit

    findings = json.loads(FINDINGS_PATH.read_text(encoding="utf-8"))
    for i, f in enumerate(findings):
        def finding_edit(v, i=i, f=f):
            conf = f["confidence"].split(":")[0]
            runs = _runs(v)
            if runs[4][1]["value"] != conf:
                raise SystemExit(f"finding_{i}: confidence changed to {conf}; rebuild the page instead.")
            text = card_text(f)
            runs[0][0]["value"] = f"{i + 1}. {f['title']}"
            runs[1][0]["value"] = text["evidence"]
            runs[2][1]["value"] = text["recommendation"]
            runs[3][1]["value"] = text["caveat"]
            _set_alt(v, f"Finding {i + 1}: {f['title']}")
        edits[f"recommendations/finding_{i}"] = finding_edit

    changed = []
    for key, edit in edits.items():
        page, visual = key.split("/")
        path = pages / page / "visuals" / visual / "visual.json"
        before = json.loads(path.read_bytes().decode("utf-8"))
        after = json.loads(json.dumps(before))
        edit(after)
        if _save_edit(path, before, after):
            changed.append(path)
    for page in build_pages():  # tab names carry the page number
        path = pages / page.name / "page.json"
        before = json.loads(path.read_bytes().decode("utf-8"))
        if _save_edit(path, before, {**before, "displayName": page.display}):
            changed.append(path)
    return changed


def write_pages(names: list[str]) -> None:
    """(Re)write only the named pages and the page order; every other page is left as saved."""
    pages = build_pages()
    unknown = set(names) - {p.name for p in pages}
    if unknown:
        raise SystemExit(f"Unknown pages: {', '.join(sorted(unknown))}")
    for page in pages:
        if page.name in names:
            page_dir = DEFINITION / "pages" / page.name
            if page_dir.exists():
                shutil.rmtree(page_dir)
            page.save()
    path = DEFINITION / "pages" / "pages.json"
    saved = json.loads(path.read_bytes().decode("utf-8"))
    path.write_bytes(_dump_saved({**saved, "pageOrder": [p.name for p in pages]}).encode("utf-8"))


def main() -> None:
    if DEFINITION.exists():
        for child in DEFINITION.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    write(REPORT_DIR / "definition.pbir", {
        "$schema": f"{SCHEMA}/item/report/definitionProperties/2.0.0/schema.json", "version": "4.0",
        "datasetReference": {"byPath": {"path": "../Retail_Analytics.SemanticModel"}}})
    write(DEFINITION / "version.json", {
        "$schema": f"{SCHEMA}/item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    theme_file = CUSTOM_THEME.name
    write(DEFINITION / "report.json", {
        "$schema": f"{SCHEMA}/item/report/definition/report/1.0.0/schema.json",
        "themeCollection": {
            "baseTheme": {"name": BASE_THEME, "reportVersionAtImport": "5.55", "type": "SharedResources"},
            "customTheme": {"name": theme_file, "reportVersionAtImport": "5.55", "type": "RegisteredResources"},
        },
        "layoutOptimization": "None",
        "resourcePackages": [
            {"name": "SharedResources", "type": "SharedResources",
             "items": [{"name": BASE_THEME, "path": f"BaseThemes/{BASE_THEME}.json", "type": "BaseTheme"}]},
            {"name": "RegisteredResources", "type": "RegisteredResources",
             "items": [{"name": theme_file, "path": theme_file, "type": "CustomTheme"}]},
        ],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True},
    })
    base_target = REPORT_DIR / "StaticResources" / "SharedResources" / "BaseThemes" / f"{BASE_THEME}.json"
    if not base_target.exists():
        base_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BASE_THEME_SOURCE, base_target)
    custom_target = REPORT_DIR / "StaticResources" / "RegisteredResources" / theme_file
    custom_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CUSTOM_THEME, custom_target)
    pages = build_pages()
    for page in pages:
        page.save()
    write(DEFINITION / "pages" / "pages.json", {
        "$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.name for p in pages], "activePageName": pages[0].name})
    print(f"Wrote {len(pages)} pages, {sum(len(p.visuals) for p in pages)} visuals to {DEFINITION}")


if __name__ == "__main__":
    if "--sync-text" in sys.argv[1:]:
        for changed in sync_text():
            print(f"updated {changed.relative_to(ROOT)}")
    elif "--pages" in sys.argv[1:]:
        write_pages(sys.argv[sys.argv.index("--pages") + 1].split(","))
    else:
        main()
