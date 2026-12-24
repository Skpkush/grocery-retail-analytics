# Report redesign

The owner asked for a more advanced report before the R3-05 timings. All ten pages were rebuilt from
[`build_report.py`](../../powerbi/tools/build_report.py). The design is described in
[`docs/powerbi_design_guide.md`](../../docs/powerbi_design_guide.md).

## What changed

| Before | Now |
|---|---|
| Page names as titles | A question, and a one-sentence answer that DAX writes from the filtered numbers |
| Plain numbers in boxes | Cards with the value, the change from the prior quarter and the year's trend |
| One fixed weekly chart | Five buttons change the metric (field parameter), with a 4-week average (calculation group) |
| Page 1 fixed at Q4 | Page 1 follows the shared Quarter slicer |
| Sales change as bars and a table | Also a waterfall of the year |
| Promotion intervals only as text | 95% interval bars on the promotion and campaign charts |
| Small page buttons at the top | A menu on the left |
| Tables cut off sideways | Fixed widths, money in $K and data bars |
| Default tooltips | A hover page for departments |

## Checks

| Check | Result | Evidence |
|---|---|---|
| Existing numbers | The 161 reconciled values are unchanged | `../../reports/powerbi_dax_results.json` |
| New numeric measures | 9 new values match SQL: **170 of 170** in total | `../../reports/reconciliation.md` |
| Headlines | 14 stored from the live model; 9 are rebuilt by a test from the reconciled values | `../../reports/powerbi_headlines.json`, `../../tests/test_report_pages.py` |
| Mini trends | 15 of 15 (5 measures, 3 quarters) equal the monthly SQL figures and highlight the right months | `mini_trend_check.py`, `mini_trends.dax`, `mini_trends.json` |
| Used by hand | In Power BI Desktop, on 22 Dec 2026: metric buttons, Quarter slicer (Q2 carried from page 1 to pages 2 and 5), page menu, all three drill-throughs, Back, and the hover page on pages 2 and 4 | `../../docs/images/powerbi_*.png` |
| Layout | No visual overlaps another or leaves the page, on all ten pages; every visual has alt text | `../../tests/test_report_pages.py` |
| Claims | No retired wording; results stay "observed associations"; no ROI | `../../tests/test_powerbi_wording.py` |
| Both models | The Direct Lake model was regenerated with the same 85 measures. It has not been opened on Fabric since: R3-06 | `../../tests/test_powerbi_model.py` |

## Problems found and fixed

| Problem | Fix |
|---|---|
| The department hover page showed "+35.5% vs prior quarter" on Product Analytics, which has no quarter | Removed; a test keeps it out |
| Every mini trend had a 13th, blank month that drew a stray line | Blank dates are left out |
| A new chart title, "Already buying it?", repeated a claim retired in Release 1 | Reworded; the wording test caught it |
| Card labels touched the top of the cards on page 1; a hover headline and the deal-segment labels were cut off | Taller cards, a shorter sentence, a wider chart. One long segment name is still shortened; its tooltip has the full name |
| The metric buttons said "Baskets" where the page says "trips" | Renamed in the field parameter |
| A fixed waterfall axis would have been empty for a store manager with lower sales | The axis is set by two measures, from the sales that reader may see |

## Limits

- The bar labels show department names as the source writes them (GROCERY, DRUG GM).
- A drilled-through quarter can begin or end on a part week. The page says so.
- Row-level security (F10) was not rerun. No table, role or relationship changed.
