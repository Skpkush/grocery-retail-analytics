# Is the Streamlit app deployed, and are its numbers right?

**Status: passed (24 Dec 2026).** The redesigned app (PR #7, merge `7136929`) is live at
https://grocery-retail-analytics-gej2xcqxwhwypm7lvjhher.streamlit.app/ and needs no sign-in.

| Check | Result |
|---|---|
| Test suite on the full data, on the laptop, before the merge | 460 passed, 4 skipped |
| GitHub Actions on the pull request and on `main` after the merge | all passed (4 runs, then 3) |
| Every page opens without an error, with no column name as a chart title | 8 of 8 (`tests/test_app.py`) |
| Quarter picker: the answer for Q4, Q2 and Q1 | right for all three (`tests/test_app.py`) |
| Change on the quarter before, for sales, trips and discount rate | equal to SQL for Q2, Q3 and Q4; none shown for Q1 (`tests/test_warehouse.py`) |
| Power BI values against SQL, on the Data quality page of the live app | 170 of 170 |
| Live app opened in a browser | all 8 pages; the quarter picker was tried on Q2 |
| Phone width (390 px), on the laptop | the four analysis pages and Data quality |

## What the redesign changed

Each analysis page now opens with a business question and its answer, then the evidence, as in the Power BI
report. The KPIs look like shelf-edge price tags, and any quarter of 2017 can be compared with the one before.
No dbt model, control total or claim changed. Screenshots: `docs/images/streamlit_*.png`.

## Docker

The image was built before the redesign (24 Dec 2026, PR #6) without the promotions file. It runs as a non-root user,
holds no `.env` or `.git`, and showed 170 of 170 values matching. An earlier build showed 167 of 170, because the
pipeline overwrote the committed reports; the image now builds only the warehouse.

## Limits

- Not checked: the Docker image with the 20.9M-row promotions file, the image with the redesigned app, and many visitors
  at the same time.
- The Audit log of the live app starts empty after a restart: the log is a file on the app's own disk.
