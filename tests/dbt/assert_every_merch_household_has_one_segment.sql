{{ config(meta={'dq_check': 'Every shopping household has one segment row',
                'description': 'RFM and deal segments cover each merchandise household exactly once.'}) }}

-- Merchandise households missing from mart_rfm_segments, and segment rows for
-- households with no merchandise purchases. Duplicates are caught by the
-- unique test on mart_rfm_segments.household_id.

with buyers as (
    select distinct household_id from {{ ref('fct_sales') }} where {{ is_true('is_merch') }}
),

segments as (
    select household_id from {{ ref('mart_rfm_segments') }}
)

select b.household_id, 'no segment row' as issue
from buyers as b
where not exists (select 1 from segments as s where s.household_id = b.household_id)
union all
select s.household_id, 'segment without purchases'
from segments as s
where not exists (select 1 from buyers as b where b.household_id = s.household_id)
