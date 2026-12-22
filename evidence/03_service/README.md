# The report in the Fabric service (R3-06)

**Status: in progress.** Published and checked against SQL. Still to do: access as a viewer and as a denied
user, screenshots, page timings in the service, the 3-minute video.

## Done so far

| Step | Result | Evidence |
|---|---|---|
| Warehouse still equals the DuckDB build, before publishing | 38 of 38 tables, 23 of 23 control totals | `parity_before_publish.md` |
| Publish the Direct Lake model and the report to the private workspace | Created, then updated in place by a second run (29 s) | `publish.log`, `../../scripts/publish_report.py` |
| The published model's numbers against SQL | **170 of 170 values match**; 14 of 14 page headlines read as in Desktop | `values.md`, `../../scripts/service_check.py` |

## Found by publishing

**Product Penetration was slightly wrong on Fabric only**: Grocery 99.51% instead of 99.55%, and three other
departments alike (`first_check.log`). Direct Lake adds an empty row to every table on the "one" side of a
relationship. No row in Sales, Coupon Redemptions, Campaign Targets or RFM Migration has an unknown household; the empty row is there
anyway. So `COUNTROWS ( ALL ( Household ) )` counted 2,470 households, not 2,469.

The measure now uses `ALLNOBLANKROW`, as do two page headlines that could have named the empty department or
category. The reconciliation query had the same problem in two lists of segments, which added 4 empty results. After the fix the
Import model in Power BI Desktop returns exactly the same 170 values and 14 headlines as before. A test keeps the old form out
(`../../tests/test_powerbi_model.py`).
