-- One row per product. Blank categories become UNCATEGORIZED so they still group.

with source as (
    select * from {{ source('completejourney', 'products') }}
)

select
    cast(product_id as {{ string_type() }})                              as product_id,
    cast(manufacturer_id as {{ string_type() }})                         as manufacturer_id,
    trim(department)                                                     as department,
    brand,
    coalesce(nullif(trim(product_category), ''), 'UNCATEGORIZED')        as product_category,
    coalesce(nullif(trim(product_type), ''), 'UNCATEGORIZED')            as product_type,
    nullif(trim(package_size), '')                                       as package_size,
    -- Fuel lines record gallons or odometer readings in quantity.
    coalesce({{ to_bool("product_type like 'GASOLINE%'") }}, {{ bool_literal(false) }}) as is_fuel,
    -- Gift card activations are a liability, not revenue; coupon, postal and
    -- charity lines are not merchandise either.
    coalesce(
        {{ to_bool("product_type like '%GIFT CARD%'
        or department in ('COUPON', 'POSTAL CENTER', 'CHARITABLE CONT')") }},
        {{ bool_literal(false) }}
    )                                                                    as is_non_merch
from source
