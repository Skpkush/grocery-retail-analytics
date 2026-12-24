{% set post_weeks = var('promotion_post_weeks') %}
{% set states = [('display_mailer', 'Display + mailer'), ('display_only', 'Display only'), ('mailer_only', 'Mailer only')] %}

-- Promoted product x store pairs, with weeks and sales in each promotion state
-- and in unpromoted baseline weeks. Grain: one row per product x store pair
-- promoted in at least one of retail weeks 2-52 and sold at least once in them (the
-- same pairs and weeks as analyses/11_promotion_lift.sql, whose published
-- figures src/retail/sensitivity.py reproduces from this table).
--
-- A week with no sale counts as $0. Sales are the 2,467 panel households' only.
-- Baseline variants: baseline_post{k}_* leaves out unpromoted weeks within k
-- weeks after the pair's latest promoted week (var promotion_post_weeks), to
-- see whether a post-promotion dip in the baseline inflates the comparison.
-- k = 0 keeps every unpromoted week, as the published analysis does.
--
-- The comparisons built on this table are observed associations within a pair,
-- not causal effects: the retailer chooses when and what to promote.

with weekly_sales as (
    select s.product_id, s.store_id, d.retail_week as week, sum(s.sales_value) as sales
    from {{ ref('fct_sales') }} as s
    inner join {{ ref('dim_date') }} as d on d.date_key = s.business_date
    where {{ is_true('s.is_merch') }} and d.retail_week between 2 and 52
    group by s.product_id, s.store_id, d.retail_week
),

pairs as (
    select distinct product_id, store_id from {{ ref('fct_promotions') }}
    intersect
    select distinct product_id, store_id from weekly_sales
),

grid as (
    select p.product_id, p.store_id, w.n as week
    from pairs as p
    cross join {{ integer_series(2, 53) }} as w
),

panel as (
    select
        g.product_id,
        g.store_id,
        g.week,
        case
            when {{ is_true('pr.on_display') }} and {{ is_true('pr.in_mailer') }} then 'display_mailer'
            when {{ is_true('pr.on_display') }} then 'display_only'
            when {{ is_true('pr.in_mailer') }} then 'mailer_only'
            else 'none'
        end                         as promo_state,
        coalesce(ws.sales, 0)       as sales
    from grid as g
    left join {{ ref('fct_promotions') }} as pr
        on pr.product_id = g.product_id
       and pr.store_id = g.store_id
       and pr.week = g.week
    left join weekly_sales as ws
        on ws.product_id = g.product_id
       and ws.store_id = g.store_id
       and ws.week = g.week
),

with_gap as (
    select
        *,
        -- Weeks since the pair's latest promoted week, for unpromoted weeks; null
        -- when it has not been promoted yet this year.
        week - max(case when promo_state <> 'none' then week end) over (
            partition by product_id, store_id order by week
            rows between unbounded preceding and 1 preceding)          as weeks_since_promotion
    from panel
)

select
    product_id,
    store_id,
    {%- for key, label in states %}
    count(case when promo_state = '{{ key }}' then 1 end)              as {{ key }}_weeks,
    sum(case when promo_state = '{{ key }}' then sales else 0 end)     as {{ key }}_sales,
    {%- endfor %}
    {%- for k in post_weeks %}
    count(case when promo_state = 'none'
                and (weeks_since_promotion is null or weeks_since_promotion > {{ k }}) then 1 end)
                                                                       as baseline_post{{ k }}_weeks,
    sum(case when promo_state = 'none'
              and (weeks_since_promotion is null or weeks_since_promotion > {{ k }}) then sales else 0 end)
                                                                       as baseline_post{{ k }}_sales
    {%- if not loop.last %},{% endif %}
    {%- endfor %}
from with_gap
group by product_id, store_id
-- Pairs promoted only in the partial weeks 1 or 53 have no promoted week here and
-- never enter a comparison (nor do they in the published analysis).
having count(case when promo_state <> 'none' then 1 end) > 0
