-- One row per campaign x targeted household.

with source as (
    select * from {{ source('completejourney', 'campaigns') }}
)

select distinct
    cast(campaign_id as {{ string_type() }})  as campaign_id,
    cast(household_id as {{ string_type() }}) as household_id
from source
