{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='week',
        on_schema_change='fail'
    )
}}

-- One row per product x store x week with its display and mailer placement.
-- The largest table in the warehouse (built from about 20.9M source rows).
-- Incremental by week: each run reloads the latest loaded week onwards, since
-- the most recent week can still receive listings.
--
-- Empty-target recovery (failure test F01): when the table exists but is empty,
-- for example after a run that landed an empty promotions placeholder, max(week)
-- is NULL and `week >= NULL` would select nothing forever. An empty target
-- therefore reloads every week.

select * from {{ ref('int_promotions__deduped') }}
{% if is_incremental() %}
where (select max(week) from {{ this }}) is null
   or week >= (select max(week) from {{ this }})
{% endif %}
