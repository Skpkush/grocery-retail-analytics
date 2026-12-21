-- Power BI table Sales: merchandise transaction lines (R3-01).
-- Direct Lake reads this table in place; the Import model reads its Parquet export.
select
    business_date,
    household_id,
    store_id,
    basket_id,
    product_id,
    units,
    sales_value,
    retail_disc,
    coupon_disc,
    coupon_match_disc,
    gross_sales
from {{ ref('fct_sales') }}
where {{ is_true('is_merch') }}
