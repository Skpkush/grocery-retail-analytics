# Evidence index

A task is done only when its acceptance test passes and its evidence is saved
here. Every entry is marked **passed**, **simulated** (run on the CI sample or a
fixture instead of the full data), **pending** or **blocked**.

## Release 1: DA case study (`release/1-da`)

| Task | What | Status | Evidence |
|---|---|---|---|
| R1-01 | Landing manifest (mode, raw hash, row count); placeholders never reused as data | passed (F02, fixture data) | `tests/test_ingest.py`, `01_baseline/failure_tests.md` |
| R1-02 | Empty-target recovery in `fct_promotions` and `fct_sales`; blocking empty-source test | passed (F01 on the full data: 20,927,744 keys; also on the CI sample) | `tests/test_incremental.py`, `01_baseline/failure_tests.md` |
| Baseline | Control totals on the full data | passed (20 of 20) | `01_baseline/control_totals.md`, `scripts/control_totals.py` |

## Failure test matrix

| ID | Release | Status | Where |
|---|---|---|---|
| F01 | R1 | passed (full data and CI sample) | `01_baseline/failure_tests.md` |
| F02 | R1 | passed (fixture data; reuse confirmed on the full data) | `01_baseline/failure_tests.md` |
