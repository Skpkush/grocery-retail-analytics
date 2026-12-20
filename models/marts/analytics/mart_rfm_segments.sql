-- One row per household with merchandise purchases: RFM segment and how much of
-- its spending happens on a loyalty discount (deal segment).

select
    household_id,
    -- BIGINT on both engines (T-SQL DATEDIFF and COUNT return INT): model contract.
    cast(recency_days as bigint)    as recency_days,
    cast(frequency as bigint)       as baskets,
    round(monetary, 2)              as annual_sales,
    round(promo_share, 4)           as promo_share,
    r_score,
    f_score,
    m_score,
    {{ rfm_segment('r_score', 'f_score', 'm_score') }} as rfm_segment,  -- macros/rfm_segment.sql
    case
        when monetary <= 0 or promo_share is null then null
        when promo_share < 0.25 then '1. Full-price (<25% on deal)'
        when promo_share < 0.40 then '2. Balanced (25-40%)'
        when promo_share < 0.55 then '3. Deal-leaning (40-55%)'
        else '4. Deal-dependent (55%+)'
    end                             as deal_segment
from {{ ref('int_households__rfm_scores') }}
