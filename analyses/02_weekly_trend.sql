-- Weekly sales trend with week-over-week growth and a 4-week rolling average.
-- Techniques: LAG and a framed AVG window; holiday weeks flagged for context. A partial week (fewer than 7 of its days in the data, here week 1, the single day 1 January) gets no growth figure and is left out of the rolling average, and so is any growth or average that would include it; the Power BI measures follow the same rule.
WITH calendar AS (
  -- calendar days, not trading days: week 53 has 7 days although the stores did not trade on 25 December
  SELECT retail_week, COUNT(*) AS days_in_week FROM {{ ref('dim_date') }} GROUP BY retail_week
),

weekly AS (
  SELECT
    d.retail_week,
    MIN(d.week_start) AS week_start,
    MIN(c.days_in_week) AS days_in_week,
    STRING_AGG(DISTINCT d.holiday_name, ', ') AS holidays,
    SUM(s.sales_value) AS net_sales,
    COUNT(DISTINCT s.basket_id) AS baskets
  FROM {{ ref('fct_sales') }} s
  JOIN {{ ref('dim_date') }} d ON d.date_key = s.business_date
  JOIN calendar c ON c.retail_week = d.retail_week
  WHERE s.is_merch
  GROUP BY d.retail_week
),

windowed AS (
  SELECT
    *,
    LAG(net_sales) OVER w AS prior_sales,
    LAG(days_in_week) OVER w AS prior_days,
    MIN(days_in_week) OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS min_days_4w,
    COUNT(*) OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS weeks_4w,
    AVG(net_sales) OVER (w ROWS BETWEEN 3 PRECEDING AND CURRENT ROW) AS avg_4w
  FROM weekly
  WINDOW w AS (ORDER BY retail_week)
)

SELECT
  retail_week,
  week_start,
  days_in_week,
  holidays,
  ROUND(net_sales, 2) AS net_sales,
  baskets,
  CASE WHEN days_in_week = 7 AND prior_days = 7
       THEN ROUND(100.0 * (net_sales - prior_sales) / NULLIF(prior_sales, 0), 1) END AS wow_growth_pct,
  CASE WHEN weeks_4w = 4 AND min_days_4w = 7 THEN ROUND(avg_4w, 2) END AS rolling_4w_sales
FROM windowed
ORDER BY retail_week;
