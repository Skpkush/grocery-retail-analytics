# Semantic Layer metrics checked through MetricFlow

Result: **all match** (22 of 22 checks). Money to the cent, counts exactly, ratios to 1e-9.

| Metric (MetricFlow) | Compared with | Expected | MetricFlow | Match |
|---|---|---:|---:|---|
| merchandise_sales | control total: Merchandise net sales | 4,198,539.71 | 4,198,539.71 | yes |
| trips | control total: Baskets | 141,180.00 | 141,180.00 | yes |
| shopping_households | control total: Purchasing households | 2,467.00 | 2,467.00 | yes |
| merchandise_sales, Q3 | control total: Q3 sales | 1,036,272.11 | 1,036,272.11 | yes |
| merchandise_sales, Q4 | control total: Q4 sales | 1,100,662.30 | 1,100,662.30 | yes |
| merchandise_sales, Q4 - Q3 | control total: Q4 minus Q3 sales | 64,390.19 | 64,390.19 | yes |
| trips, Q3 | control total: Q3 trips | 35,825.00 | 35,825.00 | yes |
| trips, Q4 | control total: Q4 trips | 35,428.00 | 35,428.00 | yes |
| basket_value, Q3 | Q3 sales / Q3 trips | 28.93 | 28.93 | yes |
| basket_value, Q4 | Q4 sales / Q4 trips | 31.07 | 31.07 | yes |
| sales_per_household | sales / households | 1,701.88 | 1,701.88 | yes |
| line_merchandise_sales | control total: Merchandise net sales | 4,198,539.71 | 4,198,539.71 | yes |
| merchandise_units | SQL: sum(units) from fct_baskets | 1,901,501.00 | 1,901,501.00 | yes |
| gross_sales | SQL: sum(gross_sales) from fct_baskets | 4,982,387.60 | 4,982,387.60 | yes |
| total_discount | SQL: sum(total_discount) from fct_baskets | 803,661.36 | 803,661.36 | yes |
| shelf_value | SQL: sum(sales_value + total_discount) from fct_baskets | 5,002,201.07 | 5,002,201.07 | yes |
| discount_rate | SQL: discounts / shelf value | 0.160662 | 0.160662 | yes |
| own_brand_share | SQL: Private-brand merchandise sales / merchandise sales | 0.215585 | 0.215585 | yes |
| coupon_redemptions | control total: Coupon redemptions | 2,102.00 | 2,102.00 | yes |
| scored_redemptions | control total: Scored redemptions | 2,046.00 | 2,046.00 | yes |
| habitual_scored_redemptions | control total: Habitual redemptions | 1,036.00 | 1,036.00 | yes |
| habitual_redemption_rate | Habitual / Scored redemptions | 0.506354 | 0.506354 | yes |
