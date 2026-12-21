-- Power BI table Coupon Redemptions (R3-01). Date role: redemption_date.
select
    redemption_id, household_id, coupon_upc, campaign_id, campaign_type,
    redemption_date, is_scored, is_habitual
from {{ ref('mart_coupon_redemptions') }}
