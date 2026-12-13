-- Blocking: a household is in the monthly snapshot from the month-end of its
-- first merchandise trip onwards, every month, and never before (failure test F08).
-- First trips are recomputed from fct_baskets. Returns each missing or extra
-- household x month.

with first_trips as (
    select household_id, min(business_date) as first_trip_date
    from {{ ref('fct_baskets') }}
    group by household_id
),

month_ends as (
    select max(date_key) as snapshot_date
    from {{ ref('dim_date') }}
    group by month_number
),

expected as (
    select m.snapshot_date, f.household_id
    from month_ends as m
    inner join first_trips as f on f.first_trip_date <= m.snapshot_date
),

actual as (
    select snapshot_date, household_id
    from {{ ref('fct_household_rfm_monthly') }}
)

select snapshot_date, household_id, 'missing' as issue from expected
except
select snapshot_date, household_id, 'missing' from actual
union all
(select snapshot_date, household_id, 'before first trip or unknown' from actual
 except
 select snapshot_date, household_id, 'before first trip or unknown' from expected)
