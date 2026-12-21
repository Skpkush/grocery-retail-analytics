# Power BI to SQL reconciliation

**99 of 99 values match** (relative tolerance 1e-06).

DAX values come from the live Power BI model (`reports/powerbi_dax_results.json`). SQL values are recomputed independently against the DuckDB warehouse by `python -m retail.reconcile`. `tests/test_reconciliation.py` repeats the check on every test run.

| Check | DAX (Power BI) | SQL (DuckDB) | Match |
| --- | ---: | ---: | :---: |
| total/Net Sales | 4,198,540 | 4,198,540 | yes |
| total/Baskets | 141,180 | 141,180 | yes |
| total/Households | 2,467 | 2,467 | yes |
| total/Avg Basket Value | 29.738913 | 29.738913 | yes |
| total/Discount Rate % | 0.157324 | 0.157324 | yes |
| total/Private Label Share % | 0.215585 | 0.215585 | yes |
| total/Promo Sales Share % | 0.468330 | 0.468330 | yes |
| total/Top 10% Household Share | 0.341765 | 0.341765 | yes |
| total/Repeat Household Rate % | 0.987434 | 0.987434 | yes |
| total/Baskets per Household | 57.227402 | 57.227402 | yes |
| total/Scored Redemptions | 2,046 | 2,046 | yes |
| total/Habitual Redemptions | 1,036 | 1,036 | yes |
| total/Habitual Redemption % | 0.506354 | 0.506354 | yes |
| q4/Net Sales | 1,100,662 | 1,100,662 | yes |
| q4/Net Sales QoQ % | 0.062136 | 0.062136 | yes |
| q4/Avg Basket QoQ % | 0.074038 | 0.074038 | yes |
| rfm_segment/1. Champions/Households | 513 | 513 | yes |
| rfm_segment/1. Champions/Segment Sales Share % | 0.456867 | 0.456867 | yes |
| rfm_segment/2. Loyal/Households | 648 | 648 | yes |
| rfm_segment/2. Loyal/Segment Sales Share % | 0.287168 | 0.287168 | yes |
| rfm_segment/3. At risk/Households | 318 | 318 | yes |
| rfm_segment/3. At risk/Segment Sales Share % | 0.134206 | 0.134206 | yes |
| rfm_segment/4. New / occasional/Households | 165 | 165 | yes |
| rfm_segment/4. New / occasional/Segment Sales Share % | 0.027901 | 0.027901 | yes |
| rfm_segment/5. Lapsed/Households | 670 | 670 | yes |
| rfm_segment/5. Lapsed/Segment Sales Share % | 0.071875 | 0.071875 | yes |
| rfm_segment/6. Needs attention/Households | 153 | 153 | yes |
| rfm_segment/6. Needs attention/Segment Sales Share % | 0.021982 | 0.021982 | yes |
| deal_segment/1. Full-price (<25% on deal)/Households | 106 | 106 | yes |
| deal_segment/1. Full-price (<25% on deal)/Segment Sales Share % | 0.017738 | 0.017738 | yes |
| deal_segment/2. Balanced (25-40%)/Households | 562 | 562 | yes |
| deal_segment/2. Balanced (25-40%)/Segment Sales Share % | 0.244889 | 0.244889 | yes |
| deal_segment/3. Deal-leaning (40-55%)/Households | 1,200 | 1,200 | yes |
| deal_segment/3. Deal-leaning (40-55%)/Segment Sales Share % | 0.516551 | 0.516551 | yes |
| deal_segment/4. Deal-dependent (55%+)/Households | 599 | 599 | yes |
| deal_segment/4. Deal-dependent (55%+)/Segment Sales Share % | 0.220822 | 0.220822 | yes |
| habitual_by_type/Type A | 0.545401 | 0.545401 | yes |
| habitual_by_type/Type B | 0.336667 | 0.336667 | yes |
| habitual_by_type/Type C | 0.262295 | 0.262295 | yes |
| department/GROCERY/Net Sales | 2,316,394 | 2,316,394 | yes |
| department/GROCERY/Product Penetration % | 0.995545 | 0.995545 | yes |
| department/GROCERY/Private Label Share % | 0.270921 | 0.270921 | yes |
| department/GROCERY/Discount Rate % | 0.164933 | 0.164933 | yes |
| department/DRUG GM/Net Sales | 596,827 | 596,827 | yes |
| department/DRUG GM/Product Penetration % | 0.973674 | 0.973674 | yes |
| department/DRUG GM/Private Label Share % | 0.096708 | 0.096708 | yes |
| department/DRUG GM/Discount Rate % | 0.090093 | 0.090093 | yes |
| department/PRODUCE/Net Sales | 322,859 | 322,859 | yes |
| department/PRODUCE/Product Penetration % | 0.951802 | 0.951802 | yes |
| department/PRODUCE/Private Label Share % | 0.133698 | 0.133698 | yes |
| department/PRODUCE/Discount Rate % | 0.115262 | 0.115262 | yes |
| department/MEAT/Net Sales | 308,575 | 308,575 | yes |
| department/MEAT/Product Penetration % | 0.880923 | 0.880923 | yes |
| department/MEAT/Private Label Share % | 0.048706 | 0.048706 | yes |
| department/MEAT/Discount Rate % | 0.250014 | 0.250014 | yes |
| promotion_lift/Display + mailer | 2.248000 | 2.248000 | yes |
| promotion_lift/Display only | 1.292000 | 1.292000 | yes |
| promotion_lift/Mailer only | 1.311000 | 1.311000 | yes |
| bridge/Q2 2017/total/Basket Value Effect | -20,252 | -20,252 | yes |
| bridge/Q2 2017/total/Trips Effect | 39,720 | 39,720 | yes |
| bridge/Q4 2017/DRUG GM/Basket Value Effect | 25,878 | 25,878 | yes |
| bridge/Q4 2017/DRUG GM/Trips Effect | -1,705 | -1,705 | yes |
| bridge/Q4 2017/GROCERY/Basket Value Effect | 46,544 | 46,544 | yes |
| bridge/Q4 2017/GROCERY/Trips Effect | -6,579 | -6,579 | yes |
| bridge/Q4 2017/MEAT/Basket Value Effect | 4,855 | 4,855 | yes |
| bridge/Q4 2017/MEAT/Trips Effect | -870.855787 | -870.855787 | yes |
| bridge/Q4 2017/own brand/Basket Value Effect | 11,990 | 11,990 | yes |
| bridge/Q4 2017/own brand/Sales Change | 9,428 | 9,428 | yes |
| bridge/Q4 2017/own brand/Trips Effect | -2,562 | -2,562 | yes |
| bridge/Q4 2017/PRODUCE/Basket Value Effect | -4,383 | -4,383 | yes |
| bridge/Q4 2017/PRODUCE/Trips Effect | -906.858517 | -906.858517 | yes |
| bridge/Q4 2017/total/Basket Value Effect | 76,299 | 76,299 | yes |
| bridge/Q4 2017/total/Sales Change | 64,390 | 64,390 | yes |
| bridge/Q4 2017/total/Trips Effect | -11,909 | -11,909 | yes |
| migration/December 2017/1. Champions/Stayed % | 0.684783 | 0.684783 | yes |
| migration/December 2017/3. At risk/from 1. Champions | 48 | 48 | yes |
| migration/December 2017/3. At risk/from 2. Loyal | 128 | 128 | yes |
| migration/December 2017/3. At risk/from 3. At risk | 60 | 60 | yes |
| migration/December 2017/3. At risk/from 5. Lapsed | 8 | 8 | yes |
| migration/December 2017/3. At risk/from 6. Needs attention | 6 | 6 | yes |
| migration/December 2017/3. At risk/Moved In % | 0.768340 | 0.768340 | yes |
| migration/December 2017/3. At risk/from 4. New / occasional | 9 | 9 | yes |
| migration/December 2017/all/Migrating Households | 2,467 | 2,467 | yes |
| migration/September 2017/3. At risk/Migrating Households | 271 | 271 | yes |
| partial_week/Rolling 4-Week Sales/week 5 | 78,641 | 78,641 | yes |
| partial_week/Rolling 4-Week Sales/week 53 | 86,122 | 86,122 | yes |
| partial_week/weeks with Rolling 4-Week Sales | 49 | 49 | yes |
| partial_week/weeks with WoW Growth % | 51 | 51 | yes |
| partial_week/WoW Growth %/week 3 | -0.112372 | -0.112372 | yes |
| partial_week/WoW Growth %/week 53 | -0.274031 | -0.274031 | yes |
| time_comparison/December/Net Sales/MoM Change % | 0.094879 | 0.094879 | yes |
| time_comparison/December/Net Sales/Prior Month | 355,434 | 355,434 | yes |
| time_comparison/November/Net Sales/Quarter to Date | 711,505 | 711,505 | yes |
| time_comparison/Q3 2017/Net Sales/Year to Date | 3,097,877 | 3,097,877 | yes |
| time_comparison/Q4 2017/Avg Basket Value/QoQ Change % | 0.074038 | 0.074038 | yes |
| time_comparison/Q4 2017/Net Sales/Prior Quarter | 1,036,272 | 1,036,272 | yes |
| time_comparison/Q4 2017/Net Sales/QoQ Change % | 0.062136 | 0.062136 | yes |
| time_comparison/week 52/Net Sales/WoW Change % | 0.302103 | 0.302103 | yes |
| time_comparison/week 53/Net Sales/Rolling 4-Week Average | 86,122 | 86,122 | yes |
