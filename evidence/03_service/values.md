# The published report's numbers against SQL

**170 of 170 values match** (relative tolerance 1e-06), and 14 of 14 page headlines read the same as in Power BI Desktop.

Asked from the Direct Lake model in the Fabric service on 2026-12-23 03:46 UTC, by `scripts/service_check.py`. SQL values are recomputed from the DuckDB build.

| Check | Fabric service | SQL (DuckDB) | Match |
| --- | ---: | ---: | :---: |
| bridge/Q2 2017/total/Basket Value Effect | -20,252 | -20,252 | yes |
| bridge/Q2 2017/total/Trips Effect | 39,720 | 39,720 | yes |
| bridge/Q4 2017/DRUG GM/Basket Value Effect | 25,878 | 25,878 | yes |
| bridge/Q4 2017/DRUG GM/Trips Effect | -1,705 | -1,705 | yes |
| bridge/Q4 2017/GROCERY/Basket Value Effect | 46,544 | 46,544 | yes |
| bridge/Q4 2017/GROCERY/Trips Effect | -6,579 | -6,579 | yes |
| bridge/Q4 2017/MEAT/Basket Value Effect | 4,855 | 4,855 | yes |
| bridge/Q4 2017/MEAT/Trips Effect | -870.855787 | -870.855787 | yes |
| bridge/Q4 2017/PRODUCE/Basket Value Effect | -4,383 | -4,383 | yes |
| bridge/Q4 2017/PRODUCE/Trips Effect | -906.858517 | -906.858517 | yes |
| bridge/Q4 2017/own brand/Basket Value Effect | 11,990 | 11,990 | yes |
| bridge/Q4 2017/own brand/Sales Change | 9,428 | 9,428 | yes |
| bridge/Q4 2017/own brand/Trips Effect | -2,562 | -2,562 | yes |
| bridge/Q4 2017/total/Basket Value Effect | 76,299 | 76,299 | yes |
| bridge/Q4 2017/total/Sales Change | 64,390 | 64,390 | yes |
| bridge/Q4 2017/total/Trips Effect | -11,909 | -11,909 | yes |
| campaign/Type A/Launch Effect | -0.180000 | -0.180000 | yes |
| campaign/Type A/Placebo Check is Fails | 1 | 1 | yes |
| campaign/Type A/Placebo Effect | -2.750000 | -2.750000 | yes |
| campaign/Type B/Launch Effect | -0.620000 | -0.620000 | yes |
| campaign/Type B/Placebo Check is Fails | 1 | 1 | yes |
| campaign/Type B/Placebo Effect | -2.780000 | -2.780000 | yes |
| campaign/Type C/Launch Effect | 3.120000 | 3.120000 | yes |
| campaign/Type C/Placebo Check is Fails | 1 | 1 | yes |
| campaign/Type C/Placebo Effect | -5.260000 | -5.260000 | yes |
| deal_segment/1. Full-price (<25% on deal)/Households | 106 | 106 | yes |
| deal_segment/1. Full-price (<25% on deal)/Segment Sales Share % | 0.017738 | 0.017738 | yes |
| deal_segment/2. Balanced (25-40%)/Households | 562 | 562 | yes |
| deal_segment/2. Balanced (25-40%)/Segment Sales Share % | 0.244889 | 0.244889 | yes |
| deal_segment/3. Deal-leaning (40-55%)/Households | 1,200 | 1,200 | yes |
| deal_segment/3. Deal-leaning (40-55%)/Segment Sales Share % | 0.516551 | 0.516551 | yes |
| deal_segment/4. Deal-dependent (55%+)/Households | 599 | 599 | yes |
| deal_segment/4. Deal-dependent (55%+)/Segment Sales Share % | 0.220822 | 0.220822 | yes |
| department/DRUG GM/Discount Rate % | 0.090093 | 0.090093 | yes |
| department/DRUG GM/Net Sales | 596,827 | 596,827 | yes |
| department/DRUG GM/Private Label Share % | 0.096708 | 0.096708 | yes |
| department/DRUG GM/Product Penetration % | 0.973674 | 0.973674 | yes |
| department/GROCERY/Discount Rate % | 0.164933 | 0.164933 | yes |
| department/GROCERY/Net Sales | 2,316,394 | 2,316,394 | yes |
| department/GROCERY/Private Label Share % | 0.270921 | 0.270921 | yes |
| department/GROCERY/Product Penetration % | 0.995545 | 0.995545 | yes |
| department/MEAT/Discount Rate % | 0.250014 | 0.250014 | yes |
| department/MEAT/Net Sales | 308,575 | 308,575 | yes |
| department/MEAT/Private Label Share % | 0.048706 | 0.048706 | yes |
| department/MEAT/Product Penetration % | 0.880923 | 0.880923 | yes |
| department/PRODUCE/Discount Rate % | 0.115262 | 0.115262 | yes |
| department/PRODUCE/Net Sales | 322,859 | 322,859 | yes |
| department/PRODUCE/Private Label Share % | 0.133698 | 0.133698 | yes |
| department/PRODUCE/Product Penetration % | 0.951802 | 0.951802 | yes |
| department_change/Q4 2017/AUTOMOTIVE | 57.070000 | 57.070000 | yes |
| department_change/Q4 2017/CHEF SHOPPE | -275.710000 | -275.710000 | yes |
| department_change/Q4 2017/CNTRL/STORE SUP | 24.950000 | 24.950000 | yes |
| department_change/Q4 2017/COSMETICS | 913.410000 | 913.410000 | yes |
| department_change/Q4 2017/DELI | -1,292 | -1,292 | yes |
| department_change/Q4 2017/DRUG GM | 24,172 | 24,172 | yes |
| department_change/Q4 2017/ELECT &PLUMBING | -1 | -1 | yes |
| department_change/Q4 2017/FLORAL | 1,585 | 1,585 | yes |
| department_change/Q4 2017/FROZEN GROCERY | 92.600000 | 92.600000 | yes |
| department_change/Q4 2017/GARDEN CENTER | 192.180000 | 192.180000 | yes |
| department_change/Q4 2017/GM MERCH EXP | -4.140000 | -4.140000 | yes |
| department_change/Q4 2017/GROCERY | 39,965 | 39,965 | yes |
| department_change/Q4 2017/MEAT | 3,984 | 3,984 | yes |
| department_change/Q4 2017/MEAT-PCKGD | -4,138 | -4,138 | yes |
| department_change/Q4 2017/MISCELLANEOUS | 129.160000 | 129.160000 | yes |
| department_change/Q4 2017/NUTRITION | -76.400000 | -76.400000 | yes |
| department_change/Q4 2017/PASTRY | 2,271 | 2,271 | yes |
| department_change/Q4 2017/PHOTO & VIDEO | 7.680000 | 7.680000 | yes |
| department_change/Q4 2017/PROD-WHS SALES | -1.560000 | -1.560000 | yes |
| department_change/Q4 2017/PRODUCE | -5,290 | -5,290 | yes |
| department_change/Q4 2017/RESTAURANT | -27.440000 | -27.440000 | yes |
| department_change/Q4 2017/SALAD BAR | 247.630000 | 247.630000 | yes |
| department_change/Q4 2017/SEAFOOD | -438.240000 | -438.240000 | yes |
| department_change/Q4 2017/SEAFOOD-PCKGD | 1,530 | 1,530 | yes |
| department_change/Q4 2017/SPIRITS | 572.320000 | 572.320000 | yes |
| department_change/Q4 2017/TRAVEL & LEISURE | 190.500000 | 190.500000 | yes |
| habitual_by_type/Type A | 0.545401 | 0.545401 | yes |
| habitual_by_type/Type B | 0.336667 | 0.336667 | yes |
| habitual_by_type/Type C | 0.262295 | 0.262295 | yes |
| migration/December 2017/1. Champions/Stayed % | 0.684783 | 0.684783 | yes |
| migration/December 2017/3. At risk/Moved In % | 0.768340 | 0.768340 | yes |
| migration/December 2017/3. At risk/from 1. Champions | 48 | 48 | yes |
| migration/December 2017/3. At risk/from 2. Loyal | 128 | 128 | yes |
| migration/December 2017/3. At risk/from 3. At risk | 60 | 60 | yes |
| migration/December 2017/3. At risk/from 4. New / occasional | 9 | 9 | yes |
| migration/December 2017/3. At risk/from 5. Lapsed | 8 | 8 | yes |
| migration/December 2017/3. At risk/from 6. Needs attention | 6 | 6 | yes |
| migration/December 2017/all/Migrating Households | 2,467 | 2,467 | yes |
| migration/September 2017/3. At risk/Migrating Households | 271 | 271 | yes |
| partial_week/Rolling 4-Week Sales/week 5 | 78,641 | 78,641 | yes |
| partial_week/Rolling 4-Week Sales/week 53 | 86,122 | 86,122 | yes |
| partial_week/WoW Growth %/week 3 | -0.112372 | -0.112372 | yes |
| partial_week/WoW Growth %/week 53 | -0.274031 | -0.274031 | yes |
| partial_week/weeks with Rolling 4-Week Sales | 49 | 49 | yes |
| partial_week/weeks with WoW Growth % | 51 | 51 | yes |
| prior_segment_share/December 2017/3. At risk/from 1. Champions | 0.185328 | 0.185328 | yes |
| prior_segment_share/December 2017/3. At risk/from 2. Loyal | 0.494208 | 0.494208 | yes |
| prior_segment_share/December 2017/3. At risk/from 3. At risk | 0.231660 | 0.231660 | yes |
| prior_segment_share/December 2017/3. At risk/from 4. New / occasional | 0.034749 | 0.034749 | yes |
| prior_segment_share/December 2017/3. At risk/from 5. Lapsed | 0.030888 | 0.030888 | yes |
| prior_segment_share/December 2017/3. At risk/from 6. Needs attention | 0.023166 | 0.023166 | yes |
| promotion_lift/Display + mailer | 2.248000 | 2.248000 | yes |
| promotion_lift/Display only | 1.292000 | 1.292000 | yes |
| promotion_lift/Mailer only | 1.311000 | 1.311000 | yes |
| q4/Avg Basket QoQ % | 0.074038 | 0.074038 | yes |
| q4/Net Sales | 1,100,662 | 1,100,662 | yes |
| q4/Net Sales QoQ % | 0.062136 | 0.062136 | yes |
| redesign/1. Champions/Segment Household Share % | 0.207945 | 0.207945 | yes |
| redesign/2. Loyal/Segment Household Share % | 0.262667 | 0.262667 | yes |
| redesign/3. At risk/Segment Household Share % | 0.128901 | 0.128901 | yes |
| redesign/4. New / occasional/Segment Household Share % | 0.066883 | 0.066883 | yes |
| redesign/5. Lapsed/Segment Household Share % | 0.271585 | 0.271585 | yes |
| redesign/6. Needs attention/Segment Household Share % | 0.062019 | 0.062019 | yes |
| redesign/Q2 2017/Households QoQ % | 0.010577 | 0.010577 | yes |
| redesign/Q3 2017/Households QoQ % | 0.009594 | 0.009594 | yes |
| redesign/Q4 2017/Households QoQ % | 0.002160 | 0.002160 | yes |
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
| store/2017/all/Sales in Stores with 30+ Households % | 0.972976 | 0.972976 | yes |
| store/2017/all/Stores with 30+ Households | 107 | 107 | yes |
| store/2017/all/Stores with Sales | 433 | 433 | yes |
| store/Q4 2017/292/Avg Basket Value | 32.811431 | 32.811431 | yes |
| store/Q4 2017/292/Households | 89 | 89 | yes |
| store/Q4 2017/292/Net Sales | 19,031 | 19,031 | yes |
| store/Q4 2017/292/Net Sales QoQ % | -0.070990 | -0.070990 | yes |
| store/Q4 2017/292/Store Sales Share % | 0.017290 | 0.017290 | yes |
| store/Q4 2017/367/Avg Basket Value | 39.115854 | 39.115854 | yes |
| store/Q4 2017/367/Households | 116 | 116 | yes |
| store/Q4 2017/367/Net Sales | 34,344 | 34,344 | yes |
| store/Q4 2017/367/Net Sales QoQ % | 0.074072 | 0.074072 | yes |
| store/Q4 2017/367/Store Sales Share % | 0.031203 | 0.031203 | yes |
| store/Q4 2017/406/Avg Basket Value | 44.809070 | 44.809070 | yes |
| store/Q4 2017/406/Households | 47 | 47 | yes |
| store/Q4 2017/406/Net Sales | 25,048 | 25,048 | yes |
| store/Q4 2017/406/Net Sales QoQ % | 0.056209 | 0.056209 | yes |
| store/Q4 2017/406/Store Sales Share % | 0.022757 | 0.022757 | yes |
| store/Q4 2017/all/Sales in Stores with 30+ Households % | 0.914847 | 0.914847 | yes |
| store/Q4 2017/all/Stores with 30+ Households | 96 | 96 | yes |
| store/Q4 2017/all/Stores with Sales | 248 | 248 | yes |
| time_comparison/December/Net Sales/MoM Change % | 0.094879 | 0.094879 | yes |
| time_comparison/December/Net Sales/Prior Month | 355,434 | 355,434 | yes |
| time_comparison/November/Net Sales/Quarter to Date | 711,505 | 711,505 | yes |
| time_comparison/Q3 2017/Net Sales/Year to Date | 3,097,877 | 3,097,877 | yes |
| time_comparison/Q4 2017/Avg Basket Value/QoQ Change % | 0.074038 | 0.074038 | yes |
| time_comparison/Q4 2017/Net Sales/Prior Quarter | 1,036,272 | 1,036,272 | yes |
| time_comparison/Q4 2017/Net Sales/QoQ Change % | 0.062136 | 0.062136 | yes |
| time_comparison/week 52/Net Sales/WoW Change % | 0.302103 | 0.302103 | yes |
| time_comparison/week 53/Net Sales/Rolling 4-Week Average | 86,122 | 86,122 | yes |
| total/Avg Basket Value | 29.738913 | 29.738913 | yes |
| total/Baskets | 141,180 | 141,180 | yes |
| total/Baskets per Household | 57.227402 | 57.227402 | yes |
| total/Discount Rate % | 0.157324 | 0.157324 | yes |
| total/Habitual Redemption % | 0.506354 | 0.506354 | yes |
| total/Habitual Redemptions | 1,036 | 1,036 | yes |
| total/Households | 2,467 | 2,467 | yes |
| total/Net Sales | 4,198,540 | 4,198,540 | yes |
| total/Private Label Share % | 0.215585 | 0.215585 | yes |
| total/Promo Sales Share % | 0.468330 | 0.468330 | yes |
| total/Repeat Household Rate % | 0.987434 | 0.987434 | yes |
| total/Scored Redemptions | 2,046 | 2,046 | yes |
| total/Top 10% Household Share | 0.341765 | 0.341765 | yes |

