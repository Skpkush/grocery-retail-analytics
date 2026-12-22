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
WHITE, CANVAS, HEADER_BAND = "#FFFFFF", "#F8FAFC", "#F1F5F9"
GRADIENT_MAX = "#99F6E4"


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
DEPARTMENT_SUBTITLE = ("Drill-through from Product Analytics or Revenue Drivers. Filters from that page still apply. "
                       "Use the Back button to return.")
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
        text = f"'{value}'"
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


def q4() -> dict:
    return in_filter("Q4", "Date", "quarter_name", ["Q4 2017"], "d")


def surveyed() -> dict:
    return in_filter("Surveyed", "Household", "has_demographics", [True], "h")


# --- container formatting (title, background, border, alt text) -----------------

def container(title: str | None, alt: str, subtitle: str | None = None, *, background: str | None = WHITE,
              border: bool = True, radius: int = 8, padding: int | None = None) -> dict:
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
        objs["background"] = [{"properties": {"show": lit(False)}}]
    else:
        objs["background"] = [{"properties": {"show": lit(True), "color": color(background),
                                               "transparency": lit(0)}}]
    objs["border"] = [{"properties": {"show": lit(border), "color": color(BORDER), "radius": lit(radius)}}]
    objs["dropShadow"] = [{"properties": {"show": lit(False)}}]
    if padding is not None:
        objs["padding"] = [{"properties": {k: lit(padding) for k in ("top", "bottom", "left", "right")}}]
    return objs


# --- pages and visuals ------------------------------------------------------------

class Page:
    def __init__(self, name, display, filters=None, binding=None, hidden=False):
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


def heading(text: str, sub: str) -> dict:
    return textbox([[run(text, "20pt", bold=True)], [run(sub, "10pt", colour=SLATE)]],
                   alt=f"Page title: {text}. {sub}")


MILLIONS_MEASURES = {"Net Sales"}  # shown as $1.10M; everything else unabbreviated


def card(field: dict, label: str, *, font: int = 24, value_color: dict | None = None) -> dict:
    name = field.get("Measure", {}).get("Property", "")
    units, precision = (1_000_000, 2) if name in MILLIONS_MEASURES else (1, None)
    labels = {"fontSize": lit(font), "color": value_color or color(TEAL),
              "fontFamily": lit("Segoe UI Semibold"), "labelDisplayUnits": lit(units)}
    if precision is not None:
        labels["labelPrecision"] = lit(precision)
    return {"visualType": "card",
            "query": {"queryState": {"Values": {"projections": [projection(field)]}}},
            "objects": {"labels": [{"properties": labels}],
                        "categoryLabels": [{"properties": {"show": lit(False)}}]},
            "visualContainerObjects": container(label, f"KPI card: {label}"),
            "drillFilterOtherVisuals": True}


def measure_at_least(name: str, measure_name: str, value: int) -> dict:
    """Visual-level filter: keep only rows where a Sales measure is at least `value`."""
    return {"name": name, "field": measure(measure_name), "type": "Advanced",
            "filter": {"Version": 2, "From": [{"Name": "s", "Entity": "Sales", "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {
                           "ComparisonKind": 2,  # greater than or equal
                           "Left": {"Measure": {"Expression": {"SourceRef": {"Source": "s"}},
                                                "Property": measure_name}},
                           "Right": {"Literal": {"Value": f"{value}L"}}}}}]}}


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
            "visualContainerObjects": container("Quarter", "Choose the quarter; it is compared with the quarter before"),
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


def text_card(field: dict, label: str) -> dict:
    """Card for a sentence: small, wrapped, ink coloured."""
    v = card(field, label, font=12, value_color=color(INK))
    v["objects"]["labels"][0]["properties"]["fontFamily"] = lit("Segoe UI")
    v["objects"]["wordWrap"] = [{"properties": {"show": lit(True)}}]
    return v


def sort(field: dict, descending: bool) -> dict:
    return {"sort": [{"field": field, "direction": "Descending" if descending else "Ascending"}],
            "isDefaultSort": False}


