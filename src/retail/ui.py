"""Look and shared parts of the Streamlit app: colours, shelf tags, headings, charts and tables.

The colours match the Power BI report (docs/powerbi_design_guide.md): teal is the measure, amber is a
comparison, a fall or caution, grey is context. Yellow is kept for the shelf tags.
"""

from __future__ import annotations

from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

TEAL, AMBER, GREY, PALE = "#0F766E", "#D97706", "#94A3B8", "#C9D3DE"
INK, SLATE, NAVY, TICKET, GRID = "#0F172A", "#475569", "#0B1F2E", "#FFD84D", "#E2E8F0"
TEAL_SCALE = [[0, "#EEF7F5"], [1, "#62B3AA"]]  # light enough for dark text in every cell
FONT = "'Sofia Sans', 'Segoe UI', sans-serif"
SIGN = "'Sofia Sans Extra Condensed', 'Arial Narrow', sans-serif"

CSS = f"""<style>
.block-container {{max-width: 1240px; padding: 4.2rem clamp(1rem, 4vw, 3.5rem) 5rem;}}
h1 {{letter-spacing: -0.005em; line-height: 1 !important; padding: 0 0 .35rem !important;}}
h2 {{line-height: 1.1 !important; padding: 2.4rem 0 0 !important;}}
.answer {{font-size: 1.22rem; line-height: 1.45; color: {INK}; max-width: 46rem; margin: 0 0 1rem;}}
.sub {{color: {SLATE}; font-size: 1rem; line-height: 1.45; max-width: 44rem; margin: 0;}}

/* The shelf: price tags in a shelf-edge strip */
.shelf-wrap {{container-type: inline-size; margin: .4rem 0 .2rem;}}
.shelf {{background: {NAVY}; border-radius: 4px; padding: 10px; display: grid; gap: 8px;
  grid-template-columns: repeat(6, minmax(0, 1fr)); box-shadow: inset 0 3px 0 #29465A;}}
.tag {{background: {TICKET}; color: {INK}; border-radius: 2px; padding: 10px 12px 11px; min-width: 0;}}
.tag .name {{font-weight: 600; font-size: .98rem; line-height: 1.2;}}
.tag .price {{font-family: {SIGN}; font-weight: 800; font-size: 3.5rem; line-height: .95; display: flex;
  align-items: flex-start; margin: .3rem 0 .4rem; font-variant-numeric: lining-nums;}}
.tag .price small {{font-size: 1.55rem; line-height: 1.15; font-weight: 800; padding: .16rem .06rem 0;}}
.tag .was {{font-size: .92rem; line-height: 1.3;}}
.tag .move {{background: #fff; border-radius: 2px; padding: 1px 6px; font-weight: 700; display: inline-block;
  margin-bottom: 4px;}}
.good {{color: #15803D;}} .bad {{color: #B91C1C;}} .flat {{color: {SLATE};}}
@container (max-width: 1000px) {{.tag {{padding: 9px 9px 10px;}} .tag .price {{font-size: 2.8rem;}}
  .tag .price small {{font-size: 1.3rem;}} .tag .was {{font-size: .86rem;}}}}
@container (max-width: 780px) {{.shelf {{grid-template-columns: repeat(3, minmax(0, 1fr));}}}}
@container (max-width: 480px) {{.shelf {{grid-template-columns: repeat(2, minmax(0, 1fr));}}}}

.finding {{border-top: 1px solid {GRID}; padding-top: 1rem;}}
.finding b {{display: block; font-size: 1.12rem; line-height: 1.35; font-weight: 650;}}
.finding span {{color: {SLATE}; font-size: .95rem;}}
/* The quarter picker keeps room for all four buttons; the headline beside it gives way. */
@media (min-width: 641px) {{
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-quarter) {{flex-wrap: nowrap;}}
  [data-testid="stColumn"]:has(.st-key-quarter) {{min-width: 210px;}}
  [data-testid="stColumn"]:has(.st-key-moved) {{min-width: 270px;}}  /* narrower: the chart goes below */
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(+ [data-testid="stColumn"] .st-key-quarter) {{min-width: 0;}}
}}
@media (max-width: 640px) {{.finding.action {{border-top: 0; padding-top: 0;}}}}
.scope {{font-size: .95rem; line-height: 1.55; color: #B8C7D3; padding-top: 1rem;}}
.scope a {{color: {TICKET} !important;}}
</style>"""


