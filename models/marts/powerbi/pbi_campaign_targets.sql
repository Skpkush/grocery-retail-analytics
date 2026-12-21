-- Power BI table Campaign Targets: one row per campaign and targeted household (R3-01).
-- Date role: campaign_start_date, the day the household was first targeted. One
-- campaign starts on 14 Nov 2016, before the 2017 calendar: its rows match no date.
select
    t.campaign_id,
    t.campaign_type,
    t.household_id,
    c.start_date as campaign_start_date
from {{ ref('fct_campaign_targets') }} as t
inner join {{ ref('dim_campaign') }} as c
    on c.campaign_id = t.campaign_id
