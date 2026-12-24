# R3-01: Direct Lake model, date roles, campaign relationships

Plan task: "Direct Lake model on the Warehouse (Import kept as local fallback); date roles
for purchase, redemption and targeting; campaign relationships". Acceptance: "Filter matrix
written; the original 58 reconciled values still match".

## Delivered

| Piece | File |
|---|---|
| One Warehouse table per model table: `pbi_sales`, `pbi_product`, `pbi_household`, `pbi_date`, `pbi_campaign`, `pbi_coupon_redemptions`, `pbi_campaign_targets`, `pbi_basket_affinity`, `pbi_promotion_lift`, `pbi_campaign_tests`. Contracts enforced; keys tested; every model relationship tested as a dbt `relationships` test. Direct Lake reads tables, not views, so these are tables. | `models/marts/powerbi/` |
| The statistics the report shows (promotion lift, campaign tests) as dbt seeds, so they reach the Warehouse too | `seeds/powerbi/`, written by `python -m retail.export_powerbi --seeds` |
| The Import model reads Parquet files exported from the same `pbi_*` tables, so both modes read identical data | `src/retail/export_powerbi.py` |
| New `Campaign` table; `campaign_start_date` on Campaign Targets; relationships Campaign → Campaign Targets, Campaign → Coupon Redemptions, Date → Campaign Targets | `powerbi/Retail_Analytics.SemanticModel/definition/` |
| Date roles: one shared `Date` table with one active, single-direction relationship per fact, each tagged `DateRole` (purchase, redemption, targeting) | `relationships.tmdl` |
| Direct Lake model generated from the Import model: same tables, columns, measures and relationships; entity partitions on the `pbi_*` tables; the `DatabaseQuery` shared expression; compatibility level 1604. Placeholders for the endpoint in Git; `--build` fills them in from the environment into the git-ignored `powerbi/build/`, with a report bound to it | `powerbi/tools/make_direct_lake.py`, `powerbi/Retail_Analytics_DirectLake.SemanticModel/` |
| Filter matrix, generated from the relationships, with the ambiguity checks | `powerbi/tools/filter_matrix.py`, `reports/filter_matrix.md` |
| The 58 reconciled values as one saved DAX query, and a converter from its result to the results file | `powerbi/queries/reconciliation.dax`, `powerbi/tools/dax_results.py` |
| Tests | `tests/test_powerbi_model.py` |

## Results

| Check | Result | Evidence |
|---|---|---|
| dbt build of the Power BI tables | 2 seeds, 10 tables, 26 data tests: **38 of 38 pass** (full data) | `dbt_build_powerbi.log` |
| Export unchanged | Every file the report read before is identical after the switch to `pbi_*`: EXCEPT ALL 0 / 0 both ways, same column names and types, same row counts (1,448,956 sales lines). New: `dim_campaign` (27 rows) and `campaign_start_date` | `export_vs_before.md` |
| Both models load | Offline TMDL load of each model: 10 tables, 45 measures, 9 relationships. Direct Lake: compatibility level 1604, all 10 partitions `Entity` / `DirectLake`. The first load caught one real error (a `///` description on a relationship, which TMDL does not allow) | Power BI modeling MCP server, `ConnectFolder` |
| **The original 58 values still match** | The Import model opened in Power BI Desktop 2.161, fully refreshed from the new export, the saved query run against it: **58 of 58 match SQL**; the largest change from the October capture is a relative 1e-13 (last-digit floating point) | `dax_query_result_import.json`, `../../reports/powerbi_dax_results.json`, `../../reports/reconciliation.md` |
| **Filter matrix written** | 9 relationships, all active and single-direction; no table reachable by two paths; Date reaches Sales by purchase date, Coupon Redemptions by redemption date and Campaign Targets by campaign start; Campaign reaches the two campaign facts and not Sales | `../../reports/filter_matrix.md` |
| Fabric compile | 44 models and 178 data tests compile for Fabric with no connection, T-SQL lint clean; the release promotion batch now replaces 34 tables in one transaction | `fabric_compile.md` |
| Control totals | **23 of 23 match** | `control_totals.md` |
| Tests fail when they should | Adding a bidirectional relationship to the Import model fails the Direct Lake sync test and the filter-matrix test | `tests/test_powerbi_model.py` |

Full suite: 262 passed, 3 skipped (`pytest.log`); `ruff check .` is clean.

## Behaviour to know

- One campaign starts on 14 Nov 2016, before the 2017 calendar. Its 147 target rows have no
  date to join to: with any date filter they drop out, with none they count. The filter
  matrix states this.
- Under a date filter, Household Redemption Rate % compares households redeeming in the
  period with households in campaigns started in the period. The filter matrix says to read
  it without a date filter, or by campaign.
- `coupon_habitual.parquet` is no longer exported: no table in the model read it.

## Not done here

The Direct Lake model has not run against a Fabric Warehouse: there is none yet. Deploying
it (`make_direct_lake.py --build`, then publish) and checking the same 58 values with the
same query on Fabric is part of R2-07 and R3-06, which the project owner runs. Until then
it is "designed and validated offline", not "running on Fabric".