def chart(kind, category, values, title, *, line=None, tooltips=None, sort_by=None, descending=True,
          subtitle=None, bar_color: dict | None = None, second_color: str | None = None,
          thousands: bool = False, alt: str | None = None) -> dict:
    state = {"Category": {"projections": [projection(category)]},
             "Y": {"projections": [projection(v) for v in values]}}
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
                      for v, c in zip(values, (TEAL, second_color), strict=True)]
    if line:  # rolling average / comparison series in amber
        data_point += [{"properties": {"fill": color(AMBER)}, "selector": {"metadata": ref(f)}} for f in line]
    labels = {"show": lit(not line), "color": color(SLATE), "fontSize": lit(9)}
    if kind in ("clusteredBarChart", "clusteredColumnChart"):
        labels["labelPosition"] = lit("OutsideEnd")  # never draw a label inside a bar
    objects = {"dataPoint": data_point, "labels": [{"properties": labels}],
               "categoryAxis": [{"properties": {"showAxisTitle": lit(False), "maxMarginFactor": lit(40)}}],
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
    return {"visualType": kind, "query": query, "objects": objects,
            "visualContainerObjects": container(title, alt or title, subtitle),
            "drillFilterOtherVisuals": True}


def cell_selector(target: str) -> dict:
    """Per-cell conditional formatting needs a data scope as well as the column."""
    return {**ALL_POINTS, "metadata": target}


def table(fields, title, *, sort_by=None, descending=True, gradients=(), back_colors=None, font_colors=None,
          totals: bool = True, alt: str | None = None, headers: dict | None = None) -> dict:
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
    if not totals:
        objects["total"] = [{"properties": {"totals": lit(False)}}]
    return {"visualType": "tableEx", "query": query, "objects": objects,
            "visualContainerObjects": container(title, alt or title), "drillFilterOtherVisuals": True}


def navigator() -> dict:
    """Page navigator buttons (design guide, step 4)."""
    return {"visualType": "pageNavigator",
            "objects": {
                "fill": [{"properties": {"fillColor": color(WHITE), "show": lit(True)},
                          "selector": {"id": "default"}},
                         {"properties": {"fillColor": color(TEAL)}, "selector": {"id": "selected"}}],
                "text": [{"properties": {"fontColor": color(SLATE), "fontSize": lit(8)},
                          "selector": {"id": "default"}},
                         {"properties": {"fontColor": color(WHITE)}, "selector": {"id": "selected"}}],
                "outline": [{"properties": {"show": lit(True), "lineColor": color(BORDER),
                                            "roundEdge": lit(6)}, "selector": {"id": "default"}}],
                "pages": [{"properties": {"showHiddenPages": lit(False)}}],
            },
            "visualContainerObjects": container(None, "Page navigation buttons", background=None, border=False)}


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


def kpi_row(page: Page, prefix: str, items, y: int, h: int = 95, font: int = 24, filters=None, left: int = 20):
    width = (1260 - left - 15 * (len(items) - 1)) // len(items)
    for i, item in enumerate(items):
        m, label = item[0], item[1]
        colour = item[2] if len(item) > 2 else None
        field = m if isinstance(m, dict) else measure(m)
        page.add(f"{prefix}_{i}", left + i * (width + 15), y, width, h,
                 card(field, label, font=font, value_color=color_from(colour) if colour else None),
                 filters=filters)


def add_header(page: Page, title: str, subtitle: str, nav: bool = True, height: int = 70):
    page.add("heading", 20, 5, 520 if nav else 1115, height, heading(title, subtitle))
    if nav:  # 7 buttons x ~100 px: long page names wrap onto a second line at 8 pt
        page.add("navigation", 555, 12, 705, 60, navigator())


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
    add_header(p, "Executive Overview",
               "Merchandise sales of 2,469 loyalty-panel households, 2017 (fuel and gift cards excluded). "
               "KPI cards show Q4 2017; the trend shows the full year.")
    kpi_row(p, "kpi", [("Net Sales", "Net sales (Q4)"), ("Baskets", "Transactions (Q4)"),
                       ("Avg Basket Value", "Avg basket value (Q4)"), ("Households", "Households (Q4)"),
                       ("Discount Rate %", "Discount rate (Q4)")], 80, filters=[q4()])
    kpi_row(p, "delta", [("Net Sales QoQ %", "Sales vs Q3", measure("Color Sales QoQ")),
                         ("Baskets QoQ %", "Transactions vs Q3", measure("Color Baskets QoQ")),
                         ("Avg Basket QoQ %", "Basket value vs Q3", measure("Color Basket Value QoQ")),
                         ("Discount Rate Change pts", "Discount rate vs Q3", measure("Color Discount Change"))],
            185, h=75, font=16, filters=[q4()])
    p.add("weekly", 20, 275, 820, 425, chart(
        "lineClusteredColumnComboChart", column("Date", "retail_week"), [measure("Net Sales")],
        "Weekly net sales and 4-week rolling average (2017)", line=[measure("Rolling 4-Week Sales")],
        tooltips=[measure("Baskets"), measure("Avg Basket Value"), measure("WoW Growth %")],
        sort_by=column("Date", "retail_week"), descending=False,
        alt="Combo chart of weekly net sales (teal columns) with a 4-week rolling average (amber line) for 2017."))
    p.add("quarters", 855, 275, 405, 425, table(
        [column("Date", "quarter_name"), measure("Net Sales"), measure("Net Sales QoQ %"),
         measure("Baskets"), measure("Avg Basket Value")],
        "Quarter detail", sort_by=column("Date", "quarter_name"), descending=False,
        gradients=[measure("Net Sales")], totals=False,
        alt="Table of net sales, growth, transactions and basket value by quarter."))
    cards = [f"kpi_{i}" for i in range(5)] + [f"delta_{i}" for i in range(4)]
    p.no_filter("weekly", cards)  # clicking a week must not blank the Q4 cards
    p.no_filter("quarters", cards)
    pages.append(p)

    # 2. Revenue Drivers ----------------------------------------------------------
    p = Page("revenue_drivers", "2. Revenue Drivers")
    add_header(p, "Revenue Drivers",
               "Why sales changed from the quarter before: more trips, or more spent per trip? "
               "The two effects add up to the change exactly.", height=74)
    p.add("quarter", 20, 80, 190, 95, quarter_slicer(), filters=[comparable_quarters()])
    kpi_row(p, "kpi", [("Bridge Sales Change", "Sales change", measure("Color Sales QoQ")),
                       ("Bridge Trips Effect", "From number of trips", measure("Color Baskets QoQ")),
                       ("Bridge Basket Value Effect", "From spend per trip", measure("Color Basket Value QoQ")),
                       ("Baskets QoQ %", "Trips, %", measure("Color Baskets QoQ")),
                       ("Avg Basket QoQ %", "Spend per trip, %", measure("Color Basket Value QoQ"))],
            80, font=18, left=225)
    p.add("departments", 20, 190, 560, 265, chart(
        "clusteredBarChart", column("Product", "department"), [measure("Bridge Sales Change")],
        "Sales change by department", subtitle="Right-click a bar > Drill through > Department Detail",
        tooltips=[measure("Net Sales"), measure("Bridge Trips Effect"), measure("Bridge Basket Value Effect")],
        sort_by=measure("Bridge Sales Change"), thousands=True, bar_color=color_from(measure("Color Bridge Change")),
        alt="Bar chart of the change in net sales by department, largest rise first; falls in amber."))
    p.add("bridge", 595, 190, 665, 265, table(
        [column("Product", "department"), measure("Net Sales"), measure("Bridge Sales Change"),
         measure("Bridge Trips Effect"), measure("Bridge Basket Value Effect")],
        "The same change split into trips and basket value (trips are store-wide)",
        sort_by=measure("Bridge Sales Change"),
        alt="Table of net sales, sales change, trips effect and basket value effect by department, with totals."))
    p.add("by_quarter", 20, 470, 560, 230, chart(
        "clusteredColumnChart", column("Date", "quarter_name"),
        [measure("Bridge Trips Effect"), measure("Bridge Basket Value Effect")],
        "Trips and basket value effect, every quarter", tooltips=[measure("Bridge Sales Change"), measure("Net Sales")],
        sort_by=column("Date", "quarter_name"), descending=False, second_color=AMBER, thousands=True,
        alt="Column chart of the trips effect (teal) and basket value effect (amber) for each quarter of 2017."),
        filters=[comparable_quarters()])
    p.add("segments", 595, 470, 665, 230, chart(
        "clusteredBarChart", column("RFM Migration", "to_segment"),
        [measure("Migrating Households", "RFM Migration")],
        "Households by RFM segment at the quarter's last month-end",
        subtitle="Right-click a segment > Drill through > Segment Movement (3-month RFM window)",
        tooltips=[measure("Moved In %", "RFM Migration")],
        sort_by=column("RFM Migration", "to_segment"), descending=False,
        alt="Bar chart of households in each RFM segment at the end of the chosen quarter."))
    p.no_filter("quarter", ["by_quarter"])
    # The effects count store-wide trips; Trips, % would count only the clicked department's.
    for source in ("departments", "bridge"):
        p.no_filter(source, [f"kpi_{i}" for i in range(5)])
    pages.append(p)

    # 3. Customer Analytics -------------------------------------------------------
    p = Page("customer_analytics", "3. Customer Analytics")
    add_header(p, "Customer Analytics",
               "RFM segments use recency, frequency and spend quintiles (snapshot 2018-01-01). "
               "Demographics exist for 801 of 2,469 households.")
    kpi_row(p, "kpi", [("Households", "Shopping households"),
                       ("Repeat Household Rate %", "Households with 2+ trips"),
                       ("Baskets per Household", "Trips per household"),
                       ("Top 10% Household Share", "Sales from top 10% of households")], 80)
    p.add("rfm_bar", 20, 190, 620, 270, chart(
        "clusteredBarChart", column("Household", "rfm_segment"), [measure("Segment Sales Share %")],
        "Share of sales by RFM segment",
        subtitle="Champions (teal) and At risk (amber) highlighted",
        tooltips=[measure("Households"), measure("Sales per Household"), measure("Baskets per Household")],
        sort_by=column("Household", "rfm_segment"), descending=False, bar_color=color_from(measure("Color RFM Segment")),
        alt="Bar chart of share of sales by RFM segment; Champions hold the largest share."))
    p.add("rfm_table", 655, 190, 605, 270, table(
        [column("Household", "rfm_segment"), measure("Households"), measure("Sales per Household"),
         measure("Baskets per Household"), measure("Segment Sales Share %")],
        "RFM segment detail", sort_by=column("Household", "rfm_segment"), descending=False,
        gradients=[measure("Segment Sales Share %")]))
    p.add("income", 20, 475, 620, 225, chart(
        "clusteredColumnChart", column("Household", "income_band"), [measure("Sales per Household")],
        "Annual sales per household by income band (surveyed households)",
        tooltips=[measure("Households"), measure("Private Label Share %")],
        sort_by=measure("Sales per Household")), filters=[surveyed()])
    p.add("composition", 655, 475, 605, 225, chart(
        "clusteredBarChart", column("Household", "household_comp"), [measure("Sales per Household")],
        "Annual sales per household by composition (surveyed households)",
        tooltips=[measure("Households"), measure("Avg Basket Value")],
        sort_by=measure("Sales per Household")), filters=[surveyed()])
    pages.append(p)

    # 4. Product Analytics ------------------------------------------------------
    p = Page("product_analytics", "4. Product Analytics")
    add_header(p, "Product Analytics",
               "Right-click a department > Drill through > Department Detail. The source has no product "
               "names; product_type is the most specific label.")
    p.add("departments", 20, 80, 500, 340, chart(
        "clusteredBarChart", column("Product", "department"), [measure("Net Sales")],
        "Net sales by department", subtitle="Right-click a bar to drill through",
        tooltips=[measure("Category Sales Share %"), measure("Product Penetration %"),
                  measure("Private Label Share %"), measure("Discount Rate %")],
        sort_by=measure("Net Sales")))
    p.add("categories", 535, 80, 725, 340, table(
        [column("Product", "product_category"), column("Product", "department"), measure("Net Sales"),
         measure("Category Sales Share %"), measure("Product Penetration %"),
         measure("Private Label Share %")],
        "Top categories: contribution and reach", sort_by=measure("Net Sales"),
        gradients=[measure("Net Sales"), measure("Product Penetration %")]))
    p.add("affinity", 20, 435, 760, 265, table(
        [column("Basket Affinity", "category_a"), column("Basket Affinity", "category_b"),
         measure("Affinity Lift", "Basket Affinity"), column("Basket Affinity", "baskets_together"),
         column("Basket Affinity", "support_pct")],
        "Categories bought together (lift > 1 = more often than chance)",
        sort_by=measure("Affinity Lift", "Basket Affinity"), totals=False,
        gradients=[measure("Affinity Lift", "Basket Affinity")]))
    p.add("types", 795, 435, 465, 265, table(
        [column("Product", "product_type"), measure("Net Sales"), measure("Households")],
        "Top product types", sort_by=measure("Net Sales"), gradients=[measure("Net Sales")]))
    pages.append(p)

    # 5. Store Performance ----------------------------------------------------------
    p = Page("store_performance", "5. Store Performance")
    add_header(p, "Store Performance",
               "Sales are to panel households only, so they don't show a store's true size. The chart and table compare "
               "stores where 30+ panel households shopped in the quarter.", height=74)
    p.add("quarter", 20, 80, 190, 95, quarter_slicer(), filters=[comparable_quarters()])
    kpi_row(p, "kpi", [("Net Sales", "Net sales"), ("Stores with Sales", "Stores with sales"),
                       ("Stores with 30+ Households", "With 30+ households"),
                       ("Sales in Stores with 30+ Households %", "Their share of sales"),
                       ("Avg Basket Value", "Avg basket value")], 80, left=225)
    enough = measure_at_least("EnoughHouseholds", "Households", 30)
    p.add("scatter", 20, 190, 560, 265, scatter(
        column("Store", "store_name"), measure("Households"), measure("Avg Basket Value"), measure("Net Sales"),
        "Reach and basket value by store", subtitle="Bubble size: net sales. Click a store to filter the page.",
        tooltips=[measure("Net Sales QoQ %"), measure("Baskets per Household")],
        x_title="Panel households", y_title="Avg basket value",
        alt="Scatter chart of stores: panel households across, average basket value up, bubble size net sales."),
        filters=[enough])
    p.add("stores", 595, 190, 665, 265, table(
        [column("Store", "store_name"), measure("Net Sales"), measure("Store Sales Share %"),
         measure("Net Sales QoQ %"), measure("Households"), measure("Baskets per Household"),
         measure("Avg Basket Value")],
        "Stores with 30+ panel households, by net sales", sort_by=measure("Net Sales"),
        headers={"Store Sales Share %": "Share", "Net Sales QoQ %": "vs prior qtr",
                 "Baskets per Household": "Trips/hh", "Avg Basket Value": "Avg basket"},
        gradients=[measure("Net Sales")], font_colors={"Sales.Net Sales QoQ %": measure("Color Sales QoQ")},
        alt="Table of stores by net sales, with share, growth, households, trips per household and basket value."),
        filters=[enough])
    p.add("departments", 20, 470, 560, 230, chart(
        "clusteredBarChart", column("Product", "department"), [measure("Net Sales")],
        "Net sales by department (all stores, or the store chosen)",
        tooltips=[measure("Net Sales QoQ %"), measure("Private Label Share %"), measure("Discount Rate %")],
        sort_by=measure("Net Sales"), thousands=True))
    p.add("by_month", 595, 470, 665, 230, chart(
        "clusteredColumnChart", column("Date", "month_name"), [measure("Net Sales")],
        "Net sales by month, full year (all stores, or the store chosen)",
        tooltips=[measure("Baskets"), measure("Households"), measure("Net Sales MoM %")],
        sort_by=column("Date", "month_name"), descending=False, thousands=True))
    p.no_filter("quarter", ["by_month"])
    pages.append(p)

    # 6. Promotion Effectiveness ------------------------------------------------
    p = Page("promotion_effectiveness", "6. Promotion Effectiveness")
    add_header(p, "Promotion Effectiveness", PROMO_SUBTITLE)
    kpi_row(p, "kpi", [("Promo Sales Share %", "Sales sold on loyalty discount"),
                       ("Discount Rate %", "Retailer discount rate"),
                       ("Habitual Redemption %", HABITUAL_LABEL),
                       ("Scored Redemptions", "Coupon redemptions scored")], 80)
    p.add("deal", 20, 190, 410, 235, chart(
        "clusteredBarChart", column("Household", "deal_segment"), [measure("Segment Sales Share %")],
        "Share of sales by deal dependence",
        tooltips=[measure("Households"), measure("Sales per Household")],
        sort_by=column("Household", "deal_segment"), descending=False))
    p.add("habitual", 445, 190, 400, 235, chart(
        "clusteredColumnChart", column("Coupon Redemptions", "campaign_type"),
        [measure("Habitual Redemption %")], HABITUAL_CHART_TITLE,
        tooltips=[measure("Scored Redemptions"), measure("Habitual Redemptions")],
        sort_by=column("Coupon Redemptions", "campaign_type"), descending=False))
    p.add("lift", 860, 190, 400, 235, chart(
        "clusteredColumnChart", column("Promotion Lift", "promotion"),
        [measure("Promotion Lift %", "Promotion Lift")],
        PROMO_CHART_TITLE, subtitle=lift_subtitle(),
        tooltips=[measure("Lift CI Low %", "Promotion Lift"), measure("Lift CI High %", "Promotion Lift")],
        sort_by=measure("Promotion Lift %", "Promotion Lift")))
    p.add("tests", 20, 440, 1240, 237, table(
        [column("Campaign Tests", "campaign_type"), column("Campaign Tests", "test"),
         column("Campaign Tests", "effect_per_household_week"), column("Campaign Tests", "ci_low"),
         column("Campaign Tests", "ci_high"), column("Campaign Tests", "p_value"),
         column("Campaign Tests", "significant")],
        TESTS_TITLE,
        sort_by=column("Campaign Tests", "campaign_type"), descending=False, totals=False,
        back_colors={"Campaign Tests.significant": measure("Color Placebo Highlight", "Campaign Tests")},
        font_colors={"Campaign Tests.effect_per_household_week": measure("Color Effect", "Campaign Tests")}))
    p.add("caption", 20, 682, 1240, 24, textbox([[run(TESTS_CAPTION, "9pt", colour=SLATE)]],
        alt="Caption explaining the placebo test"))
    pages.append(p)

    # 7. Business Recommendations -----------------------------------------------
    p = Page("recommendations", "7. Business Recommendations")
    add_header(p, "Business Recommendations",
               "Evidence, action, caveat and confidence per finding. No savings or ROI are claimed.")
    findings = json.loads(FINDINGS_PATH.read_text(encoding="utf-8")) if FINDINGS_PATH.exists() else []
    # (x, y, height): row 2 holds the longest findings, so it gets the most height
    positions = [(20, 76, 198), (650, 76, 198), (20, 282, 226), (650, 282, 226), (20, 516, 186)]
    for i, (f, (x, y, h)) in enumerate(zip(findings, positions, strict=False)):
        conf = f["confidence"].split(":")[0]
        accent = TEAL if conf.startswith("High") else (AMBER if conf.startswith("Moderate") else MUTED)
        p.add(f"accent_{i}", x, y, 5, h, textbox([[run(" ", "6pt")]], alt=f"{conf} confidence marker",
                                                     background=accent))
        text = card_text(f)
        p.add(f"finding_{i}", x + 8, y, 602, h, textbox([
            [run(f"{i + 1}. {f['title']}", "12pt", bold=True, colour=TEAL)],
            [run(text["evidence"], "8.5pt")],
            [run("Action: ", "8.5pt", bold=True), run(text["recommendation"], "8.5pt")],
            [run("Caveat: ", "8.5pt", bold=True), run(text["caveat"], "8.5pt", colour=SLATE)],
            [run("Confidence: ", "8.5pt", bold=True), run(conf, "8.5pt", colour=SLATE)],
        ], alt=f"Finding {i + 1}: {f['title']}", card=True))
    p.add("accent_limits", 650, 516, 5, 186, textbox([[run(" ", "6pt")]], alt="Limitations marker",
                                                      background=SLATE))
    p.add("limitations", 658, 516, 602, 186, textbox([
        [run("Limitations", "12pt", bold=True, colour=TEAL)],
        [run("- A loyalty panel of 2,469 households, not total store sales.", "9pt")],
        [run("- One year (2017). No cost or margin data, so no profitability analysis.", "9pt")],
        [run(LIMITATION_RANDOMISED, "9pt")],
        [run("- Demographics cover 32% of households.", "9pt")],
        [run("Confidence bar: teal = high, amber = moderate, grey = cannot conclude.", "9pt", colour=SLATE)],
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
    add_header(p, "Department Detail", DEPARTMENT_SUBTITLE,
               nav=False, height=60)
    p.add("back", 1150, 15, 110, 36, back_button())
    kpi_row(p, "kpi", [("Net Sales", "Net sales"), ("Category Sales Share %", "Share of all sales"),
                       ("Product Penetration %", "Households buying"),
                       ("Private Label Share %", "Own-brand share"), ("Discount Rate %", "Discount rate")], 70)
    p.add("trend", 20, 180, 620, 520, chart(
        "lineChart", column("Date", "retail_week"), [measure("Net Sales")], "Weekly net sales",
        tooltips=[measure("Baskets"), measure("Households")],
        sort_by=column("Date", "retail_week"), descending=False))
    p.add("cats", 655, 180, 605, 520, table(
        [column("Product", "product_category"), measure("Net Sales"), measure("Product Penetration %"),
         measure("Private Label Share %"), measure("Discount Rate %")],
        "Categories in this department", sort_by=measure("Net Sales"), gradients=[measure("Net Sales")]))
    pages.append(p)

    # 9. Segment Movement (drill-through target) -----------------------------------
    drill_filter = {"name": "DrillSegment", "field": column("RFM Migration", "to_segment"), "type": "Categorical",
                    "howCreated": "Drillthrough"}
    p = Page("segment_movement", "Segment Movement", filters=[drill_filter], hidden=True, binding={
        "name": "SegmentDrillthrough", "type": "Drillthrough",
        "parameters": [{"name": "SegmentParam", "boundFilter": "DrillSegment",
                        "fieldExpr": column("RFM Migration", "to_segment")}]})
    add_header(p, "Segment Movement",
               "Where the households in this segment were a month earlier. Monthly segments use a 3-month window, so "
               "counts differ from the full-year segments on Customer Analytics.", nav=False, height=60)
    p.add("back", 1150, 15, 110, 36, back_button())
    kpi_row(p, "kpi", [(first_value("RFM Migration", "to_segment"), "Segment at month-end"),
                       (measure("Migrating Households", "RFM Migration"), "Households"),
                       (measure("Moved In %", "RFM Migration"), "Moved in during the month")], 70)
    p.add("origin", 20, 180, 740, 520, chart(
        "clusteredBarChart", column("RFM Migration", "from_segment"),
        [measure("Migrating Households", "RFM Migration")], "Segment a month earlier",
        subtitle="The same segment means the household stayed",
        tooltips=[measure("Prior Segment Share %", "RFM Migration")],
        sort_by=measure("Migrating Households", "RFM Migration"),
        alt="Bar chart of the segment these households were in a month earlier."))
    p.add("origin_table", 775, 180, 485, 290, table(
        [column("RFM Migration", "from_segment"), measure("Migrating Households", "RFM Migration"),
         measure("Prior Segment Share %", "RFM Migration")],
        "The same, as shares", sort_by=measure("Migrating Households", "RFM Migration"),
        gradients=[measure("Prior Segment Share %", "RFM Migration")]))
    p.add("months", 775, 485, 485, 215, table(
        [column("Date", "month_name"), measure("Migrating Households", "RFM Migration"),
         measure("Moved In %", "RFM Migration")],
        "Month by month in the period chosen", sort_by=column("Date", "month_name"), descending=False,
        totals=False))
    pages.append(p)

    # 10. Campaign Type Detail (drill-through target) --------------------------------
    # The tests table has one row per type and test, so the clicked row would also filter
    # to its test and hide the placebo: this page takes the campaign type only.
    drill_filter = {"name": "DrillCampaignType", "field": column("Campaign Tests", "campaign_type"),
                    "type": "Categorical", "howCreated": "Drillthrough"}
    p = Page("campaign_type_detail", "Campaign Type Detail", filters=[drill_filter], hidden=True, binding={
        "name": "CampaignTypeDrillthrough", "type": "Drillthrough", "acceptsFilterContext": "None",
        "parameters": [{"name": "CampaignTypeParam", "boundFilter": "DrillCampaignType",
                        "fieldExpr": column("Campaign Tests", "campaign_type")}]})
    add_header(p, "Campaign Type Detail",
               "The launch effect beside its placebo test. National estimate: the same whichever stores a user may see.",
               nav=False, height=60)
    p.add("back", 1150, 15, 110, 36, back_button())
    ct = "Campaign Tests"
    kpi_row(p, "kpi", [(first_value(ct, "campaign_type"), "Campaign type"),
                       (measure("Launch Effect", ct), "Launch effect ($/household/week)"),
                       (measure("Placebo Effect", ct), "Placebo effect ($/household/week)"),
                       (measure("Placebo Check", ct), "Placebo check")], 70)
    p.add("reading", 20, 180, 1240, 80, text_card(measure("Campaign Reading", ct), "How to read it"))
    p.add("effects", 20, 275, 480, 425, chart(
        "clusteredColumnChart", column(ct, "test"), [measure("Campaign Effect", ct)],
        "Effect per household per week", subtitle="Grey: the placebo (amber) failed, so don't read the launch effect as real",
        tooltips=[column(ct, "ci_low"), column(ct, "ci_high"), column(ct, "p_value")],
        sort_by=column(ct, "test"), descending=False, bar_color=color_from(measure("Color Campaign Test", ct))))
    p.add("tests", 515, 275, 745, 230, table(
        [column(ct, "test"), column(ct, "effect_per_household_week"), column(ct, "ci_low"), column(ct, "ci_high"),
         column(ct, "p_value"), column(ct, "significant")],
        "Both tests, with 95% intervals", sort_by=column(ct, "test"), descending=False, totals=False,
        back_colors={"Campaign Tests.significant": measure("Color Placebo Highlight", ct)}))
    p.add("method", 515, 520, 745, 180, textbox([
        [run("What the placebo test does", "12pt", bold=True, colour=TEAL)],
        [run("It pretends the campaign started earlier, in weeks when nothing had been sent, and measures the "
             "effect again. The right answer is zero.", "10pt")],
        [run("If it is not zero, targeted and other households were already moving apart, so the launch effect "
             "mixes the campaign with that earlier difference.", "10pt")],
        [run("Method and event study: docs/methodology.md, docs/experiment_design.md.", "9pt", colour=SLATE)],
    ], alt="Explanation of the placebo test", card=True))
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

    def heading_edit(v):
        _runs(v)[1][0]["value"] = PROMO_SUBTITLE
        _set_alt(v, f"Page title: Promotion Effectiveness. {PROMO_SUBTITLE}")
    edits["promotion_effectiveness/heading"] = heading_edit

    def lift_edit(v):
        _set_container_text(v, "title", PROMO_CHART_TITLE)
        _set_container_text(v, "subTitle", lift_subtitle())
        _set_alt(v, PROMO_CHART_TITLE)
        _set_display_names(v)
    edits["promotion_effectiveness/lift"] = lift_edit

    def habitual_edit(v):
        _set_container_text(v, "title", HABITUAL_CHART_TITLE)
        _set_alt(v, HABITUAL_CHART_TITLE)
        _set_display_names(v)
    edits["promotion_effectiveness/habitual"] = habitual_edit

    def kpi_edit(v):
        _set_container_text(v, "title", HABITUAL_LABEL)
        _set_alt(v, f"KPI card: {HABITUAL_LABEL}")
    edits["promotion_effectiveness/kpi_2"] = kpi_edit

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
        _runs(v)[0][0]["value"] = TESTS_CAPTION
    edits["promotion_effectiveness/caption"] = caption_edit

    def department_edit(v):
        _runs(v)[1][0]["value"] = DEPARTMENT_SUBTITLE
        _set_alt(v, f"Page title: Department Detail. {DEPARTMENT_SUBTITLE}")
    edits["department_detail/heading"] = department_edit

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
