-- R1-11: your revenue bridge, written without AI.
--
-- Return ONE row with three columns, for Q4 minus Q3 2017:
--   sales_change, trips_effect, basket_value_effect
--
-- Build it from fct_sales, fct_baskets and dim_date. The checker refuses
-- mart_revenue_bridge, int_* models and kpi_by_quarter.
--
-- Check it:   .venv\Scripts\python scripts/check_bridge.py evidence/01_checkpoint/my_bridge.sql --log

