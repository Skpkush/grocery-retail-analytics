# Offline Fabric compile

Compile (first build): **passed**, 44 models and 178 data tests, `--target fabric`, no connection opened.
T-SQL lint (first build): **clean** (20 DuckDB-only patterns, 222 files).

Compile (incremental run): **passed**, the 2 incremental models (and the 2 ephemeral models they inline) with their tables treated as existing, so is_incremental() is true, `--target fabric`, no connection opened.
T-SQL lint (incremental run): **clean** (20 DuckDB-only patterns, 26 files).

Compile (Type 2 demo): **passed**, the demo's 1 model, 1 snapshot and 10 data tests with --vars type2_demo: true, `--target fabric`, no connection opened.
T-SQL lint (Type 2 demo): **clean** (20 DuckDB-only patterns, 12 files).

Compile (release promotion): **passed**, the release log and the promotion batch (34 tables replaced in one transaction, with the rehearsal fault after 3), `--target fabric`, no connection opened.
T-SQL lint (release promotion): **clean** (20 DuckDB-only patterns, 1 files).

