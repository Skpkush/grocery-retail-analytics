-- Blocking: the event-study weeks must rebuild the DiD panel's pre and placebo
-- windows exactly. For every campaign x household, the average of its weekly
-- spend over the 8 pre (or placebo) weeks equals the panel's weekly_spend for
-- that window, to the cent. Post weeks are full weeks only, so they are not
-- compared here.

with event_avg as (
    select campaign_id, household_id, period, avg(weekly_spend) as weekly_spend, count(*) as weeks
    from {{ ref('fct_campaign_event_weeks') }}
    where period in ('pre', 'placebo_pre')
    group by campaign_id, household_id, period
)

select p.campaign_id, p.household_id, p.period, p.weekly_spend, e.weekly_spend as event_weekly_spend, e.weeks
from {{ ref('fct_campaign_spend_panel') }} as p
left join event_avg as e
    on e.campaign_id = p.campaign_id
   and e.household_id = p.household_id
   and e.period = p.period
where p.period in ('pre', 'placebo_pre')
  and (e.weekly_spend is null
       or e.weeks <> {{ var('did_pre_weeks') }}
       or abs(e.weekly_spend - p.weekly_spend) > 0.005)
