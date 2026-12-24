-- Power BI table Store (R3-03): one row per store with merchandise sales. The source has no
-- store attributes beyond the id, so the table carries a label and the first and last
-- trading day. Row-level security filters this table; it filters Sales.
select
    store_id,
    concat('Store ', store_id)         as store_name,
    min(business_date)                 as first_business_date,
    max(business_date)                 as last_business_date
from {{ ref('fct_sales') }}
where {{ is_true('is_merch') }}
group by store_id
