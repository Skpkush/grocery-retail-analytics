-- Power BI table Campaign Tests (R3-01): difference-in-differences launch effects and
-- placebo tests from the Python analysis, published as a seed.
select campaign_type, test, effect_per_household_week, ci_low, ci_high, p_value, significant
from {{ ref('analysis_campaign_tests') }}
