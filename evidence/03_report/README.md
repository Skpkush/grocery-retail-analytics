# R3-04: Revenue Drivers, Store Performance and three user journeys

Plan task: "New pages: Revenue Drivers and Store Performance; 3 user journeys; tooltips".
Acceptance: "Q4 growth traces to departments; at-risk traces to prior segment; Type C traces to
its failed placebo". Written up in [`docs/report_guide.md`](../../docs/report_guide.md).

## Delivered

| Piece | What | File |
|---|---|---|
| **Revenue Drivers** (page 2) | The sales change from the quarter before, split into trips and basket value, by department and by quarter; households by RFM segment at the quarter's end | `pages/revenue_drivers/` |
| **Store Performance** (page 5) | Stores where 30+ panel households shopped, compared on reach, basket value and growth. Click a store to filter departments and months | `pages/store_performance/` |
| **Segment Movement** (drill-through) | Where a segment's households were a month earlier | `pages/segment_movement/` |
| **Campaign Type Detail** (drill-through) | A campaign type's launch effect beside its placebo test | `pages/campaign_type_detail/` |
| 12 measures (53 → 65) | Stores with Sales, Stores with 30+ Households and their share of sales, Store Sales Share %, Prior Segment Share %, Campaign / Launch / Placebo Effect, Placebo Check, Campaign Reading, two colour measures. In the Import and the Direct Lake model | `tables/Sales.tmdl`, `tables/Campaign Tests.tmdl`, `tables/RFM Migration.tmdl` |
| Generator | `build_report.py --pages <names>` writes only the named pages, so pages laid out by hand in Desktop keep their layout | `powerbi/tools/build_report.py` |
| Existing pages | Wording and page numbers only: seven numbered pages, and the promotion and campaign estimates are labelled national. R3-03 said the report did this; it does now | `--sync-text` |

## Results

| Check | Result | Evidence |
|---|---|---|
| **Journey 1: Q4 growth → departments** | +$64,390.19 = trips −$11,908.72 + basket value +$76,298.91. GROCERY +$39,965.15 and DRUG GM +$24,172.19 lead; PRODUCE −$5,290.19 falls most. All 26 departments add up to the total. Right-clicking GROCERY opens Department Detail for GROCERY and Q4 | `../../docs/images/powerbi_2_revenue_drivers.png`, `powerbi_drill_department_detail.png` |
| **Journey 2: at-risk → prior segment** | 259 households at risk in December, 76.8% of them moved in: Loyal 128, Champions 48, stayed 60, New / occasional 9, Lapsed 8, Needs attention 6. Right-clicking "3. At risk" opens Segment Movement for that segment and Q4 | `powerbi_drill_segment_movement.png` |
| **Journey 3: Type C → its failed placebo** | Launch +$3.12 (p = 0.03) beside placebo −$5.26; the check says "Fails" and the launch bar is grey. Tested from the *launch effect* row: the placebo row still shows, because the page takes only the campaign type | `powerbi_drill_campaign_type.png` |
| Reconciliation | **161 of 161 DAX values match SQL**: the earlier 99, unchanged, and 62 new (every department's change, store totals and three stores, prior-segment shares, every campaign type) | `dax_query_result_r3_04.json`, `../../reports/reconciliation.md` |
| Drill-throughs used, not only configured | All three were opened with a right-click in Power BI Desktop 2.161 after a full refresh, on 22 Dec 2026 | the images above |
| Both models load | Import in Desktop; Direct Lake offline: 15 tables, 65 measures, 12 relationships | Power BI modeling MCP server, `ConnectFolder` |
| Control totals | **23 of 23 match**. No dbt model changed | `control_totals.md` |
| Full suite | 354 passed, 3 skipped (the skipped tests need `RETAIL_FULL_DATA_TESTS=1`); `ruff check .` clean; credential scan 0 findings | `pytest.log` |

## Problems found while checking in Desktop

| Problem | Fix |
|---|---|
| Clicking a department made the cards disagree: "Trips, %" showed that department's trips (+19.7% for FLORAL), beside a store-wide trips effect | Department clicks no longer filter the cards; a test checks it |
| The campaign chart coloured Type C's launch effect green, as if it were good news | Grey when the placebo fails, teal when it passes |
| The sentence on the page said "Not a campaign effect", which claims more than the test shows | "Can't be read as a campaign effect" |
| Segment and campaign names were blank on their cards (a card needs an aggregated field) | First value of the column |
| Headings on the drill-through pages overlapped the Back button by 10 px | Narrower heading; a test checks that visuals on the new pages don't overlap. The older Department Detail page still has the overlap, which isn't visible |

## Design notes

- **Why 30 households?** In 268 of the 433 stores, only one or two panel households shopped all year. There, growth is one family's shopping. The floor of 30 is a judgement, not a statistical test. In Q4 it keeps 96 of 248 stores and 91.5% of sales, and the cards still count every store.
- **Why does Campaign Type Detail drop the other filters?** The campaign table has a row per type *and* test. Keeping all filters would carry "Launch effect" along and hide the placebo, which is the point of the page.
- **Row-level security.** The new pages add no table. They read Sales, Store and RFM Migration, which Store Scope filters, and Campaign Tests, which is national. F10 was not rerun for the new pages.
- **Number grouping in the screenshots.** Desktop shows some numbers in this computer's Indian grouping ($6,10,229). The formats in the model are en-US.
- **Not tested here:** the Power BI Service and Fabric. That is R3-06.
