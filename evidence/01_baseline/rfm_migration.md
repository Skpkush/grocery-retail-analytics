# R1-05: monthly household snapshot and RFM migration

Models: `models/marts/analytics/fct_household_rfm_monthly.sql` and
`models/marts/analytics/mart_rfm_migration.sql`; segment rules moved to
`macros/rfm_segment.sql`, shared with `mart_rfm_segments`. Run on 13 Dec 2026.

## Acceptance test (F08): passed

| Check | How | Result |
|---|---|---|
| No household before its first trip | `tests/dbt/assert_household_snapshot_starts_at_first_trip.sql` (blocking): expected household × month-ends recomputed from `fct_baskets`, compared both ways | 0 missing, 0 extra (full data and CI sample) |
| Every month's transitions balance | `tests/dbt/assert_rfm_migration_balances.sql` (blocking): rows leaving each segment = last month's count, rows arriving = this month's count, entrants = first trips in the month | 0 failures. Mutation check: one extra household in July's Loyal → Loyal row fails both the leaving and arriving checks |
| A December trip added: earlier months unchanged | `tests/test_rfm_snapshot.py`: build, add two trips on 30 Dec (an existing household and a new one), rebuild, EXCEPT ALL on every month before December | (0, 0) for the snapshot and the migration, on the CI sample and on the full data (December 2,467 → 2,468 households) |
| Incomplete windows stay unscored | Same test, plus `expression_is_true` tests on the model | January and February unscored; March onwards all scored |

Logs: `f08_rfm_snapshot.log`, `f08_full_data_dbt.log`.

**What F08 caught on the first run:** 44 rows in earlier months differed although
nothing in them had changed. `window_sales` was a sum of doubles, and the
addition order varies between runs, so the last bits moved. EXCEPT ALL is exact,
so it flagged them. `window_sales` is now rounded to the cent, which also keeps
tied M scores from reordering. After that fix the test passed.

**No change to existing numbers:** `mart_rfm_segments` after the macro refactor
matches the earlier table exactly (EXCEPT ALL (0, 0) on the full data); control
totals 23 of 23; `dbt build` on the full data and the CI sample 163 pass, 0
errors; pytest 53 passed, 3 opt-in full-data tests skipped here and run
separately.

## Definitions

- One row per household × month-end, from the month of its first merchandise trip.
- Recency: days from the last trip on or before the month-end to the day after it.
- Frequency and monetary: merchandise baskets and sales in the trailing 3 months
  (`var('rfm_window_months')`).
- A month whose window starts before 1 Jan 2017 is unscored, so March 2017 is the
  first scored month and April the first migration month.
- Quintiles are ranked within each month (household_id breaks ties); the segment
  rules are the same as in `mart_rfm_segments`.

The December snapshot is not the same as `mart_rfm_segments`, which scores the
whole year: the two agree for 2,003 of 2,467 households (81%). The monthly table
answers "where was this household at the end of each month", and the annual
mart answers "where did it end the year".

## Results on the full data

| Month-end | Households scored | Stayed in segment | First trip this month |
|---|---:|---:|---:|
| Apr 2017 | 2,315 | 1,157 | 46 |
| May 2017 | 2,365 | 1,136 | 50 |
| Jun 2017 | 2,388 | 1,237 | 23 |
| Jul 2017 | 2,410 | 1,231 | 22 |
| Aug 2017 | 2,426 | 1,262 | 16 |
| Sep 2017 | 2,443 | 1,315 | 17 |
| Oct 2017 | 2,450 | 1,288 | 7 |
| Nov 2017 | 2,461 | 1,315 | 11 |
| Dec 2017 | 2,467 | 1,348 | 6 |

Where December's 259 at-risk households were at the end of November:

| November segment | Households |
|---|---:|
| 2. Loyal | 128 |
| 3. At risk (stayed) | 60 |
| 1. Champions | 48 |
| 4. New / occasional | 9 |
| 5. Lapsed | 8 |
| 6. Needs attention | 6 |

So 199 of December's 259 at-risk households were not at risk a month earlier, and
176 of them came from Loyal or Champions. Segments are descriptive groupings of
recent behaviour, so these are movements between groups, not predictions.
