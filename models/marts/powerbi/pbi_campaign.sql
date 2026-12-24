-- Power BI table Campaign: one row per campaign (R3-01). Filters Campaign Targets
-- and Coupon Redemptions through campaign_id.
select campaign_id, campaign_type, start_date, end_date, duration_days
from {{ ref('dim_campaign') }}
