-- Category pairs bought in the same basket, among the 40 categories that appear
-- in the most baskets. One row per category pair seen together in 500+ baskets.
-- support = share of all baskets; lift > 1 = bought together more than chance.

with basket_categories as (
    select distinct s.basket_id, p.product_category
    from {{ ref('fct_sales') }} as s
    inner join {{ ref('dim_product') }} as p
        on p.product_id = s.product_id
    where {{ is_true('s.is_merch') }}
      and p.product_category <> 'UNCATEGORIZED'
),

category_baskets as (
    select product_category, count(*) as baskets
    from basket_categories
    group by product_category
),

top_categories as (
    -- The 40 categories in the most baskets; the name breaks ties.
    select product_category, baskets
    from (
        select
            product_category,
            baskets,
            row_number() over (order by baskets desc, product_category) as category_rank
        from category_baskets
    ) as ranked
    where category_rank <= 40
),

filtered as (
    select bc.*
    from basket_categories as bc
    inner join top_categories as tc on tc.product_category = bc.product_category
),

total as (
    select count(distinct basket_id) as n from {{ ref('fct_baskets') }}
),

pairs as (
    select
        a.product_category as category_a,
        b.product_category as category_b,
        count(*)           as together
    from filtered as a
    inner join filtered as b
        on a.basket_id = b.basket_id
       and a.product_category < b.product_category
    group by a.product_category, b.product_category
)

select
    pairs.category_a,
    pairs.category_b,
    -- Explicit types for the model contract: T-SQL makes COUNT(*) an INT and
    -- 100.0 * a / b a NUMERIC, where DuckDB gives BIGINT and DOUBLE.
    cast(pairs.together as bigint)                                        as baskets_together,
    cast(round(100.0 * pairs.together / total.n, 2) as {{ double_type() }}) as support_pct,
    cast(round(100.0 * pairs.together / ta.baskets, 1) as {{ double_type() }}) as confidence_a_to_b_pct,
    -- Doubles before multiplying: on T-SQL, COUNT(*) is a 32-bit INT and these products overflow it.
    round(pairs.together * cast(total.n as {{ double_type() }})
          / (cast(ta.baskets as {{ double_type() }}) * tb.baskets), 2)  as lift
from pairs
cross join total
inner join top_categories as ta on ta.product_category = pairs.category_a
inner join top_categories as tb on tb.product_category = pairs.category_b
where pairs.together >= 500
