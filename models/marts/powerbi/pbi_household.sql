-- Power BI table Household: survey attributes plus the RFM and deal segments (R3-01).
select
    h.household_id,
    h.has_demographics,
    h.age,
    h.age_order,
    h.income_band,
    h.household_comp,
    h.household_size,
    h.campaigns_received,
    coalesce(s.rfm_segment, 'No merchandise purchases') as rfm_segment,
    coalesce(s.deal_segment, 'No merchandise purchases') as deal_segment,
    s.recency_days,
    s.r_score,
    s.f_score,
    s.m_score
from {{ ref('dim_household') }} as h
left join {{ ref('mart_rfm_segments') }} as s
    on s.household_id = h.household_id
