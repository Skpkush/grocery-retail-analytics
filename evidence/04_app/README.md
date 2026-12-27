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

The image with the redesigned app was built on 27 Dec 2026 without the promotions file (2.24 GB, just under 6 minutes).
It runs as a non-root user and holds no `.env` or `.git`. All 8 pages open, 170 of 170 values match, and its sales table
equals the local one: 1,464,471 lines and $4,595,867.01, fuel and gift cards included.

An earlier build (24 Dec 2026) showed 167 of 170, because the pipeline overwrote the committed reports; the image now
builds only the warehouse.

## Waking up (26 Dec 2026)

Streamlit puts an app to sleep after 12 hours without a visit
([docs](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)). Waking took 2 to 3 minutes,
because the app downloaded the source files and ran the whole dbt build. A scheduled robot visitor was ruled out:
the [terms of use](https://streamlit.io/terms-of-use) (section 7, item 6) forbid automated access.

Instead, GitHub Actions attaches the warehouse it has just built and tested to the `app-data` release, and the app
downloads that (`src/retail/prebuilt.py`). The file name holds a fingerprint of the models, tests, seeds and loading
code, so a copy made by other code is never used; without a matching, undamaged copy the app builds the warehouse itself.

| Check, on the laptop | Result |
|---|---|
| Building the warehouse as the live app did | 69 s |
| Loading the ready-made copy (35.8 MB, from disk, so without the download) | 0.6 s, both files identical to the originals |
| Downloading and loading the published copy | 9.5 s; 1,448,956 merchandise lines and $4,198,539.71, the same as the laptop's own warehouse |
| All pages on the loaded copy | 8 of 8 open |
| No copy, a cut-short file, not a database, a missing file, an empty table | refused every time, nothing left behind (`tests/test_prebuilt.py`) |

GitHub published the first copy on 26 Dec 2026, after every test on `main` had passed. After a reboot
the same day, the live app still showed "Your app is waking up" 5 seconds after it was opened, and the finished Overview
about 10 seconds later. The reboot had started earlier, so this is not the full time of a fresh start.

On 27 Dec 2026 the app had gone to sleep by itself. From the click on the wake button, the page was still loading after
35 seconds and the finished Overview was there after 44 seconds (one measurement). All 8 pages then opened without an error.

The reboot was needed: after PR #10 the running app kept the old `src/retail/ui.py` in memory beside the new `app.py`,
and the Overview showed an error until then.

## Updates without a reboot (26 Dec 2026)

Streamlit reads `app.py` on every run but keeps imported modules in memory, and it watches them only while someone has
the app open. An update that arrives with nobody there leaves the old modules in place. `app.py` now compares the files
in `src/retail` with the ones it loaded and imports them again when they changed (`forget_old_code`).

| Check, on the laptop | Result |
|---|---|
| The update of PR #10, brought into a running app with nobody on the page, without the fix | the live app's `TypeError` came back |
| Today's live version running, then this fix, then a change to a helper and the page together; no restart | no error, and the new heading showed |
| The same update as an automated test, with the fix and with it switched off | picked up; the error returns when it is off (`tests/test_self_reload.py`) |

A change to the dbt models still needs a reboot: the running app keeps the warehouse file it started with.

On the live app this is not seen yet: it was asleep when PR #11 was merged on 27 Dec 2026, so it started fresh with the
new code. The next change to a helper file that arrives while the app is awake will show it.

## Limits

- Not checked: the Docker image with the 20.9M-row promotions file (it needs about 8 GB of memory), and many visitors at
  the same time.
- The Audit log of the live app starts empty after a restart: the log is a file on the app's own disk.
