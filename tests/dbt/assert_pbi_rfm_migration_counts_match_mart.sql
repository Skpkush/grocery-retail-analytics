-- Blocking: the household-grain Power BI migration table (R3-03) counts to the same
-- households per month-end x from_segment x to_segment as mart_rfm_migration.
-- Returns one row per cell that differs or exists on one side only.
with counted as (
    select snapshot_date, from_segment, to_segment, count(*) as households
    from {{ ref('pbi_rfm_migration') }}
    group by snapshot_date, from_segment, to_segment
)

select
    coalesce(c.snapshot_date, m.snapshot_date) as snapshot_date,
    coalesce(c.from_segment, m.from_segment)   as from_segment,
    coalesce(c.to_segment, m.to_segment)       as to_segment,
    c.households                               as pbi_households,
    m.households                               as mart_households
from counted as c
full outer join {{ ref('mart_rfm_migration') }} as m
    on  m.snapshot_date = c.snapshot_date
    and m.from_segment = c.from_segment
    and m.to_segment = c.to_segment
where c.households is null or m.households is null or c.households <> m.households
