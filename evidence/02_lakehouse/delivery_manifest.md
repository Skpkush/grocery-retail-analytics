# Delivery manifest after two full deliveries (local Lakehouse)

`Tables/delivery_manifest`, read back from the Delta table. dbt source freshness reads
`max(landed_at)` per table from this table on Fabric (macros/landed_at.sql).

| delivery_id | table_name | action | rows_in_file | rows_written | rows_after | table_version | landed_at (UTC) | content_sha256 |
|---|---|---|---:|---:|---:|---:|---|---|
| 20261221T080506Z-962e903a | campaign_descriptions | loaded | 27 | 27 | 27 | 0 | 2026-12-21 08:05:06 | 601bd17ea1a6… |
| 20261221T080506Z-962e903a | campaigns | loaded | 6,589 | 6,589 | 6,589 | 0 | 2026-12-21 08:05:06 | 33c7b3dc1bc7… |
| 20261221T080506Z-962e903a | coupon_redemptions | loaded | 2,102 | 2,102 | 2,102 | 0 | 2026-12-21 08:05:06 | 4b68148175ed… |
| 20261221T080506Z-962e903a | coupons | loaded | 116,204 | 116,204 | 116,204 | 0 | 2026-12-21 08:05:06 | 4d87effce5b8… |
| 20261221T080506Z-962e903a | demographics | loaded | 801 | 801 | 801 | 0 | 2026-12-21 08:05:06 | 8b80455bc841… |
| 20261221T080506Z-962e903a | products | loaded | 92,331 | 92,331 | 92,331 | 0 | 2026-12-21 08:05:06 | a80c6df33623… |
| 20261221T080506Z-962e903a | promotions | loaded | 20,940,529 | 20,940,529 | 20,940,529 | 0 | 2026-12-21 08:05:06 | 15a729fdad31… |
| 20261221T080506Z-962e903a | transactions | loaded | 1,469,307 | 1,469,307 | 1,469,307 | 0 | 2026-12-21 08:05:06 | 1fa0700033f1… |
| 20261221T080509Z-603a03a8 | campaign_descriptions | unchanged | 27 | 0 | 27 | 0 | 2026-12-21 08:05:09 | 601bd17ea1a6… |
| 20261221T080509Z-603a03a8 | campaigns | unchanged | 6,589 | 0 | 6,589 | 0 | 2026-12-21 08:05:09 | 33c7b3dc1bc7… |
| 20261221T080509Z-603a03a8 | coupon_redemptions | unchanged | 2,102 | 0 | 2,102 | 0 | 2026-12-21 08:05:09 | 4b68148175ed… |
| 20261221T080509Z-603a03a8 | coupons | unchanged | 116,204 | 0 | 116,204 | 0 | 2026-12-21 08:05:09 | 4d87effce5b8… |
| 20261221T080509Z-603a03a8 | demographics | unchanged | 801 | 0 | 801 | 0 | 2026-12-21 08:05:09 | 8b80455bc841… |
| 20261221T080509Z-603a03a8 | products | unchanged | 92,331 | 0 | 92,331 | 0 | 2026-12-21 08:05:09 | a80c6df33623… |
| 20261221T080509Z-603a03a8 | promotions | unchanged | 20,940,529 | 0 | 20,940,529 | 0 | 2026-12-21 08:05:09 | 15a729fdad31… |
| 20261221T080509Z-603a03a8 | transactions | unchanged | 1,469,307 | 0 | 1,469,307 | 0 | 2026-12-21 08:05:09 | 1fa0700033f1… |

First delivery: 8 tables loaded, 22,627,890 rows written.
Repeated delivery: 8 tables unchanged, 0 rows written.
