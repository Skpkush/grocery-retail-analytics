-- One row per product x store x week. The source lists 12,785 keys more than
-- once with different placements: a key counts as promoted if any listing says
-- so, and the lowest placement code is kept.

select
    product_id,
    store_id,
    week,
    min(case when display_location <> '0' then display_location end) as display_location,
    min(case when mailer_location <> '0' then mailer_location end)   as mailer_location,
    {{ any_true("display_location <> '0'") }}                         as on_display,
    {{ any_true("mailer_location <> '0'") }}                          as in_mailer,
    count(*)                                                      as source_rows
from {{ ref('stg_completejourney__promotions') }}
group by product_id, store_id, week
