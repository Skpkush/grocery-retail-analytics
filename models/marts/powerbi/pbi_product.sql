-- Power BI table Product (R3-01).
select product_id, department, product_category, product_type, brand
from {{ ref('dim_product') }}
