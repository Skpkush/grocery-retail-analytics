# Control totals check, 2026-12-16 08:18 UTC

Warehouse: `data\warehouse.duckdb`. Produced by `python scripts/control_totals.py`.

| Check | Expected | Actual | Result |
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

23 of 23 match.
