Baseline: `r1_baseline.duckdb`  
Candidate: `r1_rerun.duckdb`  
Result: **identical** (30 of 30 relations identical)

Only in baseline / candidate: rows EXCEPT ALL finds on exact values.

| Relation | Kind | Columns | Rows | Only in baseline | Only in candidate | Status |
|---|---|---:|---:|---:|---:|---|
| dim_campaign | base table | 5 | 27 | 0 | 0 | identical |
| dim_coupon | base table | 3 | 111,332 | 0 | 0 | identical |
| dim_date | base table | 10 | 365 | 0 | 0 | identical |
| dim_household | base table | 15 | 2,469 | 0 | 0 | identical |
| dim_product | base table | 9 | 92,331 | 0 | 0 | identical |
| fct_baskets | base table | 10 | 141,180 | 2,825 | 2,825 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| fct_campaign_event_weeks | base table | 9 | 447,645 | 5,986 | 5,986 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| fct_campaign_spend_panel | base table | 9 | 63,498 | 11,853 | 11,853 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| fct_campaign_targets | base table | 5 | 6,589 | 0 | 0 | identical |
| fct_coupon_redemptions | base table | 5 | 2,102 | 0 | 0 | identical |
| fct_household_rfm_monthly | base table | 15 | 28,120 | 0 | 0 | identical |
| fct_promotions | base table | 8 | 20,927,744 | 0 | 0 | identical |
| fct_sales | base table | 14 | 1,464,471 | 0 | 0 | identical |
| mart_basket_affinity | base table | 6 | 780 | 0 | 0 | identical |
| mart_campaign_did | base table | 10 | 6 | 0 | 0 | identical |
| mart_coupon_redemption_lookbacks | base table | 19 | 2,102 | 0 | 0 | identical |
| mart_coupon_redemptions | base table | 8 | 2,102 | 0 | 0 | identical |
| mart_promotion_pairs | base table | 16 | 366,900 | 114 | 114 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| mart_revenue_bridge | base table | 15 | 122 | 80 | 80 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| mart_rfm_migration | base table | 6 | 320 | 0 | 0 | identical |
| mart_rfm_segments | base table | 10 | 2,467 | 0 | 0 | identical |
| quarantine_transactions | base table | 17 | 4,836 | 0 | 0 | identical |
| stg_completejourney__campaign_targets | view | 2 | 6,589 | 0 | 0 | identical |
| stg_completejourney__campaigns | view | 5 | 27 | 0 | 0 | identical |
| stg_completejourney__coupon_redemptions | view | 4 | 2,102 | 0 | 0 | identical |
| stg_completejourney__coupons | view | 3 | 111,332 | 0 | 0 | identical |
| stg_completejourney__households | view | 11 | 801 | 0 | 0 | identical |
| stg_completejourney__products | view | 9 | 92,331 | 0 | 0 | identical |
| stg_completejourney__promotions | view | 5 | 20,940,529 | 0 | 0 | identical |
| stg_completejourney__transactions | view | 13 | 1,469,307 | 0 | 0 | identical |
