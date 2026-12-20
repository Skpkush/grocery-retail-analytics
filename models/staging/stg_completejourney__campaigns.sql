-- One row per campaign with its type and date window.

with source as (
    select * from {{ source('completejourney', 'campaign_descriptions') }}
)

select
    cast(campaign_id as {{ string_type() }})                     as campaign_id,
    campaign_type,
    cast(start_date as date)                                     as start_date,
    cast(end_date as date)                                       as end_date,
    {{ days_between('cast(start_date as date)', 'cast(end_date as date)') }} + 1 as duration_days
from source
