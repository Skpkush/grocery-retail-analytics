-- Power BI table RFM Migration (R3-02, household grain since R3-03): for each scored
-- month-end, each household's segment then and a month earlier. Same logic as
-- mart_rfm_migration, which counts these rows; a data test checks the counts agree.
-- Household grain lets row-level security scope it through Household like the other
-- household facts. Joined to Date on snapshot_date (the snapshot date role).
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
)

select
    m.snapshot_date,
    m.previous_snapshot_date,
    c.household_id,
    coalesce(p.rfm_segment, '0. First trip this month')                     as from_segment,
    c.rfm_segment                                                           as to_segment,
    {{ to_bool("coalesce(p.rfm_segment, '0. First trip this month') = c.rfm_segment") }} as is_unchanged
from scored_months as m
inner join scored as c
    on c.snapshot_date = m.snapshot_date
left join scored as p
    on p.snapshot_date = m.previous_snapshot_date
   and p.household_id = c.household_id
where m.previous_snapshot_date is not null
