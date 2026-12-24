-- R2-03 demo: the as-of join gives every trip exactly one version of the
-- household's record. A household's trips before its first version (1235 was
-- first surveyed in delivery 2) match none; no trip may match two.
{{ config(enabled=var('type2_demo', false), tags=['type2_demo']) }}

with versions as (
    select household_id, valid_from, valid_to
    from {{ ref('snap_household_history_demo') }}
),

firsts as (
    select household_id, min(valid_from) as first_valid_from
    from versions
    group by household_id
),

trips as (
    select distinct s.household_id, cast(s.business_date as {{ timestamp_type() }}) as trip_at
    from {{ ref('fct_sales') }} as s
    inner join firsts as f on f.household_id = s.household_id
),

matched as (
    select t.household_id, t.trip_at, count(v.valid_from) as versions_matched
    from trips as t
    left join versions as v
        on v.household_id = t.household_id
        and v.valid_from <= t.trip_at
        and t.trip_at < v.valid_to
    group by t.household_id, t.trip_at
)

select m.household_id, m.trip_at, m.versions_matched
from matched as m
inner join firsts as f on f.household_id = m.household_id
where m.versions_matched > 1
   or (m.versions_matched = 0 and m.trip_at >= f.first_valid_from)
