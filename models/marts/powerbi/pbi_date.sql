-- Power BI table Date: one calendar for four date roles. Sales join on the purchase
-- date, Coupon Redemptions on the redemption date, Campaign Targets on the campaign
-- start (targeting) date, RFM Migration on the month-end snapshot date.
-- reports/filter_matrix.md lists every path.
--
-- days_in_week (R3-02): how many of a retail week's 7 days the data calendar holds.
-- Week 1 is the single day 1 January 2017, so it is partial; week-over-week and
-- rolling 4-week measures skip any week with fewer than 7 days, as the weekly
-- trend analysis (analyses/02_weekly_trend.sql) does.
select
    date_key, retail_week, week_start, month_number, month_name,
    quarter_number, quarter_name, day_of_week, day_name, holiday_name,
    cast(count(*) over (partition by retail_week) as {{ var('contract_types')[target.type].int }}) as days_in_week
from {{ ref('dim_date') }}
