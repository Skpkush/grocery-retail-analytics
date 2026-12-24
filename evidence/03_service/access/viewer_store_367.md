# What the test viewer sees with store 367 mapped

**37 of 37 values match SQL.** Asked from the published model as the test user on 2026-12-23 07:30 UTC, by `scripts/service_access.py`.

| Check | Fabric service | SQL (DuckDB) | Match |
| --- | ---: | ---: | :---: |
| drill/GROCERY/Category Sales Share % | 0.535189 | 0.535189 | yes |
| drill/GROCERY/Discount Rate % | 0.124382 | 0.124382 | yes |
| drill/GROCERY/Net Sales | 69,226.3 | 69,226.3 | yes |
| drill/GROCERY/Private Label Share % | 0.194015 | 0.194015 | yes |
| drill/GROCERY/Product Penetration % | 0.94709 | 0.94709 | yes |
| drill/GROCERY/categories with sales | 91 | 91 | yes |
| drill/GROCERY/largest weekly Households | 46 | 46 | yes |
| drill/GROCERY/weeks with sales | 53 | 53 | yes |
| escape/Households with ALL ( Household ) | 189 | 189 | yes |
| escape/Net Sales with every filter removed | 129,349 | 129,349 | yes |
| escape/Sales rows of store 406 asked for directly | 0 | 0 | yes |
| leak/Campaign Targets of hidden households | 0 | 0 | yes |
| leak/Coupon Redemptions of hidden households | 0 | 0 | yes |
| leak/Households with no purchase in scope | 0 | 0 | yes |
| leak/RFM Migration of hidden households | 0 | 0 | yes |
| leak/Sales rows outside the mapped stores | 0 | 0 | yes |
| leak/Store Access rows of other users | 0 | 0 | yes |
| leak/Store rows outside the mapped stores | 0 | 0 | yes |
| measure/Avg Basket Value | 37.1373 | 37.1373 | yes |
| measure/Baskets | 3,483 | 3,483 | yes |
| measure/Households | 189 | 189 | yes |
| measure/Migrating Households, December 2017 | 189 | 189 | yes |
| measure/Net Sales | 129,349 | 129,349 | yes |
| national/Promotion Lift %, Display + mailer | 2.248 | 2.248 | yes |
| rows/Basket Affinity | 780 | 780 | yes |
| rows/Campaign | 27 | 27 | yes |
| rows/Campaign Targets | 632 | 632 | yes |
| rows/Campaign Tests | 6 | 6 | yes |
| rows/Coupon Redemptions | 176 | 176 | yes |
| rows/Date | 365 | 365 | yes |
| rows/Household | 189 | 189 | yes |
| rows/Product | 92,331 | 92,331 | yes |
| rows/Promotion Lift | 3 | 3 | yes |
| rows/RFM Migration | 1,696 | 1,696 | yes |
| rows/Sales | 40,452 | 40,452 | yes |
| rows/Store | 1 | 1 | yes |
| rows/Store Access | 1 | 1 | yes |
