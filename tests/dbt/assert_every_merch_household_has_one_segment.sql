{{ config(meta={'dq_check': 'Every shopping household has one segment row',
                'description': 'RFM and deal segments cover each merchandise household exactly once.'}) }}

-- Merchandise households missing from mart_rfm_segments, and segment rows for
-- households with no merchandise purchases. Duplicates are caught by the
-- unique test on mart_rfm_segments.household_id. Joins, not NOT EXISTS: dbt wraps a
-- test in a CTE, and Fabric cannot see one of its CTEs from a subquery there (R2-07).

with buyers as (
    select distinct household_id from {{ ref('fct_sales') }} where {{ is_true('is_merch') }}
),

segments as (
    select household_id from {{ ref('mart_rfm_segments') }}
)

select b.household_id, 'no segment row' as issue
from buyers as b
left join segments as s on s.household_id = b.household_id
where s.household_id is null
union all
select s.household_id, 'segment without purchases'
from segments as s
left join buyers as b on b.household_id = s.household_id
where b.household_id is null
