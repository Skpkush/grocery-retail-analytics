# Fabric and DuckDB parity, 2026-12-22 08:58 UTC

Produced by `python scripts/fabric_parity.py`. Fabric: the live schema of the Warehouse. Baseline: the DuckDB build. Tables over 50,000 rows were read from the Warehouse's own Delta files in OneLake, after SQL confirmed the same row count, column sums and text lengths.

## Tables: 38 of 38 identical

| Table | Columns | Rows in DuckDB | Rows in Fabric | Only in DuckDB | Only in Fabric | Status |
|---|---:|---:|---:|---:|---:|---|
| analysis_campaign_tests | 7 | 6 | 6 | 0 | 0 | identical |
| analysis_promotion_lift | 5 | 3 | 3 | 0 | 0 | identical |
| dim_campaign | 5 | 27 | 27 | 0 | 0 | identical |
| dim_coupon | 3 | 111,332 | 111,332 | 0 | 0 | identical |
| dim_date | 10 | 365 | 365 | 0 | 0 | identical |
| dim_household | 15 | 2,469 | 2,469 | 0 | 0 | identical |
| dim_product | 9 | 92,331 | 92,331 | 0 | 0 | identical |
| fct_baskets | 10 | 141,180 | 141,180 | 68,397 | 68,397 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| fct_campaign_event_weeks | 9 | 447,645 | 447,645 | 71,784 | 71,784 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| fct_campaign_spend_panel | 9 | 63,498 | 63,498 | 22,530 | 22,530 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| fct_campaign_targets | 5 | 6,589 | 6,589 | 0 | 0 | identical |
| fct_coupon_redemptions | 5 | 2,102 | 2,102 | 0 | 0 | identical |
| fct_household_rfm_monthly | 15 | 28,120 | 28,120 | 0 | 0 | identical |
| fct_promotions | 8 | 20,927,744 | 20,927,744 | 0 | 0 | identical |
| fct_sales | 14 | 1,464,471 | 1,464,471 | 0 | 0 | identical |
| mart_basket_affinity | 6 | 780 | 780 | 0 | 0 | identical |
| mart_campaign_did | 10 | 6 | 6 | 0 | 0 | identical |
| mart_coupon_redemption_lookbacks | 19 | 2,102 | 2,102 | 0 | 0 | identical |
| mart_coupon_redemptions | 8 | 2,102 | 2,102 | 0 | 0 | identical |
| mart_promotion_pairs | 16 | 366,900 | 366,900 | 831 | 831 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| mart_revenue_bridge | 15 | 122 | 122 | 101 | 101 | identical with DOUBLE columns rounded to 6 dp (the exact differences are last-digit summation order) |
| mart_rfm_migration | 6 | 320 | 320 | 0 | 0 | identical |
| mart_rfm_segments | 10 | 2,467 | 2,467 | 0 | 0 | identical |
| pbi_basket_affinity | 6 | 780 | 780 | 0 | 0 | identical |
| pbi_campaign | 5 | 27 | 27 | 0 | 0 | identical |
| pbi_campaign_targets | 4 | 6,589 | 6,589 | 0 | 0 | identical |
| pbi_campaign_tests | 7 | 6 | 6 | 0 | 0 | identical |
| pbi_coupon_redemptions | 8 | 2,102 | 2,102 | 0 | 0 | identical |
| pbi_date | 11 | 365 | 365 | 0 | 0 | identical |
| pbi_household | 14 | 2,469 | 2,469 | 0 | 0 | identical |
| pbi_product | 5 | 92,331 | 92,331 | 0 | 0 | identical |
| pbi_promotion_lift | 5 | 3 | 3 | 0 | 0 | identical |
| pbi_rfm_migration | 6 | 21,725 | 21,725 | 0 | 0 | identical |
| pbi_sales | 11 | 1,448,956 | 1,448,956 | 0 | 0 | identical |
| pbi_store | 4 | 433 | 433 | 0 | 0 | identical |
| pbi_store_access | 2 | 4 | 4 | 0 | 0 | identical |
| quarantine_transactions | 17 | 4,836 | 4,836 | 0 | 0 | identical |
| rls_store_access | 2 | 4 | 4 | 0 | 0 | identical |

"Only in" counts rows EXCEPT ALL finds on exact values, before any rounding.

## Control totals: 23 of 23 match

| Check | Expected | Fabric | Result |
|---|---:|---:|---|
| Raw transaction lines | 1,469,307 | 1,469,307 | match |
| Known-product lines (fct_sales) | 1,464,471 | 1,464,471 | match |
| Quarantined lines | 4,836 | 4,836 | match |
| Merchandise net sales | 4,198,539.71 | 4,198,539.71 | match |
| Baskets | 141,180 | 141,180 | match |
| Purchasing households | 2,467 | 2,467 | match |
| Promotion listings | 20,940,529 | 20,940,529 | match |
| Promotion keys (fct_promotions) | 20,927,744 | 20,927,744 | match |
| Coupon redemptions | 2,102 | 2,102 | match |
| Scored redemptions | 2,046 | 2,046 | match |
| Habitual redemptions | 1,036 | 1,036 | match |
| Households behind scored redemptions | 405 | 405 | match |
| Campaigns in the master | 27 | 27 | match |
| Campaigns in the DiD test | 17 | 17 | match |
| Never-targeted control households | 910 | 910 | match |
| Q3 trips | 35,825 | 35,825 | match |
| Q3 sales | 1,036,272.11 | 1,036,272.11 | match |
| Q4 trips | 35,428 | 35,428 | match |
| Q4 sales | 1,100,662.30 | 1,100,662.30 | match |
| Q4 minus Q3 sales | 64,390.19 | 64,390.19 | match |
| Bridge Q3 to Q4: sales change | 64,390.19 | 64,390.19 | match |
| Bridge Q3 to Q4: trips effect | -11,908.72 | -11,908.72 | match |
| Bridge Q3 to Q4: basket value effect | 76,298.91 | 76,298.91 | match |
