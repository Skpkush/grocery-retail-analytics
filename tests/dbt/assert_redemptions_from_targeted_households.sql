{{ config(meta={'dq_check': 'Redemptions come from targeted households',
                'description': 'A household can only redeem a coupon from a campaign it received.'}) }}

-- Redemptions by a household the campaign did not target.

select r.*
from {{ ref('fct_coupon_redemptions') }} as r
where not exists (
    select 1 from {{ ref('fct_campaign_targets') }} as t
    where t.campaign_id = r.campaign_id
      and t.household_id = r.household_id
)
