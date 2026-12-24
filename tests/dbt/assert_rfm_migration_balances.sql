-- Blocking: every month of the RFM migration must balance (failure test F08).
--
-- For each pair of consecutive scored month-ends (previous -> current):
--   leaving    rows leaving each segment = households in it last month;
--   arriving   rows arriving in each segment = households in it this month;
--   entrants   '0. First trip this month' rows = households whose first trip
--              (recomputed from fct_baskets) falls after last month-end and on
--              or before this one.
-- Returns one row per failing month x segment x check.

with snapshot_counts as (
    select snapshot_date, rfm_segment, count(*) as households
    from {{ ref('fct_household_rfm_monthly') }}
    where {{ is_true('is_scored') }}
    group by snapshot_date, rfm_segment
),

pairs as (
    select distinct snapshot_date, previous_snapshot_date
    from {{ ref('mart_rfm_migration') }}
),

leaving as (
    select previous_snapshot_date as snapshot_date, from_segment as rfm_segment, sum(households) as households
    from {{ ref('mart_rfm_migration') }}
    where from_segment <> '0. First trip this month'
    group by previous_snapshot_date, from_segment
),

arriving as (
    select snapshot_date, to_segment as rfm_segment, sum(households) as households
    from {{ ref('mart_rfm_migration') }}
    group by snapshot_date, to_segment
),

leaving_check as (
    select 'leaving' as check_name, p.previous_snapshot_date as snapshot_date, s.rfm_segment,
           coalesce(s.households, 0) as expected, coalesce(l.households, 0) as actual
    from pairs as p
    inner join snapshot_counts as s on s.snapshot_date = p.previous_snapshot_date
    left join leaving as l on l.snapshot_date = s.snapshot_date and l.rfm_segment = s.rfm_segment
    union all
    select 'leaving', l.snapshot_date, l.rfm_segment, 0, l.households
    from leaving as l
    left join snapshot_counts as s on s.snapshot_date = l.snapshot_date and s.rfm_segment = l.rfm_segment
    where s.snapshot_date is null
),

arriving_check as (
    select 'arriving' as check_name, p.snapshot_date, s.rfm_segment,
           coalesce(s.households, 0) as expected, coalesce(a.households, 0) as actual
    from pairs as p
    inner join snapshot_counts as s on s.snapshot_date = p.snapshot_date
    left join arriving as a on a.snapshot_date = s.snapshot_date and a.rfm_segment = s.rfm_segment
    union all
    select 'arriving', a.snapshot_date, a.rfm_segment, 0, a.households
    from arriving as a
    left join snapshot_counts as s on s.snapshot_date = a.snapshot_date and s.rfm_segment = a.rfm_segment
    where s.snapshot_date is null
),

first_trips as (
    select household_id, min(business_date) as first_trip_date
    from {{ ref('fct_baskets') }}
    group by household_id
),

-- Joins, not scalar subqueries: dbt wraps a test in a CTE, and Fabric cannot see one
-- of its CTEs from a subquery there (R2-07).
entrants_expected as (
    select p.snapshot_date, p.previous_snapshot_date, count(f.household_id) as households
    from pairs as p
    left join first_trips as f
        on f.first_trip_date > p.previous_snapshot_date
        and f.first_trip_date <= p.snapshot_date
    group by p.snapshot_date, p.previous_snapshot_date
),

entrants_actual as (
    select snapshot_date, sum(households) as households
    from {{ ref('mart_rfm_migration') }}
    where from_segment = '0. First trip this month'
    group by snapshot_date
),

entrants_check as (
    select
        'entrants' as check_name,
        e.snapshot_date,
        '0. First trip this month' as rfm_segment,
        e.households                as expected,
        coalesce(a.households, 0)   as actual
    from entrants_expected as e
    left join entrants_actual as a on a.snapshot_date = e.snapshot_date
)

select * from leaving_check where expected <> actual
union all
select * from arriving_check where expected <> actual
union all
select * from entrants_check where expected <> actual
