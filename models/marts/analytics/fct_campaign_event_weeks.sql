-- Weekly spend around each campaign launch, for the event-study chart (R1-08).
-- Grain: one row per campaign x household x week relative to launch.
--
-- Same campaigns and households as fct_campaign_spend_panel (treated = targeted
-- by the campaign, control = never targeted by any campaign). Week k covers the
-- 7 days from launch + 7k, so:
--   k = -{{ 2 * var('did_pre_weeks') }} to -{{ var('did_pre_weeks') + 1 }}  the placebo window
--   k = -{{ var('did_pre_weeks') }} to -1   the pre window (the reference in the event study)
--   k = 0 to {{ var('event_study_post_weeks') - 1 }}     full weeks of the campaign window, cut at the
--                     campaign end and the end of the data
-- The pre and placebo weeks tile the panel's pre and placebo windows exactly; the
-- panel's post window may end in a partial week, which is left out here.
-- weekly_spend is merchandise sales in the week, 0 when the household bought nothing.

{% set pre_weeks = var('did_pre_weeks') %}

with campaigns as (
    select
        c.campaign_id,
        c.campaign_type,
        c.start_date,
        least(c.end_date, cast('{{ var("data_end_date") }}' as date)) as end_date
    from {{ ref('dim_campaign') }} as c
    where c.campaign_id in (select distinct campaign_id from {{ ref('fct_campaign_spend_panel') }})
),

weeks as (
    select
        c.campaign_id,
        c.campaign_type,
        k.k                                                         as event_week,
        cast(c.start_date + to_days(cast(7 * k.k as integer)) as date)     as week_start,
        cast(c.start_date + to_days(cast(7 * k.k + 6 as integer)) as date) as week_end
    from campaigns as c
    cross join range(-{{ 2 * pre_weeks }}, {{ var('event_study_post_weeks') }}) as k(k)
    where k.k < 0
       or c.start_date + to_days(cast(7 * k.k + 6 as integer)) <= c.end_date
),

households as (
    select distinct campaign_id, household_id, treated
    from {{ ref('fct_campaign_spend_panel') }}
),

daily_spend as (
    select household_id, business_date, sum(sales_value) as sales
    from {{ ref('fct_sales') }}
    where is_merch
    group by household_id, business_date
),

week_spend as (
    select w.campaign_id, w.event_week, d.household_id, sum(d.sales) as sales
    from weeks as w
    inner join daily_spend as d
        on d.business_date between w.week_start and w.week_end
    group by w.campaign_id, w.event_week, d.household_id
)

select
    w.campaign_id,
    w.campaign_type,
    h.household_id,
    h.treated,
    w.event_week,
    case
        when w.event_week < -{{ pre_weeks }} then 'placebo_pre'
        when w.event_week < 0 then 'pre'
        else 'post'
    end                                 as period,
    w.week_start,
    w.week_end,
    coalesce(s.sales, 0)                as weekly_spend
from weeks as w
inner join households as h
    on h.campaign_id = w.campaign_id
left join week_spend as s
    on s.campaign_id = w.campaign_id
   and s.event_week = w.event_week
   and s.household_id = h.household_id
