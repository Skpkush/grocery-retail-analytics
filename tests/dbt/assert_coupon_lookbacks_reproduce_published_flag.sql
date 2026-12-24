-- Blocking: the sensitivity model must reproduce the published definition.
-- At {{ var('habitual_lookback_days') }} days, any_product_prior equals mart_coupon_redemptions.is_habitual
-- for every redemption, so the sensitivity tables start from the published
-- number (1,036 habitual of 2,046 scored on the full data) and change one thing
-- at a time. Also checks the two models hold the same redemptions.

select
    coalesce(m.redemption_id, l.redemption_id) as redemption_id,
    m.is_habitual,
    l.any_product_prior_{{ var('habitual_lookback_days') }}d as any_product_prior
from {{ ref('mart_coupon_redemptions') }} as m
full outer join {{ ref('mart_coupon_redemption_lookbacks') }} as l
    on l.redemption_id = m.redemption_id
where m.redemption_id is null
   or l.redemption_id is null
   or m.is_habitual <> l.any_product_prior_{{ var('habitual_lookback_days') }}d
