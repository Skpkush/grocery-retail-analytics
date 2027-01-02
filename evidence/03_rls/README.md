# R3-03: row-level security by store

Plan task: "Row-level security by store with a synthetic user-to-store mapping". Acceptance
(F10): "one store, several stores and an unmapped user see no out-of-scope rows, drill-through
included". Test location: `tests/bi/`.

## Delivered

| Piece | What | File |
|---|---|---|
| Store table | **Store** (`pbi_store`): one row for each of the 433 stores with merchandise sales, filtering Sales. The source has no store attributes, so it carries a label and the first and last trading day. `Sales[store_id]` is now hidden, so reports slice by Store | `models/marts/powerbi/pbi_store.sql`, `tables/Store.tmdl` |
| Synthetic mapping | Seed `rls_store_access.csv`: a store manager (store 367) and a district manager (stores 292, 356 and 406). The users are made up, on the reserved `.example` domain. Hidden table **Store Access** (`pbi_store_access`) | `seeds/powerbi/rls_store_access.csv`, `tables/Store Access.tmdl` |
| Role **Store Scope** | Dynamic: `USERPRINCIPALNAME ()` against Store Access. Filters **Store** to the user's stores (and through it, Sales). Filters **Household** to households that bought in those stores, and through Household their Coupon Redemptions, Campaign Targets and RFM Migration rows. Filters **Store Access** to the user's own rows. A user with no mapping sees no store, sale or household | `roles/Store Scope.tmdl` |
| Role **National** | Head office: no filter. Once a model has roles, a viewer in no role sees nothing | `roles/National.tmdl` |
| RFM Migration at household grain | Was one row per month × from-segment × to-segment, which no role could scope. Now one row per month and household (21,725 rows), joined to Household. A dbt test checks that it counts to `mart_rfm_migration` cell by cell. The measures are unchanged: the 10 migration values still reconcile | `pbi_rfm_migration.sql`, `tests/dbt/assert_pbi_rfm_migration_counts_match_mart.sql` |
| F10 check | `python -m retail.rls_check` writes one DAX query per run and compares each run's Desktop result with SQL. The SQL comes from the base tables (`fct_sales`, `dim_household`, the coupon and campaign facts, the monthly RFM snapshot), scoped to the seed's stores | `src/retail/rls_check.py`, `reports/rls/`, `reports/rls_results.json`, `reports/rls_f10.md` |

### What each run checks (36 or 37 values)

- **Rows in every table.** Scoped tables match the SQL count for the user's stores. Shared lists and national estimates match head office.
- **Leaks, all must be 0:**
  - Sales or Store rows outside the mapped stores;
  - households with no purchase in scope;
  - coupon, campaign or migration rows of hidden households;
  - Store Access rows of other users.
- **Escape attempts.** The largest out-of-scope store, asked for by id, returns 0 rows. `REMOVEFILTERS ()` and `ALL ( Household )` don't widen the scope.
- **Measures:** Net Sales, Baskets, Households, Avg Basket Value, and Migrating Households for December.
- **Drill-through.** The Department Detail page's values with Grocery as the drill-through filter: Net Sales, Category Sales Share %, Product Penetration %, Private Label Share %, Discount Rate %, the weekly trend, and the category table. Category Sales Share % removes the Product filter and Product Penetration % uses `ALL ( Household )`. Under the role, both still divide by the user's own totals.

## Results

| Check | Result | Evidence |
|---|---|---|
| **F10** | **183 of 183 values match SQL** across five runs. One store (367): 1 store, 40,452 sales rows, 189 households. Several stores (292, 356, 406): 3 stores, 86,161 rows, 332 households. Unmapped user: 0 rows in every scoped table and blank measures. National: everything. The real Store Scope role under the Windows account, which has no mapping: 0 rows. Every leak and escape value is 0, and the drill-through stays in scope | `../../reports/rls_f10.md`, `../../reports/rls_results.json` |
| How the made-up users were tested | Desktop's engine accepts only Windows accounts as `EffectiveUserName`. So each made-up user ran under a temporary test role: the Store Scope filters with `USERPRINCIPALNAME ()` replaced by that user's name. A test checks that this is the only difference from the real role. The test roles lived only in the unsaved Desktop session and were deleted after the run. The real role also ran unchanged under the Windows account (an unmapped user). Signing in as real users is the Service test in R3-06 | `../../reports/rls/roles.json`, `tests/bi/test_rls.py` |
| Existing values unchanged | The 99-value reconciliation query, rerun after the change with no role, returns exactly the R3-02 values: 99 of 99 match SQL | `dax_query_result_r3_03.json`, `../../reports/reconciliation.md` |
| dbt | Store, Store Access, the seed, household-grain migration and Sales: **all pass**. This covers the new relationship tests (Sales to Store, Store Access to Store, migration to Household) and the cell-by-cell count test | `dbt_build_powerbi.log` |
| Both models load | Offline TMDL load: 15 tables, 53 measures, 12 relationships and 2 roles, in both the Import and the Direct Lake model | Power BI modeling MCP server, `ConnectFolder` |
| Fabric compile | 47 models and 199 data tests compile for Fabric, and the T-SQL lint is clean. The first compile caught one real problem: `'Store ' \|\| store_id` uses `\|\|`, which is DuckDB-only, so it became `concat()` | `fabric_compile.md` |
| Control totals | **23 of 23 match** | `control_totals.md` |
| Full suite | 285 passed, 3 skipped; `ruff check .` clean. The first full run failed 6 tests. The dbt sandbox builds on sample data that has none of the synthetic users' stores, so the dbt check that every mapped store exists is now a warning (a real mapping may also name a store before its first sale), and `test_every_mapped_store_exists` enforces it on the full data. The README's count of singular dbt tests was also one short | `pytest.log` |
| Tests fail when they should | A user name written into the role fails 3 tests. A new table that isn't classified as scoped, shared or national fails the coverage test | `tests/bi/test_rls.py` |

## Design notes

- **A Store slicer is not the same as Store Scope.** A slicer on Store filters Sales only, because households shop in several stores (2,119 of 2,467 bought in more than one). The role is stricter: it also limits Household, so a store manager can't browse households that never shopped at their stores. A visible household's RFM and deal segments are still computed on all its shopping. They describe the household, not the store.
- **National estimates stay national.** Promotion Lift, Campaign Tests and Basket Affinity hold no store or household rows. They are the same under every role, and the report labels them national.
  - *Interview check: how would a store filter affect a national promotion estimate, and why?* It doesn't, and it shouldn't. Each estimate compares the same product in the same store with and without the promotion, pooled across all stores, with intervals that resample products. Re-estimating it for one store would use only that store's slice of the 123,761 product-store pairs (433 stores share them), so the interval would be far wider. Also, the promotion was not randomised by store, so a one-store number would be a weaker observed association, not a store-level effect. A store manager sees the national estimate as context and their own sales as the outcome.
- **For R3-06 (publishing, done by the project owner):** in the Service, add store and district managers to **Store Scope** and head office to **National**. Model owners and workspace Admins, Members and Contributors are not subject to row-level security, so test with a Viewer account or with "Test as role". Direct Lake applies the model's roles. The Warehouse needs no row-level security of its own for this.

## Not done here

When this was written, these were still to come. Both are done:

- Real sign-ins in the Service, and role membership: R3-06 (`../03_service/README.md`).
- A Store Performance page: R3-04 (`../03_report/README.md`).
