-- Power BI table Basket Affinity (R3-01).
select category_a, category_b, baskets_together, support_pct, confidence_a_to_b_pct, lift
from {{ ref('mart_basket_affinity') }}
