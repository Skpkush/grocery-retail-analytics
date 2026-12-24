# R3-02: time intelligence, field parameter, decision measures, partial week, en-US formats

Plan task: "Time-intelligence calculation group, field parameter, decision measures (bridge,
migration), partial-week fix, en-US formats". Acceptance: "New measures reconciled against SQL".

## Delivered

| Piece | What | File |
|---|---|---|
| Calculation group **Time Comparison** | 9 items that apply to any measure: Current, Prior Quarter, QoQ Change %, Prior Month, MoM Change %, Quarter to Date, Year to Date, WoW Change %, Rolling 4-Week Average. Change items carry a signed percent format; text measures used for conditional formatting are left unchanged | `powerbi/Retail_Analytics.SemanticModel/definition/tables/Time Comparison.tmdl` |
| Field parameter **Metric** | Lets a reader choose one of 9 measures for a visual (Net Sales, Baskets, Households, Avg Basket Value, Sales per Household, Baskets per Household, Discount Rate %, Private Label Share %, Promo Sales Share %) | `tables/Metric.tmdl` |
| Revenue bridge measures | Bridge Sales Change, Bridge Trips Effect, Bridge Basket Value Effect: the midpoint decomposition of `mart_revenue_bridge`, computed live, so they follow any department, own-brand, household or (in R3-03) store filter. Trips stay store-wide under a product filter, so department rows add up to the total | `tables/Sales.tmdl`, display folder Revenue bridge |
| RFM migration | New table **RFM Migration** (`pbi_rfm_migration`, from `mart_rfm_migration`), joined to Date on the month-end (date role: snapshot). Measures Migrating Households, Moved In %, Stayed %, read at the latest month-end in the filter | `tables/RFM Migration.tmdl`, `models/marts/powerbi/pbi_rfm_migration.sql` |
| Partial-week fix | `days_in_week` on the Date table. Week 1 is the single day 1 January 2017. WoW Growth %, Rolling 4-Week Sales and the two week items of the calculation group skip any week with fewer than 7 days, and so does the weekly trend analysis. Before, week 2 showed **+762.9%** week over week (a full week against one day) and weeks 1 to 4 had rolling averages that included the one-day week | `tables/Sales.tmdl`, `analyses/02_weekly_trend.sql`, `models/marts/powerbi/pbi_date.sql` |
| en-US formats | Every visible number and date in the model has an explicit en-US format: `$` amounts with comma thousands, `#,0` counts, `0.0%` shares, signed changes, dates as `mmm d, yyyy` (Dec 31, 2017). No named format that follows the reader's locale. Fixes: Promotion Lift % showed 225% where the findings say 224.8% (now `0.0%`); campaign-test intervals are dollars like the effect beside them; four counts had no format | all `tables/*.tmdl`; `test_every_number_and_date_has_an_en_us_format` |
| Model settings | `discourageImplicitMeasures` (required by calculation groups; no report visual used an implicit measure); auto date/time off (the model has its own Date table, and Direct Lake has no auto date tables) | `model.tmdl` |
| Reconciliation | The saved query returns 99 values; `reconcile.py` recomputes the 41 new ones in SQL from `fct_sales`, `fct_baskets`, `dim_date`, `dim_product` and the monthly household snapshot, not from the marts or `pbi_*` tables the model reads | `powerbi/queries/reconciliation.dax`, `src/retail/reconcile.py` |

## Results

| Check | Result | Evidence |
|---|---|---|
| **New measures reconciled against SQL** | Power BI Desktop 2.161, model reloaded and fully refreshed, the saved query run: **99 of 99 values match SQL**: the original 58, and 41 new ones (9 Time Comparison items, 6 partial-week checks, 16 bridge values, 10 migration values) | `dax_query_result_r3_02.json`, `../../reports/reconciliation.md` |
| Bridge closes and matches the control totals | Q3 to Q4: +$64,390.19 = trips -$11,908.72 + basket value +$76,298.91 in DAX, the same as `mart_revenue_bridge` and the control totals. Grocery and Drug GM carry the basket-value growth (+$46,544 and +$25,878); Produce is the one department where it fell (-$4,383) | `../../reports/reconciliation.md` |
| Migration | 259 households were At risk at the end of December: 199 of them (76.8%) were in another segment at the end of November, most from Loyal (128) and Champions (48); 68.5% of November's Champions stayed Champions | same |
| Partial week | 51 weeks have a week-over-week figure (weeks 3 to 53) and 49 a rolling average (weeks 5 to 53), in DAX and in SQL; week 53 is a full calendar week (the stores did not trade on 25 December, which is not the same as a partial week) | same; `../../reports/insights.md` (weekly table) |
| dbt | `pbi_date` (with `days_in_week`) and `pbi_rfm_migration`: 2 tables, 9 tests, **11 of 11 pass** | `dbt_build_powerbi.log` |
| Both models load | Offline TMDL load: 13 tables, 52 measures, 10 relationships, in both the Import and the Direct Lake model (calculation group and field parameter copied unchanged, both supported by Direct Lake) | Power BI modeling MCP server, `ConnectFolder` |
| Fabric compile | 45 models and 184 data tests compile for Fabric with no connection, T-SQL lint clean; the release promotion batch replaces 35 tables | `fabric_compile.md` |
| Control totals | **23 of 23 match** | `control_totals.md` |
| Full suite | 270 passed, 3 skipped; `ruff check .` clean. A first run caught a test of mine that left the shared read-only warehouse connection open for a later test; it now closes it | `pytest.log` |
| Tests fail when they should | A named `Currency` format fails the en-US test; a week item that ignores partial weeks fails the calculation-group test and the Direct Lake sync test | `tests/test_powerbi_model.py` |

## Not done here

- No report page used the new measures at this point. The Revenue Drivers and Store Performance
  pages, the three user journeys and the tooltips followed in R3-04 (`../03_report/README.md`).
- The Direct Lake model had not run on Fabric at this point. It has since R3-06 (`../03_service/README.md`).
