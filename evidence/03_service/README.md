# The report in the Fabric service (R3-06)

**Status: passed.** Published, checked against SQL, every main page opened and timed, and access tested with a
real second account: denied, no store, and one store. The 3-minute video is `walkthrough.mp4` on the
[v2.3 release](https://github.com/Skpkush/grocery-retail-analytics/releases/tag/v2.3) (28 Dec 2026, 2:54). It has captions instead of a voice, and was built with AI help from the
report pictures in `docs/images/` and `access/`.

## Done so far

| Step | Result | Evidence |
|---|---|---|
| Warehouse still equals the DuckDB build, before publishing | 38 of 38 tables, 23 of 23 control totals | `parity_before_publish.md` |
| Publish the Direct Lake model and the report to the private workspace | Created, then updated in place by a second run (29 s) | `publish.log`, `../../scripts/publish_report.py` |
| The published model's numbers against SQL | **170 of 170 values match**; 14 of 14 page headlines read as in Desktop | `values.md`, `../../scripts/service_check.py` |
| All seven main pages and the Department Detail drill-through, opened in the browser | All draw without errors; the Quarter list has no empty entry | `pages/` |
| Page speed in the browser | **Median 0.6 s, slowest 1.9 s** over 30 page opens (target 3 s) | `page_times.json`, table below |
| A user with no access opens the report | **Denied**: "Let's get you permission to view this report" | `access/1_denied.png` |
| The same user, report shared, no store mapped | **Sees nothing**: 37 of 37 values match SQL | `access/2_no_store.png`, `access/viewer_no_store.md` |
| The same user with store 367 mapped | **Sees only store 367**: 37 of 37 values match SQL | `access/3` to `access/5`, `access/viewer_store_367.md` |
| Store 367 taken away again | Back to nothing 17 s later: 37 of 37 | `access/viewer_no_store.md` |
| Warehouse still equals the DuckDB build, after the tests | 38 of 38 tables, 23 of 23 control totals | `access/parity_after_test.md` |

The images in `pages/` are the service's own PDF export of the published report, not browser captures. The
Segment Movement and Campaign Type drill-throughs were checked in Desktop only.

## Access tests (F10 in the service)

F10 was first passed in Power BI Desktop, where the role is simulated (`../03_rls/README.md`). Here a real
second account signed in with its own browser session. It has no workspace role: only read access to this
report and its model, no resharing, and membership of the role Store Scope.

How the values were checked: `../../scripts/service_access.py` sends the F10 query to the published model with
the test user as the effective identity. It asks for page totals, a department drill-through, every table that
could leak another store's rows, and store 367 by name with all filters removed, then compares each answer
with SQL. `1_denied.png`, `2_no_store.png` and `bug_store_367_before_fix.png` are captures of the test user's own
screen. The store 367 pages are the service's PDF export, made with the test user's identity.

- **Access taken away is not immediate.** The Warehouse passes a change on to Direct Lake a little later. A
  refresh started too early reports "Completed" and keeps the old rows, so the old access. The script refreshes until
  the model has the new mapping (17 s here), and fails if it doesn't within 3 minutes.
- **The model reads the Warehouse through one fixed connection**, not as the reader. So readers need no access to the
  Warehouse, where the store role would not apply to them. The connection has to be signed in again if the
  owner's sign-in expires.
- **Not tested: DirectQuery fallback.** Fabric warns that `CONTAINSROW`, which is how DAX runs the role's `IN`, isn't
  allowed for row-level security on DirectQuery models. The role works on Direct Lake, as shown above.
- Some content is the same for everyone by design: "Bought together" (all stores), the promotion and campaign estimates,
  and the recommendations. Pages 4 and 6 say so; page 7 does not.
- One store and one account were tested in the service. The other mappings were tested in Desktop only.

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
- Measured before the one-store fixes below, which changed the filter on four charts. The number of visuals
  is the same; the times were not taken again.
- The service's caches were not cleared, so this is normal use, not a cold start.
- The first load of the report itself, before any page menu click, is not included.
- Page 7 is text and runs no timed query.
- 7 of 190 data requests took more than 500 ms. The slowest, 1,646 ms, was on Store Performance and happened
  once in five opens.

## Found by the access test

**The report was built for all stores and broke for one.** With store 367, "What moved sales?" was empty and net
sales read "$0.03..." (`access/bug_store_367_before_fix.png`). The numbers were right; the display was not. The chart hid
departments that changed by less than $2,000, and the whole store changed by $2,368. Fixed:

- Four charts now use a share of the sales the reader may see. For all stores they show the same departments
  and categories as before.
- Net sales cards choose thousands or millions from the value; the waterfall has one decimal.
- `../../tests/test_report_scales.py` keeps fixed dollar limits out and checks the charts for all stores and for store 367.

## Found by publishing

**Product Penetration was slightly wrong on Fabric only**: Grocery 99.51% instead of 99.55%, and three other
departments alike (`first_check.log`). Direct Lake adds an empty row to every table on the "one" side of a
relationship. No row in Sales, Coupon Redemptions, Campaign Targets or RFM Migration has an unknown household; the empty row is there
anyway. So `COUNTROWS ( ALL ( Household ) )` counted 2,470 households, not 2,469.

The measure now uses `ALLNOBLANKROW`, as do two page headlines that could have named the empty department or
category. The reconciliation query had the same problem in two lists of segments, which added 4 empty results. After the fix the
Import model in Power BI Desktop returns exactly the same 170 values and 14 headlines as before. A test keeps the old form out
(`../../tests/test_powerbi_model.py`).
