-- DEMO (R2-03), NOT REAL HISTORY. The household survey as a supplier would
-- deliver it in delivery number var('type2_demo_delivery'):
--   delivery 1 (2017-01-01): the survey as published, 801 households;
--   deliveries 2 and 3: the invented changes in seeds/type2_demo/.
-- snapshots/household_history_demo.yml records each delivery as Type 2 history.
-- Enabled only with --vars '{type2_demo: true}'; run it with scripts/type2_demo.py.

{% set delivery = var('type2_demo_delivery') | int %}

with published as (
    select
        household_id,
        age,
        income,
        home_ownership,
        marital_status,
        household_size,
        household_comp,
        kids_count,
        1                                               as delivery,
        cast('{{ var("data_start_date") }}' as date)    as delivered_at,
        cast('as published' as {{ string_type() }})     as change_note
    from {{ ref('stg_completejourney__households') }}
),

changes as (
    select
        cast(household_id as {{ string_type() }})       as household_id,
        age,
        income,
        coalesce(home_ownership, 'Unknown')             as home_ownership,
        coalesce(marital_status, 'Unknown')             as marital_status,
        household_size,
        household_comp,
        kids_count,
        delivery,
        cast(delivered_at as date)                      as delivered_at,
        change_note
    from {{ ref('type2_demo_household_changes') }}
    where delivery <= {{ delivery }}
),

latest as (
    select
        *,
        row_number() over (partition by household_id order by delivery desc) as version_rank
    from (
        select * from published
        union all
        select * from changes
    ) as deliveries
)

select
    household_id,
    age,
    income,
    case
        when income in ('Under 15K', '15-24K', '25-34K') then 'Under 35K'
        when income in ('35-49K', '50-74K') then '35-74K'
        when income in ('75-99K', '100-124K') then '75-124K'
        else '125K+'
    end                                                 as income_band,
    home_ownership,
    marital_status,
    household_size,
    household_comp,
    kids_count,
    delivery                                            as delivered_in,
    cast(delivered_at as {{ timestamp_type() }})        as updated_at,
    change_note,
    cast('DEMO: invented changes on top of the published 2017 survey' as {{ string_type() }}) as history_label
from latest
where version_rank = 1
