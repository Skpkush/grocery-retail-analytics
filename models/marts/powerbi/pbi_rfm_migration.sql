-- Power BI table RFM Migration (R3-02): households moving between RFM segments from one
-- month-end to the next, from mart_rfm_migration. Joined to Date on snapshot_date (the
-- snapshot date role); the migration measures read the latest month-end in the filter.
select
    snapshot_date,
    previous_snapshot_date,
    from_segment,
    to_segment,
    is_unchanged,
    households
from {{ ref('mart_rfm_migration') }}