def style() -> None:
    st.html(CSS)


def md(text: str) -> str:
    """Escape $ so Streamlit does not render currency pairs as LaTeX."""
    return text.replace("$", "\\$")


def heading(question: str, answer: str) -> None:
    """Every page opens with a question and its answer."""
    st.title(question, anchor=False)
    st.html(f'<p class="answer">{escape(answer)}</p>')


def section(title: str, sub: str = "") -> None:
    st.header(title, anchor=False)
    if sub:
        st.html(f'<p class="sub">{escape(sub)}</p>')


def note(text: str) -> None:
    st.html(f'<p class="sub">{escape(text)}</p>')


def tag(name: str, before: str, price: str, after: str, move: str, tone: str, was: str) -> str:
    """One shelf-edge price tag. `before` and `after` are the small raised parts of the price."""
    spoken = f"{name}: {before}{price}{'.' if before and after.isdigit() else ''}{after}, {move} {was}"
    small = "<small>{}</small>".format
    return (f'<div class="tag" role="group" aria-label="{escape(spoken)}">'
            f'<div class="name">{escape(name)}</div><div class="price">'
            f'{small(escape(before)) if before else ""}{escape(price)}{small(escape(after)) if after else ""}</div>'
            + (f'<div class="move {tone}">{escape(move)}</div>' if move else "")
            + f'<div class="was">{escape(was)}</div></div>')


def shelf(tags: list[str]) -> None:
    st.html(f'<div class="shelf-wrap"><div class="shelf">{"".join(tags)}</div></div>')


def show(fig: go.Figure, height: int = 360, legend: bool = True, top: int = 36, right: int = 16) -> None:
    fig.update_layout(
        height=height, margin=dict(l=8, r=right, t=top if legend else 12, b=8), showlegend=legend,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", bargap=0.28, bargroupgap=0.06,
        font=dict(family=FONT, size=14, color=SLATE), hoverlabel=dict(font=dict(family=FONT, size=14)),
        legend=dict(orientation="h", y=1 + (top - 30) / height, yanchor="bottom", x=0, xanchor="left", title_text="",
                    font=dict(size=14, color=INK)))
    fig.update_xaxes(gridcolor=GRID, zeroline=False, automargin=True, title_font_size=14)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, automargin=True, title_font_size=14, ticks="outside",
                     ticklen=6, tickcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})


def table(df: pd.DataFrame, columns: dict, height: int | str = "auto") -> None:
    """Show the named columns, in this order, with the given heading or column settings."""
    st.dataframe(df[list(columns)], column_config=columns, hide_index=True, width="stretch", height=height)


# Abbreviations in the source's product names.
WORDS = {"frzn": "frozen", "pckgd": "packaged", "refrgratd": "refrigerated", "drnks": "drinks",
         "flvrd": "flavoured", "sherbts": "sherbet", "drsng": "dressing", "sndwch": "sandwich", "sprd": "spread",
         "sald": "salad", "bkd": "baked", "fd": "food", "brkfst": "breakfast", "whlsm": "wholesome"}


def product_name(raw: str) -> str:
    """FRZN MEAT/MEAT DINNERS -> Frozen meat / meat dinners."""
    if raw == "DRUG GM":
        return "Drug and general"
    words = raw.lower().replace("/", " / ").replace("-", " - ").split()
    text = " ".join(WORDS.get(w, w) for w in words).replace(" - ", ", ")
    return text[:1].upper() + text[1:]


def segment_name(raw: str) -> str:
    """'1. Champions' -> 'Champions': the number only sets the order."""
    return raw.split(". ", 1)[-1]
