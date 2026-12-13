# R1-04: revenue bridge, Q3 to Q4 2017

Model: `models/marts/analytics/mart_revenue_bridge.sql`. Run on the full data on
13 Dec 2026. Every value below comes from that table; the queries are at the end.

## Acceptance test: passed

| | Plan | Warehouse |
|---|---:|---:|
| Q4 minus Q3 merchandise sales | +$64,390.19 | +$64,390.19 |
| Trips effect | −$11,908.72 | −$11,908.72 |
| Basket value effect | +$76,298.91 | +$76,298.91 |

Checked by:

- `tests/dbt/assert_revenue_bridge_closes.sql` (blocking, every quarter pair): the
  effects add up to the sales change, the sales change matches `fct_sales`, and the
  department × brand rows add up to the store-wide decomposition from
  `fct_baskets`. Mutation check: adding $0.01 to one row's trips effect makes it
  fail on the Q3 to Q4 pair.
- `mart_revenue_bridge::test_revenue_bridge_midpoint_decomposition` (dbt unit
  test): a hand-worked six-basket example, including a fuel line that must be
  left out.
- `scripts/control_totals.py`: the three bridge numbers are now control totals
  (23 of 23 match, `control_totals.md`).
- `dbt build --target ci` (142 pass, 0 errors) and the full pytest suite (52
  passed, 2 opt-in full-data tests skipped).

## Method

Sales = trips × basket value (merchandise sales per merchandise basket). The
midpoint decomposition splits the change with no leftover term, and gives the
same answer whichever quarter is taken as the base:

- trips effect = Δ trips × average basket value of the two quarters
- basket value effect = Δ basket value × average trips of the two quarters

| | Q3 2017 | Q4 2017 | Change |
|---|---:|---:|---:|
| Trips (merchandise baskets) | 35,825 | 35,428 | −397 (−1.1%) |
| Basket value | $28.93 | $31.07 | +$2.14 (+7.4%) |
| Merchandise sales | $1,036,272.11 | $1,100,662.30 | +$64,390.19 |

Trips effect: −397 × ($28.93 + $31.07) / 2 = −$11,908.72.
Basket value effect: +$2.14 × (35,825 + 35,428) / 2 = +$76,298.91.

## Drill-down

Each department × brand row uses its own spend per trip with the store-wide trip
count, so the rows sum exactly to the totals above.

### By brand

| Brand | Q3 sales | Q4 sales | Change | Trips effect | Basket value effect |
|---|---:|---:|---:|---:|---:|
| National | $811,120.47 | $866,082.54 | +$54,962.07 | −$9,346.86 | +$64,308.93 |
| Private (own brand) | $225,151.64 | $234,579.76 | +$9,428.12 | −$2,561.86 | +$11,989.98 |
| **Total** | | | **+$64,390.19** | **−$11,908.72** | **+$76,298.91** |

### By department (largest changes; 26 departments in all)

| Department | Q3 sales | Q4 sales | Change | Trips effect | Basket value effect |
|---|---:|---:|---:|---:|---:|
| GROCERY | $570,263.43 | $610,228.58 | +$39,965.15 | −$6,578.79 | +$46,543.94 |
| DRUG GM | $140,876.13 | $165,048.32 | +$24,172.19 | −$1,705.32 | +$25,877.51 |
| PRODUCE | $84,038.15 | $78,747.96 | −$5,290.19 | −$906.86 | −$4,383.33 |
| MEAT-PCKGD | $60,263.35 | $56,125.78 | −$4,137.57 | −$648.38 | −$3,489.19 |
| MEAT | $76,144.59 | $80,128.33 | +$3,983.74 | −$870.86 | +$4,854.60 |
| PASTRY | $16,779.41 | $19,050.23 | +$2,270.82 | −$199.71 | +$2,470.53 |
| FLORAL | $4,213.22 | $5,798.17 | +$1,584.95 | −$55.83 | +$1,640.78 |
| SEAFOOD-PCKGD | $7,826.25 | $9,356.55 | +$1,530.30 | −$95.79 | +$1,626.09 |
| DELI | $39,955.46 | $38,663.25 | −$1,292.21 | −$438.01 | −$854.20 |

## What it shows (descriptive, not causal)

- Trips fell and sales still rose: Q4 had 397 fewer merchandise trips than Q3,
  worth −$11,908.72, but each trip was worth $2.14 more, worth +$76,298.91.
- Grocery (+$39,965.15) and Drug GM (+$24,172.19) together account for
  $64,137.34, about 99.6% of the net change; Produce and packaged meat fell.
- Own brand grew more slowly than national brands: +4.2% against +6.8%, so its
  share of merchandise sales slipped from 21.7% to 21.3%.

The bridge is an accounting identity. It says where the change sits, not why it
happened: Q4 contains Thanksgiving and Christmas, so a seasonal basket mix is the
obvious first explanation to test, and nothing here separates it from anything
else.

## The other quarter pairs (same model)

| Bridge | Change | Trips effect | Basket value effect |
|---|---:|---:|---:|
| Q1 to Q2 2017 | +$19,468.12 | +$39,720.11 | −$20,251.99 |
| Q2 to Q3 2017 | −$4,264.60 | +$5,463.67 | −$9,728.27 |
| Q3 to Q4 2017 | +$64,390.19 | −$11,908.72 | +$76,298.91 |

## Queries

```sql
-- headline
select sum(sales_change), sum(trips_effect), sum(basket_value_effect)
from mart_revenue_bridge where base_quarter = 3;

-- drill-down (swap department for brand)
select department, sum(base_sales), sum(compare_sales), sum(sales_change),
       sum(trips_effect), sum(basket_value_effect)
from mart_revenue_bridge where base_quarter = 3
group by department order by abs(sum(sales_change)) desc;
```
