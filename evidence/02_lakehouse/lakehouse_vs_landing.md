# Lakehouse Delta tables vs landed Parquet files

Result: **every table identical** (EXCEPT ALL both ways on every column; timestamps compared in UTC).

| Table | Rows landed | Rows in Delta | Delta version | Only in landed | Only in Delta |
|---|---:|---:|---:|---:|---:|
| transactions | 1,469,307 | 1,469,307 | 0 | 0 | 0 |
| promotions | 20,940,529 | 20,940,529 | 0 | 0 | 0 |
| products | 92,331 | 92,331 | 0 | 0 | 0 |
| demographics | 801 | 801 | 0 | 0 | 0 |
| campaigns | 6,589 | 6,589 | 0 | 0 | 0 |
| campaign_descriptions | 27 | 27 | 0 | 0 | 0 |
| coupons | 116,204 | 116,204 | 0 | 0 | 0 |
| coupon_redemptions | 2,102 | 2,102 | 0 | 0 | 0 |
