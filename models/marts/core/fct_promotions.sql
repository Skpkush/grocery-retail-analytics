{{
    config(
        materialized='incremental',
        incremental_strategy='replace_window',
        window_column='week',
        on_schema_change='fail'
    )
}}

-- One row per product x store x week with its display and mailer placement.
-- The largest table in the warehouse (built from about 20.9M source rows).
-- Incremental by week (strategy: macros/replace_window.sql). Each run replaces
-- the latest loaded week onwards, since the most recent week can still receive
-- listings. Every week in that window is cleared first, so a week withdrawn
-- from a replacement delivery disappears (failure test F05), and an empty
-- target reloads every week (F01). A correction to an earlier week needs a
-- full refresh (F04): the default for releases on Fabric, --full-refresh on DuckDB.

select * from {{ ref('int_promotions__deduped') }}
{% if is_incremental() %}
where {{ incremental_window_filter(this) }}
{% endif %}
