# Power BI design guide: Grocery Retail Analytics

How `powerbi/Retail_Analytics.pbip` is designed, page by page, and how to change it safely.
To learn how to *read* the report, see [`report_guide.md`](report_guide.md).

The pages are code: [`powerbi/tools/build_report.py`](../powerbi/tools/build_report.py) writes every visual,
and [`powerbi/theme/grocery_retail_theme.json`](../powerbi/theme/grocery_retail_theme.json) holds the shared
colours and fonts. Exact positions live in the generator, not here.

## Contents

- [Design principles](#1-design-principles)
- [Colour](#2-colour)
- [Type and layout](#3-type-and-layout)
- [Shared parts](#4-shared-parts)
- [Pages](#5-pages)
- [Interactions](#6-interactions)
- [Change the report](#7-change-the-report)
- [Checklist](#8-checklist)

---

## 1. Design principles

| Principle | What it means here |
|---|---|
| **A question, then its answer** | Each page title is a business question. The green line under it is the answer, with numbers. |
| **The answer follows the filters** | Headlines are DAX measures (display folder *Narrative*), not typed text. Choose Q2 and the sentence changes. |
| **Never a number without context** | Page 1's cards show the value, the change from the prior quarter and the year's trend. |
| **Honest by design** | Promotions are "associated with" sales. Campaign effects sit beside the placebo test they fail. Estimates have 95% intervals. |
| **Numbers you can defend** | Reconciled values are compared with SQL in [`reconciliation.md`](../reports/reconciliation.md). A test rebuilds the headlines from them. |
| **Less ink** | No borders, gradients or 3D. Soft shadows separate the cards. |

## 2. Colour

| Role | Hex | Used for |
|---|---|---|
| Teal | `#0F766E` | The measure; a rise |
| Amber | `#D97706` | A comparison, a fall, or caution (rolling average, placebo, at-risk) |
| Navy | `#0B1F2E` | The menu, and quarter totals in the waterfall |
| Grey | `#CBD5E1`, `#94A3B8` | Context: share of households, other segments, an effect that can't be read |
| Ink / slate | `#0F172A`, `#475569` | Text |
| Canvas / card | `#EEF2F6`, `#FFFFFF` | Page and card backgrounds |
| Good / bad | `#15803D`, `#B91C1C` | Only changes against the prior quarter |

- **The discount rate is reversed:** a lower rate is green, because less margin is given away.
- **Colour is never the only signal.** Changes carry a + or − sign, and series have a legend or a label.
- Teal and amber stay clearly apart for colour-blind readers (palette validator, worst case ΔE 14). The same tool rates the teal
  as slightly muted; it is kept because it is the project's colour.

## 3. Type and layout

Font: Segoe UI, with Semibold for emphasis. Page question 20 pt bold, headline 12 pt, card value 20 pt,
chart title 12 pt, notes 9 pt. Recommendation cards use 8.5 pt so the full caveat fits.

```text
 0      176  194                                                    1264
 ┌───────┬──────────────────────────────────────────────────────────┐
 │ Name  │ Page question                                 [Quarter]  │  12
 │       │ The answer, written from the filtered numbers            │  48
 │ Page  │ ┌ card ┐ ┌ card ┐ ┌ card ┐ ┌ card ┐ ┌ card ┐             │  88
 │ menu  │ ┌ main chart ───────────┐ ┌ second chart or table ─────┐ │ 186
 │       │ └───────────────────────┘ └────────────────────────────┘ │
 │ Data  │ ┌ detail ───────────────┐ ┌ detail ────────────────────┐ │
 │ scope │ └───────────────────────┘ └────────────────────────────┘ │ 704
 └───────┴──────────────────────────────────────────────────────────┘
```

Canvas 1280 x 720. The menu is 176 px wide and the gap between cards is 14 px.

## 4. Shared parts

| Part | How it works |
|---|---|
| **Page menu** | A vertical page navigator on the navy rail. It lists the visible pages by itself. |
| **Headline** | A card with one `Headline ...` measure. |
| **Card strip** | One "new card" visual holds all the page's KPIs, so five cards cost one visual, not five. |
| **Mini trend** | An SVG image drawn by a `Spark ...` measure: 12 months in grey, the chosen quarter in teal. |
| **Tables** | Money in $K, data bars on the main column, fixed column widths so nothing is cut off sideways. |
| **Interval bars** | Error bars from the low and high 95% measures. |

## 5. Pages

### Page 1: Executive Overview

*How is the business doing?*

- **Cards:** net sales, trips, spend per trip, households, discount rate, each with its change and mini trend.
- **Weekly trend:** five buttons change the metric (the `Metric` field parameter). The amber 4-week average is the
  `Time Comparison` calculation group, so one line works for every metric. Full weeks only.
- **What moved sales?** Departments whose change is at least 0.18% of the quarter's sales ($2,000 for all stores), so the chart also works for one store. **Who buys?** Sales share by RFM segment.

![Executive Overview](images/powerbi_1_executive_overview.png)

### Page 2: Revenue Drivers

*Why did sales change?*

- **Cards:** the change, split into trips and spend per trip.
- **Departments** whose change is at least 0.13% of the quarter's sales, and a **waterfall** of the year with the three departments that moved
  each quarter most. The waterfall's axis doesn't start at zero, and says so; two measures set it from the data.
- **Table:** every department with the same split. **Segments:** households at quarter end.

![Revenue Drivers](images/powerbi_2_revenue_drivers.png)

### Page 3: Customer Analytics

*Which customers matter most?*

- **Share of households beside share of sales** shows how much each segment is worth.
- **Segment table:** sales and trips per household, spend per trip, discount rate.
- **Income and household type:** only the 801 surveyed households, and the subtitle says it covers surveyed households only.

![Customer Analytics](images/powerbi_3_customer_analytics.png)

### Page 4: Product Analytics

*What sells, and what sells together?*

- **Reach chart:** share of households buying against sales, for categories over $5,000. Bigger dots have a higher own-brand share.
- **Affinity table:** "times chance" is lift in plain words.

![Product Analytics](images/powerbi_4_product_analytics.png)

### Page 5: Store Performance

*Which stores do these households use?*

- The chart and table compare only stores with **30 or more** panel households in the quarter, so one household can't
  decide a store's growth. The cards count every store.
- Click a store to filter departments and months.

![Store Performance](images/powerbi_5_store_performance.png)

### Page 6: Promotion Effectiveness

*Do promotions and campaigns work?*

- **Promoted against unpromoted weeks,** with 95% intervals (products resampled).
- **Did spending already differ before launch?** The launch effect in grey beside the placebo in amber. All three placebos
  are clearly below zero, so the launch effects can't be read as campaign effects.
- The table below has the exact values. The estimates are national, and the page says so.

![Promotion Effectiveness](images/powerbi_6_promotion_effectiveness.png)

### Page 7: Business Recommendations

*What should we do next?*

Five findings from `reports/findings.json`, each with evidence, action, caveat and confidence, and the limitations.
The side bar shows confidence: teal is high, amber moderate, grey cannot conclude.

![Business Recommendations](images/powerbi_7_business_recommendations.png)

### Hidden pages

| Page | Opened by | Shows |
|---|---|---|
| Department Detail | Right-click a department on page 2 or 4 | Weekly sales and categories; keeps your filters |
| Segment Movement | Right-click a segment on page 2 | Where its households were a month earlier; keeps the quarter |
| Campaign Type Detail | Right-click a campaign row on page 6 | Launch effect beside its placebo. Takes **only** the campaign type, or the click would hide the placebo |
| Department tooltip | Hover over a department bar on page 2 or 4 | Sales, year trend, reach, own-brand share, discount rate |

## 6. Interactions

| Rule | Why |
|---|---|
| Pages 1, 2 and 5 share one Quarter slicer (Q2 to Q4 2017) | One choice follows the reader. Q1 has no prior quarter |
| The slicer leaves the weekly trend, the waterfall, the quarter chart and the month chart alone | They show the whole year |
| Clicking a department leaves page 2's cards and headline alone | The trips effect is store-wide; "Trips" would count only that department |
| The department tooltip has no change against the prior quarter | Page 4 has no quarter, so that number would mean nothing there |

## 7. Change the report

1. Close Power BI Desktop, or save there first.
2. Edit `powerbi/tools/build_report.py`, then rebuild the pages you changed:

   ```bash
   python powerbi/tools/build_report.py --pages executive_overview,revenue_drivers
   ```

   Without options the generator rewrites the **whole** report. `--sync-text` updates only wording that comes from result files.
   `--pages` discards changes made to those pages by hand in Desktop.
3. Open `powerbi/Retail_Analytics.pbip` and look at the page. If there is no data, run `python -m retail.pipeline`,
   set **Transform data > Edit parameters > DataFolder** to your `powerbi\data\` folder, and refresh.
4. If you changed a measure in the Import model:
   - run `python powerbi/tools/make_direct_lake.py` and `python -m retail.docs_gen`
   - run `powerbi/queries/reconciliation.dax` and `headlines.dax`, and store the results with `powerbi/tools/dax_results.py`
   - run `python -m retail.reconcile`
5. Run `pytest -q`.

## 8. Checklist

- [ ] The title is a question and the headline answers it
- [ ] Nothing is cut off, and no table scrolls sideways
- [ ] Every visual has alt text, and every chart a useful tooltip
- [ ] Red and green mean only a change against the prior quarter
- [ ] Intervals shown for estimates; no claim of cause
- [ ] Drill-through, Back, the slicer and the metric buttons work
- [ ] `pytest -q` passes, and the screenshots in `docs/images/` are current
