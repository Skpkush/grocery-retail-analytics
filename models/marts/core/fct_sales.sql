{{
    config(
        materialized='incremental',
        incremental_strategy='replace_window',
        window_column='business_date',
        window_lookback_days=var('incremental_lookback_days'),
        on_schema_change='fail'
    )
}}

-- One row per transaction line with a known product. Grain: transaction line.
--
-- Incremental strategy (macros/replace_window.sql): the source has no
-- line-level ID (identical lines are legitimate), so rows cannot be upserted
-- one at a time. Each run replaces whole trading days instead: every line dated
-- on or after (latest date already loaded - lookback days) is deleted from the
-- table and the source lines for those days are inserted again.
--   * Late-arriving lines inside the lookback window are picked up without
--     creating duplicates, and a rerun of the same delivery changes nothing (F03).
--   * A day withdrawn from a replacement delivery is cleared, because the
--     window, not the new rows, decides which days are deleted (F05).
--   * An empty target reloads every day (F01).
-- An incremental run cannot see corrections older than the window (F04). They need a
-- full refresh: the default for releases on Fabric, --full-refresh on DuckDB.

with lines as (
    select * from {{ ref('int_transactions__enriched') }}
    where {{ is_false('is_orphan_product') }}
    {% if is_incremental() %}
      and {{ incremental_window_filter(this) }}
    {% endif %}
)

select
    business_date,
    household_id,
    store_id,
    basket_id,
    product_id,
    -- Fuel quantity is gallons or an odometer reading; NULL keeps it out of unit metrics.
    case when {{ is_true('is_fuel') }} then null else quantity end as units,
    sales_value,
    retail_disc,
    coupon_disc,
    coupon_match_disc,
    -- Shelf price before the loyalty and retailer coupon-match discounts.
    -- Manufacturer coupons (coupon_disc) are funded by the manufacturer.
    sales_value + retail_disc + coupon_match_disc         as gross_sales,
    is_fuel,
    is_non_merch,
    {{ to_bool(is_false('is_fuel') ~ ' and ' ~ is_false('is_non_merch')) }} as is_merch
from lines
