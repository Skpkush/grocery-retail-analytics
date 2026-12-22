{{ config(meta={'dq_check': 'Required transaction fields are present',
                'description': 'A line with a missing or blank field cannot be placed or valued.'}) }}

-- F06: transaction lines with a required field missing (NULL) or blank. Any such line blocks the
-- build. It reads staging, not fct_sales, so it sees every delivered line: quarantined lines
-- and lines older than the incremental window too. A sum skips NULL on both sides, so the
-- reconciliation tests cannot notice a missing amount.

{%- set text_fields = ['household_id', 'store_id', 'basket_id', 'product_id'] %}
{%- set other_fields = ['quantity', 'sales_value', 'retail_disc', 'coupon_disc', 'coupon_match_disc',
                        'source_week', 'transaction_timestamp_utc'] %}

select *
from (
    select
        household_id, store_id, basket_id, product_id, transaction_timestamp_utc,
        case
        {%- for field in text_fields %}
            when {{ field }} is null or trim({{ field }}) = '' then '{{ field }}'
        {%- endfor %}
        {%- for field in other_fields %}
            when {{ field }} is null then '{{ field }}'
        {%- endfor %}
        end as missing_field
    from {{ ref('stg_completejourney__transactions') }}
) as checked
where missing_field is not null
