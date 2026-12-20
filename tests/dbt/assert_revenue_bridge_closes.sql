-- Blocking: the revenue bridge must close, to the cent, for every quarter pair.
--
-- For each pair, summed over all department x brand rows:
--   1. trips effect + basket value effect = sales change;
--   2. sales change = the quarter-on-quarter change in merchandise sales,
--      recomputed from fct_sales;
--   3. trips and basket value effects = the same decomposition done once on
--      store-wide totals (trips from fct_baskets), so the drill-down rows add
--      up to the headline bridge.
-- Returns one row per quarter pair that fails any check.

with bridge as (
    select
        base_quarter,
        compare_quarter,
        sum(sales_change)        as sales_change,
        sum(trips_effect)        as trips_effect,
        sum(basket_value_effect) as basket_value_effect
    from {{ ref('mart_revenue_bridge') }}
    group by base_quarter, compare_quarter
),

quarter_sales as (
    select d.quarter_number, sum(s.sales_value) as sales
    from {{ ref('fct_sales') }} as s
    inner join {{ ref('dim_date') }} as d on d.date_key = s.business_date
    where {{ is_true('s.is_merch') }}
    group by d.quarter_number
),

quarter_trips as (
    select d.quarter_number, count(*) as trips
    from {{ ref('fct_baskets') }} as b
    inner join {{ ref('dim_date') }} as d on d.date_key = b.business_date
    group by d.quarter_number
),

totals as (
    select q.quarter_number, q.sales, t.trips, q.sales / t.trips as basket_value
    from quarter_sales as q
    inner join quarter_trips as t on t.quarter_number = q.quarter_number
),

expected as (
    select
        a.quarter_number                                                        as base_quarter,
        b.quarter_number                                                        as compare_quarter,
        b.sales - a.sales                                                       as sales_change,
        (b.trips - a.trips) * (a.basket_value + b.basket_value) / 2             as trips_effect,
        (b.basket_value - a.basket_value) * (a.trips + b.trips) / 2             as basket_value_effect
    from totals as a
    inner join totals as b on b.quarter_number = a.quarter_number + 1
)

select
    e.base_quarter,
    e.compare_quarter,
    e.sales_change          as expected_sales_change,
    br.sales_change         as bridge_sales_change,
    e.trips_effect          as expected_trips_effect,
    br.trips_effect         as bridge_trips_effect,
    e.basket_value_effect   as expected_basket_value_effect,
    br.basket_value_effect  as bridge_basket_value_effect
from expected as e
left join bridge as br
    on br.base_quarter = e.base_quarter
   and br.compare_quarter = e.compare_quarter
where br.base_quarter is null
   or abs(br.trips_effect + br.basket_value_effect - br.sales_change) > 0.005
   or abs(br.sales_change - e.sales_change) > 0.005
   or abs(br.trips_effect - e.trips_effect) > 0.005
   or abs(br.basket_value_effect - e.basket_value_effect) > 0.005
