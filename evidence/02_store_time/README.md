# F07: daylight saving and New Year timestamps

**Status: passed (22 Dec 2026)** on DuckDB and on Fabric. The rule: business date and retail week match the source.

The source stores times in UTC. Stores trade on US Eastern time, and the retailer's weeks start at store midnight on
Monday, so a wrong offset moves late-night sales into the wrong day, and on Sundays into the wrong week.

## Every sale in the source

| How the date is derived | Sales in the wrong retail week, of 1,469,307 |
|---|---:|
| **Store time, as the project does it** | **0** |
| Fixed 5-hour offset (ignores daylight saving) | 785 |
| Plain UTC | 34,729 |

The retailer's own week number is in the source, so this is an independent check. It runs in every build as
`assert_derived_week_matches_source_week`, on both engines. The fixed offset would also put 6,587 sales on the wrong day;
the week check sees only those that cross into another week.

534 sales are dated 1 Jan 2018 in UTC. All of them happened on 31 Dec 2017 in the store, the last at 23:01.

## Moments the data may not contain

`python scripts/store_time_check.py` compares each engine with a third source, Python's time zone database, at 2,778
moments: one second before, at and after 04:00 and 05:00 UTC for every day from 30 Dec 2016 to 2 Jan 2018, and every 15
minutes around both clock changes. DuckDB and Fabric use different functions here, and dbt unit tests run on DuckDB only.

| Engine | Wrong | Output |
|---|---:|---|
| DuckDB | 0 | `duckdb.log` |
| Fabric Warehouse | 0 | `fabric.log` |

## Tests

- `tests/test_store_time.py`: the check above on DuckDB; proof that it catches a fixed offset; and the New Year edge: a sale
  at 04:59:59 UTC on 1 Jan 2018 is dated 31 Dec 2017, and one second later it is outside the 2017 calendar and
  **blocks the build**.
- The dbt unit test `test_business_date_uses_store_local_time` now also covers both nights on which the clocks change.

No model changed: the time logic was already right.

## Limits

- **On 5 November, 01:00 to 01:59 happens twice** in store time. Sales in that hour (3 in the data) get the right date and week, but
  their local clock time does not say which of the two hours it was. `transaction_timestamp_utc` does.
- The source has one time zone for all stores. A chain with stores in several zones would need one per store.
