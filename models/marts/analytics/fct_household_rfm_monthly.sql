{% set window_months = var('rfm_window_months') %}

-- Monthly household RFM snapshot. Grain: one row per household x month-end,
-- from the month of the household's first merchandise trip onwards.
--
-- Each snapshot uses only data up to its own month-end, so a later trip never
-- changes an earlier month (failure test F08):
--   recency_days   days from the last trip on or before the month-end to the
--                  day after it (1 = shopped on the last day of the month);
--   window_trips   merchandise baskets in the {{ window_months }} months ending at the month-end;
--   window_sales   merchandise sales in the same window.
-- A household appears from the month of its first trip, never before.
-- A month whose window starts before the data does (var data_start_date) is
-- incomplete: its rows are kept with is_scored = false and no scores, so a
-- short window is never ranked against full ones.
-- Scores are quintiles within each month (5 = best), with household_id breaking
-- ties as in int_households__rfm_scores; segments come from macros/rfm_segment.sql,
-- the same rules as mart_rfm_segments.

with baskets as (
    select household_id, business_date, sales_value
    from {{ ref('fct_baskets') }}
),

first_trips as (
    select household_id, min(business_date) as first_trip_date
    from baskets
    group by household_id
),

months as (
    select
        min(date_key)          as month_start,
        max(date_key)          as snapshot_date,
        {{ dbt.any_value('month_name') }} as month_name
    from {{ ref('dim_date') }}
    group by month_number
),

grid as (
    select
        m.month_start,
        m.snapshot_date,
        m.month_name,
        f.household_id,
        f.first_trip_date,
        cast({{ add_months('m.month_start', -(window_months - 1)) }} as date) as window_start
    from months as m
    inner join first_trips as f
        on f.first_trip_date <= m.snapshot_date
),

activity as (
    select
        g.snapshot_date,
        g.household_id,
        max(b.business_date)                                                        as last_trip_date,
        count(case when b.business_date >= g.window_start then 1 end)               as window_trips,
        -- Rounded to the cent: a sum of doubles can differ in its last bits from one
        -- run to the next (addition order), which would make an unchanged month look
        -- changed and could reorder tied m_scores. F08 caught this.
        round(coalesce(sum(case when b.business_date >= g.window_start then b.sales_value end), 0), 2)
                                                                                    as window_sales
    from grid as g
    inner join baskets as b
        on b.household_id = g.household_id
       and b.business_date <= g.snapshot_date
    group by g.snapshot_date, g.household_id
),

measured as (
    select
        g.month_start,
        g.snapshot_date,
        g.month_name,
        g.household_id,
        g.first_trip_date,
        g.window_start,
        {{ to_bool("g.window_start >= cast('" ~ var('data_start_date') ~ "' as date)") }} as is_scored,
        a.last_trip_date,
        {{ days_between('a.last_trip_date', 'g.snapshot_date') }} + 1   as recency_days,
        a.window_trips,
        a.window_sales
    from grid as g
    inner join activity as a
        on a.snapshot_date = g.snapshot_date
       and a.household_id = g.household_id
),

scored as (
    select
        *,
        case when {{ is_true('is_scored') }} then ntile(5) over (
            partition by snapshot_date, is_scored order by recency_days desc, household_id) end as r_score,
        case when {{ is_true('is_scored') }} then ntile(5) over (
            partition by snapshot_date, is_scored order by window_trips, household_id) end      as f_score,
        case when {{ is_true('is_scored') }} then ntile(5) over (
            partition by snapshot_date, is_scored order by window_sales, household_id) end      as m_score
    from measured
)

select
    month_start,
    snapshot_date,
    month_name,
    household_id,
    first_trip_date,
    window_start,
    is_scored,
    last_trip_date,
    recency_days,
    window_trips,
    window_sales,
    r_score,
    f_score,
    m_score,
    {{ rfm_segment('r_score', 'f_score', 'm_score') }} as rfm_segment
from scored
