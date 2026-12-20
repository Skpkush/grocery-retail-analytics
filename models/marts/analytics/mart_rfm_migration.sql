-- RFM segment migration: how many households moved from each segment to each
-- segment between consecutive scored month-ends.
-- Grain: one row per month-end x from_segment x to_segment.
--
-- Built from fct_household_rfm_monthly. A household scored this month but not
-- last month made its first trip during this month; it enters as
-- from_segment = '0. First trip this month'. Households never leave the
-- snapshot once they have shopped, so there is no exit row.
-- tests/dbt/assert_rfm_migration_balances.sql checks that every month balances:
-- the rows leaving each segment equal last month's count in it, the rows
-- arriving equal this month's count, and entrants equal first trips.

with scored as (
    select snapshot_date, household_id, rfm_segment
    from {{ ref('fct_household_rfm_monthly') }}
    where {{ is_true('is_scored') }}
),

scored_months as (
    select
        snapshot_date,
        lag(snapshot_date) over (order by snapshot_date) as previous_snapshot_date
    from (select distinct snapshot_date from scored) as m
),

moves as (
    select
        m.snapshot_date,
        m.previous_snapshot_date,
        coalesce(p.rfm_segment, '0. First trip this month')   as from_segment,
        c.rfm_segment                                         as to_segment,
        count(*)                                              as households
    from scored_months as m
    inner join scored as c
        on c.snapshot_date = m.snapshot_date
    left join scored as p
        on p.snapshot_date = m.previous_snapshot_date
       and p.household_id = c.household_id
    where m.previous_snapshot_date is not null
    group by m.snapshot_date, m.previous_snapshot_date,
             coalesce(p.rfm_segment, '0. First trip this month'), c.rfm_segment
)

select
    snapshot_date,
    previous_snapshot_date,
    from_segment,
    to_segment,
    {{ to_bool('from_segment = to_segment') }}            as is_unchanged,
    households
from moves
