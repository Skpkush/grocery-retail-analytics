-- Power BI table Date: one calendar for three date roles (R3-01). Sales join on the
-- purchase date, Coupon Redemptions on the redemption date, Campaign Targets on the
-- campaign start (targeting) date. reports/filter_matrix.md lists every path.
select
    date_key, retail_week, week_start, month_number, month_name,
    quarter_number, quarter_name, day_of_week, day_name, holiday_name
from {{ ref('dim_date') }}
