# Report speed in Power BI Desktop (R3-05)

Results: [`reports/performance.md`](../../reports/performance.md). Both targets are met, with one miss:
the KPI card on page 1 takes 507 ms with an empty cache, over the 500 ms limit for one visual.

## Checks

| Check | Result | Evidence |
|---|---|---|
| Runs | 100 refreshes: 10 pages, 5 with an empty cache and 5 with a filled one | `../../reports/performance.json` |
| Cache really empty | The model's cache was emptied 1.2 to 1.3 s before each of the 50 cold runs, and before none of the 50 warm ones. The script stops if that is not so | `../../powerbi/tools/performance.py` |
| Engine alone | 49 queries, 5 cold and 5 warm runs each | `../../powerbi/tools/engine_timings.ps1` |
| Report matches the data | A test rebuilds the report from the raw runs, and fails if a visual is added or removed without new timings | `../../tests/test_performance.py` |
| Desktop check by hand | Slicers, metric buttons, page menu, drill-throughs, Back and the hover page work | `../03_redesign/README.md` |

## Two measuring problems, found and fixed

**1. The recording slowed the report down.** In the first attempt all 100 runs were in one Performance
Analyzer session. Its list grew with every run, and the same text box in the menu went from about
35 ms on the first page to about 380 ms on the last. Those runs are discarded and kept in
`first_attempt.json`. In the runs that count, the list is cleared before each page and the text box
stays between 21 and 60 ms. The first attempt also met the 3 s target: its slowest load was 1,115 ms.

**2. Windows slows programs in the background.** The page 1 KPI query took about 910 ms while Power BI was
behind another window, and about 355 ms with it in front. The script now brings Power BI to the front
and stops if another window takes its place.

## Not done

- DAX Studio was not used: it isn't installed. The replacement gives total query time, not the split
  between the formula and storage engines.
- Nothing was timed in the Fabric service at this point. R3-06 did that on the published report
  (`../03_service/README.md`, "Page speed in the service").
- The slow KPI card was not changed. It is 7 ms over the limit, only with an empty cache, and changing
  its measures would mean checking the reconciled numbers again.
