{{ config(meta={'dq_check': 'No negative sales or discounts',
                'description': 'The source stores discounts as positive amounts.'}) }}

-- F06: delivered transaction lines with a negative quantity, sale or discount. Any such line
-- blocks the build. The accepted_range tests on fct_sales check the published fact; this one
-- also covers quarantined lines, quantity, and lines older than the incremental window.

select household_id, store_id, basket_id, product_id, transaction_timestamp_utc,
       quantity, sales_value, retail_disc, coupon_disc, coupon_match_disc
from {{ ref('stg_completejourney__transactions') }}
where quantity < 0
   or sales_value < 0
   or retail_disc < 0
   or coupon_disc < 0
   or coupon_match_disc < 0
