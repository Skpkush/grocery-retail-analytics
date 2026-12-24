-- One row per source promotion listing. Placement code '0' means "not placed".
-- Duplicate keys are merged later, in int_promotions_deduped.

with source as (
    select * from {{ source('completejourney', 'promotions') }}
)

select
    cast(product_id as {{ string_type() }})       as product_id,
    cast(store_id as {{ string_type() }})         as store_id,
    cast(week as int)                  as week,
    cast(display_location as {{ string_type() }}) as display_location,
    cast(mailer_location as {{ string_type() }})  as mailer_location
from source
