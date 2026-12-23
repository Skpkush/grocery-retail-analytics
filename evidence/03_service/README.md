# The report in the Fabric service (R3-06)

**Status: in progress.** Published, checked against SQL, every main page opened and timed. Still to do: access
as a viewer and as a denied user, and the 3-minute video.

## Done so far

| Step | Result | Evidence |
|---|---|---|
| Warehouse still equals the DuckDB build, before publishing | 38 of 38 tables, 23 of 23 control totals | `parity_before_publish.md` |
| Publish the Direct Lake model and the report to the private workspace | Created, then updated in place by a second run (29 s) | `publish.log`, `../../scripts/publish_report.py` |
| The published model's numbers against SQL | **170 of 170 values match**; 14 of 14 page headlines read as in Desktop | `values.md`, `../../scripts/service_check.py` |

| All seven main pages and the Department Detail drill-through, opened in the browser | All draw without errors; the Quarter list has no empty entry | `pages/` |
| Page speed in the browser | **Median 0.6 s, slowest 1.9 s** over 30 page opens (target 3 s) | `page_times.json`, table below |

The images in `pages/` are the service's own PDF export of the published report, not browser captures. The
Segment Movement and Campaign Type drill-throughs were checked in Desktop only.

## Page speed in the service

Signed in as the project owner, browser at 1600 x 900, 23 December 2026. The time runs from the click on the
page menu until the last visual on the page has its data. Five opens per page, each in a freshly loaded report.

| Page | Median | Slowest |
|---|---:|---:|
| 1. Executive Overview | 778 ms | 872 ms |
| 2. Revenue Drivers | 597 ms | 649 ms |
| 3. Customer Analytics | 637 ms | 667 ms |
| 4. Product Analytics | 458 ms | 465 ms |
| 5. Store Performance | 800 ms | 1,888 ms |
| 6. Promotion Effectiveness | 532 ms | 586 ms |

Limits:
- **It is not the same measurement as `../../reports/performance.md`.** That one includes drawing on screen and
  runs on a laptop. This one includes the network and stops when the data arrives, so don't compare them directly.
- The service's caches were not cleared, so this is normal use, not a cold start.
- The first load of the report itself, before any page menu click, is not included.
- Page 7 is text and runs no timed query.
- 7 of 190 data requests took more than 500 ms. The slowest, 1,646 ms, was on Store Performance and happened
  once in five opens.

## Found by publishing

**Product Penetration was slightly wrong on Fabric only**: Grocery 99.51% instead of 99.55%, and three other
departments alike (`first_check.log`). Direct Lake adds an empty row to every table on the "one" side of a
relationship. No row in Sales, Coupon Redemptions, Campaign Targets or RFM Migration has an unknown household; the empty row is there
anyway. So `COUNTROWS ( ALL ( Household ) )` counted 2,470 households, not 2,469.

The measure now uses `ALLNOBLANKROW`, as do two page headlines that could have named the empty department or
category. The reconciliation query had the same problem in two lists of segments, which added 4 empty results. After the fix the
Import model in Power BI Desktop returns exactly the same 170 values and 14 headlines as before. A test keeps the old form out
(`../../tests/test_powerbi_model.py`).
