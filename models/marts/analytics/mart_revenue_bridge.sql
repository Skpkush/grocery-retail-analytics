-- Revenue bridge: why merchandise sales changed from one quarter to the next.
-- Grain: one row per consecutive quarter pair x department x brand.
--
-- Sales = trips x basket value, where trips are merchandise baskets and basket
-- value is sales per trip. The change between two quarters splits into two
-- effects with the midpoint (Shapley) decomposition, which has no leftover
-- "interaction" term and gives the same answer whichever quarter is the base:
--
--   trips_effect        = (trips_2 - trips_1) x (basket_value_1 + basket_value_2) / 2
--   basket_value_effect = (basket_value_2 - basket_value_1) x (trips_1 + trips_2) / 2
--   trips_effect + basket_value_effect = sales_2 - sales_1, exactly
--
-- Drill-down: a department x brand segment's sales are trips x its spend per
-- trip, and segment spend per trip adds up to basket value. Applying the same
-- formula per segment (with the store-wide trip count) gives rows that sum to
-- the store-wide effects, so the bridge can be cut by department or by own
-- brand (brand = 'Private') and still close. tests/dbt/assert_revenue_bridge_closes.sql
-- checks both, against fct_baskets and fct_sales independently.
--
-- Q3 to Q4 2017 on the full data: +$64,390.19 = trips -$11,908.72 + basket value +$76,298.91.
-- The data covers one calendar year (vars data_start_date / data_end_date), so
-- quarters are numbered 1-4 within it.

with quarter_trips as (
    select
        d.quarter_number,
        {{ dbt.any_value('d.quarter_name') }} as quarter_name,
        cast(count(*) as bigint)   as trips
    from {{ ref('fct_baskets') }} as b
    inner join {{ ref('dim_date') }} as d
        on d.date_key = b.business_date
    group by d.quarter_number
),

segment_sales as (
    select
        d.quarter_number,
        p.department,
        p.brand,
        sum(s.sales_value) as sales
    from {{ ref('fct_sales') }} as s
    inner join {{ ref('dim_product') }} as p
        on p.product_id = s.product_id
    inner join {{ ref('dim_date') }} as d
        on d.date_key = s.business_date
    where {{ is_true('s.is_merch') }}
    group by d.quarter_number, p.department, p.brand
),

quarter_pairs as (
    select
        base.quarter_number     as base_quarter,
        base.quarter_name       as base_quarter_name,
        base.trips              as base_trips,
        compare.quarter_number  as compare_quarter,
        compare.quarter_name    as compare_quarter_name,
        compare.trips           as compare_trips
    from quarter_trips as base
    inner join quarter_trips as compare
        on compare.quarter_number = base.quarter_number + 1
),

segments as (
    select distinct department, brand from segment_sales
),

grid as (
    select
        q.*,
        g.department,
        g.brand,
        coalesce(sb.sales, 0) as base_sales,
        coalesce(sc.sales, 0) as compare_sales
    from quarter_pairs as q
    cross join segments as g
    left join segment_sales as sb
        on sb.quarter_number = q.base_quarter
       and sb.department = g.department
       and sb.brand = g.brand
    left join segment_sales as sc
        on sc.quarter_number = q.compare_quarter
       and sc.department = g.department
       and sc.brand = g.brand
    where sb.sales is not null or sc.sales is not null
)

select
    concat(base_quarter_name, ' to ', compare_quarter_name)              as bridge,
    base_quarter,
    compare_quarter,
    department,
    brand,
    {{ to_bool("brand = 'Private'") }}                                    as is_own_brand,
    base_trips,
    compare_trips,
    base_sales,
    compare_sales,
    base_sales / base_trips                                               as base_spend_per_trip,
    compare_sales / compare_trips                                         as compare_spend_per_trip,
    compare_sales - base_sales                                            as sales_change,
    (compare_trips - base_trips)
        * (base_sales / base_trips + compare_sales / compare_trips) / 2  as trips_effect,
    (compare_sales / compare_trips - base_sales / base_trips)
        * (base_trips + compare_trips) / 2                                as basket_value_effect
from grid
