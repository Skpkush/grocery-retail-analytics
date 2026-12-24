-- Power BI table Promotion Lift (R3-01): results of the Python analysis, published as a
-- seed (python -m retail.export_powerbi --seeds) so Direct Lake can read them too.
select promotion, lift_pct, ci_low_pct, ci_high_pct, product_store_pairs
from {{ ref('analysis_promotion_lift') }}
