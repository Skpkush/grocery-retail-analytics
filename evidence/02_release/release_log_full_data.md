# Release log on the full-data DuckDB warehouse

| release_id | status | tables_promoted | detail | logged_at |
|---|---|---:|---|---|
| 20261221T093654Z-657b592 | promoted | 22 | main_staging -> main | 2026-12-21 15:08:00 |
| 20261221T095809Z-657b592 | promoted | 22 | main_staging -> main | 2026-12-21 09:59:09 |

The release_id carries the UTC start time. The first release wrote `logged_at` in local
time (IST, UTC+5:30); this was found here and fixed before the second release, which logs UTC.

`main_staging` after the releases: 22 base tables, 8 views.
