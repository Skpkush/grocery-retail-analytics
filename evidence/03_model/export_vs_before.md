# Power BI export: pbi_* tables vs the Release 2 export

Each Parquet file the report reads, exported before R3-01 (straight from the marts) and after
(from the dbt `pbi_*` tables, `src/retail/export_powerbi.py`), on the full data. EXCEPT ALL
counts rows in one file and not the other, duplicates included, over the columns both have.

| File | Rows before | Rows after | Before not after | After not before | Shared columns | New columns |
|---|---:|---:|---:|---:|---|---|
| basket_affinity.parquet | 780 | 780 | 0 | 0 | same names and types | none |
| campaign_tests.parquet | 6 | 6 | 0 | 0 | same names and types | none |
| dim_campaign.parquet | (new table) | 27 | | | | all |
| dim_date.parquet | 365 | 365 | 0 | 0 | same names and types | none |
| dim_household.parquet | 2,469 | 2,469 | 0 | 0 | same names and types | none |
| dim_product.parquet | 92,331 | 92,331 | 0 | 0 | same names and types | none |
| fct_campaign_targets.parquet | 6,589 | 6,589 | 0 | 0 | same names and types | campaign_start_date |
| fct_coupon_redemptions.parquet | 2,102 | 2,102 | 0 | 0 | same names and types | none |
| fct_sales.parquet | 1,448,956 | 1,448,956 | 0 | 0 | same names and types | none |
| promotion_lift.parquet | 3 | 3 | 0 | 0 | same names and types | none |

No longer exported: coupon_habitual.parquet. No table in the semantic model read it.
