{% set windows = var('coupon_lookback_windows') %}
{% set longest = windows | max %}

-- Coupon redemptions under several "habitual" definitions, for the sensitivity
-- analysis in reports/sensitivity.md (src/retail/sensitivity.py).
-- Grain: one row per coupon redemption (same rows and ids as mart_coupon_redemptions,
-- which keeps the published 56-day definition unchanged).
--
-- Two definitions, each over look-back windows of {{ windows | join(', ') }} days
-- (var coupon_lookback_windows), always counting the days before the redemption day:
--   any_product_prior_Nd   the household bought any product the coupon covers
--                          (the published definition at 56 days);
--   same_product_prior_Nd  the household bought the product it actually redeemed
--                          the coupon on. The redemption record names no product,
--                          so the redeemed product is a covered product the
--                          household bought on the redemption day with a
--                          manufacturer coupon discount (coupon_disc > 0). Null
--                          when no such line exists (product_match = 'no match').
-- in_common_cohort marks redemptions with at least {{ longest }} days of history, so
-- every window is compared on the same redemptions.
-- coupon_breadth is the number of distinct products the coupon covers: a coupon
-- covering thousands of products makes "bought any covered product" close to
-- certain, which the breadth table in the report shows.

with redemptions as (
    select redemption_id, household_id, coupon_upc, campaign_id, campaign_type, redemption_date
    from {{ ref('mart_coupon_redemptions') }}
),

covered as (
    select distinct coupon_upc, campaign_id, product_id
    from {{ ref('stg_completejourney__coupons') }}
),

breadth as (
    select coupon_upc, campaign_id, count(*) as coupon_breadth
    from covered
    group by coupon_upc, campaign_id
),

redeemed_products as (
    select distinct r.redemption_id, s.product_id
    from redemptions as r
    inner join covered as c
        on c.coupon_upc = r.coupon_upc
       and c.campaign_id = r.campaign_id
    inner join {{ ref('fct_sales') }} as s
        on s.household_id = r.household_id
       and s.business_date = r.redemption_date
       and s.product_id = c.product_id
       and s.coupon_disc > 0
),

match_counts as (
    select redemption_id, count(*) as matched_products
    from redeemed_products
    group by redemption_id
),

any_product_prior as (
    select r.redemption_id, min({{ days_between('s.business_date', 'r.redemption_date') }}) as days_since_covered_purchase
    from redemptions as r
    inner join covered as c
        on c.coupon_upc = r.coupon_upc
       and c.campaign_id = r.campaign_id
    inner join {{ ref('fct_sales') }} as s
        on s.household_id = r.household_id
       and s.product_id = c.product_id
       and s.business_date between {{ add_days('r.redemption_date', -longest) }}
                               and {{ add_days('r.redemption_date', -1) }}
    group by r.redemption_id
),

same_product_prior as (
    select rp.redemption_id, min({{ days_between('s.business_date', 'r.redemption_date') }}) as days_since_same_product
    from redeemed_products as rp
    inner join redemptions as r on r.redemption_id = rp.redemption_id
    inner join {{ ref('fct_sales') }} as s
        on s.household_id = r.household_id
       and s.product_id = rp.product_id
       and s.business_date between {{ add_days('r.redemption_date', -longest) }}
                               and {{ add_days('r.redemption_date', -1) }}
    group by rp.redemption_id
)

select
    r.redemption_id,
    r.household_id,
    r.coupon_upc,
    r.campaign_id,
    r.campaign_type,
    r.redemption_date,
    {{ to_bool('r.redemption_date >= ' ~ add_days("cast('" ~ var('data_start_date') ~ "' as date)", longest)) }}
                                                        as in_common_cohort,
    b.coupon_breadth,
    case
        when b.coupon_breadth = 1 then '1. One product'
        when b.coupon_breadth <= 10 then '2. 2-10 products'
        when b.coupon_breadth <= 50 then '3. 11-50 products'
        when b.coupon_breadth <= 200 then '4. 51-200 products'
        else '5. Over 200 products'
    end                                                 as breadth_band,
    coalesce(m.matched_products, 0)                     as matched_products,
    case
        when m.matched_products is null then 'no match'
        when m.matched_products = 1 then 'one product'
        else 'several products'
    end                                                 as product_match,
    a.days_since_covered_purchase,
    p.days_since_same_product,
    {%- for w in windows %}
    coalesce({{ to_bool('a.days_since_covered_purchase <= ' ~ w) }}, {{ bool_literal(false) }})
                                                        as any_product_prior_{{ w }}d,
    case when m.matched_products is not null
         then coalesce({{ to_bool('p.days_since_same_product <= ' ~ w) }}, {{ bool_literal(false) }}) end
                                                        as same_product_prior_{{ w }}d
    {%- if not loop.last %},{% endif %}
    {%- endfor %}
from redemptions as r
inner join breadth as b
    on b.coupon_upc = r.coupon_upc
   and b.campaign_id = r.campaign_id
left join match_counts as m on m.redemption_id = r.redemption_id
left join any_product_prior as a on a.redemption_id = r.redemption_id
left join same_product_prior as p on p.redemption_id = r.redemption_id