## Headlines

| Headline | Fabric service | Same as Desktop |
| --- | --- | :---: |
| customers | Champions are 20.8% of households and 45.7% of sales. At-risk households still hold 13.4%. | yes |
| department/GROCERY | Grocery: $2.32M in sales, 55.2% of all sales. | yes |
| drivers/Q2 2017 | Spend per trip took away $20.3K; the number of trips added $39.7K. Produce rose $6.9K, Grocery fell $7.0K. | yes |
| drivers/Q3 2017 | Spend per trip took away $9.7K; the number of trips added $5.5K. Grocery rose $5.8K, Drug GM fell $7.1K. | yes |
| drivers/Q4 2017 | Spend per trip added $76.3K; the number of trips took away $11.9K. Grocery rose $40.0K, Produce fell $5.3K. | yes |
| overview/Q2 2017 | Q2 2017 sales rose 1.9% to $1.04M: 3.9% more trips, 1.9% less spent on each. | yes |
| overview/Q3 2017 | Q3 2017 sales fell 0.4% to $1.04M: 0.5% more trips, 0.9% less spent on each. | yes |
| overview/Q4 2017 | Q4 2017 sales rose 6.2% to $1.10M: 1.1% fewer trips, 7.4% more spent on each. | yes |
| products | Grocery brings in 55.2% of sales. Soft drinks is the largest category, at $182.1K. | yes |
| promotions | Products sold more in promoted weeks. Campaign effects can't be read: 3 of 3 campaign types fail the placebo check. | yes |
| segment/At risk, Q4 2017 | At risk: 259 households, and 76.8% of them arrived during the month. | yes |
| stores/Q2 2017 | 91 of 267 stores had 30 or more panel households, and they took 90.8% of sales. | yes |
| stores/Q3 2017 | 92 of 278 stores had 30 or more panel households, and they took 91.2% of sales. | yes |
| stores/Q4 2017 | 96 of 248 stores had 30 or more panel households, and they took 91.5% of sales. | yes |
