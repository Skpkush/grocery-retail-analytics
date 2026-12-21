# Type 2 history demo (R2-03): DEMO, NOT REAL HISTORY

The 2017 survey was published once. Deliveries 2 and 3 apply invented changes from
`seeds/type2_demo/type2_demo_household_changes.csv` to real households in the CI sample.
Nothing in reports/, the app or Power BI reads this.

Target: `default`. Result: **passed**.

## Versions after each delivery

| Delivery | Households | Versions | Expected | Current versions | dbt nodes (all pass) | OK |
|---|---:|---:|---:|---:|---:|---|
| 1 | 801 | 801 | 801 | 801 | 13 | yes |
| 2 | 802 | 804 | 804 | 802 | 13 | yes |
| 3 | 802 | 806 | 806 | 802 | 13 | yes |
| 3 again | 802 | 806 | 806 | 802 | 13 | yes |

Each build runs the demo's tests: ranges neither overlap nor leave gaps per household
(`dbt_utils.mutually_exclusive_ranges`, gaps not allowed), (household, valid_from) is unique,
every household has one current version, and the as-of join matches every trip to at most one
version (exactly one once the household is surveyed). Replaying delivery 3 adds no version.

## History of the households the demo changes

| Household | valid_from | valid_to | Income | Band | Home | Marital | Size | Change |
|---|---|---|---|---|---|---|---|---|
| 109 | 2017-01-01 | 2017-05-01 | 15-24K | Under 35K | Homeowner | Married | 2 | as published |
| 109 | 2017-05-01 | 2017-09-01 | 25-34K | Under 35K | Homeowner | Married | 2 | DEMO: income 15-24K to 25-34K (band unchanged) |
| 109 | 2017-09-01 | 9999-12-31 | 35-49K | 35-74K | Homeowner | Married | 2 | DEMO: income 25-34K to 35-49K (band Under 35K to 35-74K) |
| 1235 | 2017-05-01 | 9999-12-31 | 50-74K | 35-74K | Renter | Unmarried | 1 | DEMO: first surveyed in delivery 2 |
| 1397 | 2017-01-01 | 2017-05-01 | 35-49K | 35-74K | Renter | Unmarried | 1 | as published |
| 1397 | 2017-05-01 | 9999-12-31 | 35-49K | 35-74K | Renter | Married | 2 | DEMO: married; household of 1 to 2 |
| 492 | 2017-01-01 | 2017-09-01 | 50-74K | 35-74K | Homeowner | Unknown | 2 | as published |
| 492 | 2017-09-01 | 9999-12-31 | 50-74K | 35-74K | Renter | Unknown | 2 | DEMO: homeowner to renter |

## As-of join: each trip takes the version valid on its date

Merchandise lines and sales of households 109 and 1235 by the version in force on the
trip date (valid_from <= business_date < valid_to).

| Household | Band | valid_from | valid_to | Lines | Sales |
|---|---|---|---|---:|---:|
| 109 | Under 35K | 2017-01-01 | 2017-05-01 | 306 | 629.46 |
| 109 | Under 35K | 2017-05-01 | 2017-09-01 | 343 | 931.04 |
| 109 | 35-74K | 2017-09-01 | 9999-12-31 | 236 | 564.72 |
| 1235 | 35-74K | 2017-05-01 | 9999-12-31 | 60 | 240.50 |

Household 1235 has 52 merchandise lines before its first version (2017-05-01): they match no version, as a household not yet surveyed should.
