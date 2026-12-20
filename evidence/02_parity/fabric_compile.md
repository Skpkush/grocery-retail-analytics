# Offline Fabric compile

Compile (first build): **passed**, 34 models and 152 data tests, `--target fabric`, no connection opened.
T-SQL lint (first build): **clean** (20 DuckDB-only patterns, 186 files).

Compile (incremental run): **passed**, the 2 incremental models (and the 2 ephemeral models they inline) with their tables treated as existing, so is_incremental() is true, `--target fabric`, no connection opened.
T-SQL lint (incremental run): **clean** (20 DuckDB-only patterns, 26 files).

