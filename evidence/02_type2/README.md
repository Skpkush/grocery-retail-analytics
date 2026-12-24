# R2-03: a labelled Type 2 history demo with valid_from and valid_to

Acceptance from the plan: "No overlapping ranges; demo kept out of findings."
Evidence path: `snapshots/`. Both conditions pass on the full data and on the CI sample (DuckDB).

**This is a demo, not real history.** The 2017 household survey was published
once. Two later "deliveries" apply invented changes to five real households, so
the snapshot has something to record. Every invented row is labelled:
- each `change_note` starts with `DEMO:`;
- every snapshot row carries `history_label` = "DEMO: invented changes on top of the published 2017 survey";
- the model, seed and snapshot descriptions say NOT REAL HISTORY.

## What was built

| Piece | File | What it does |
|---|---|---|
| Invented changes | `seeds/type2_demo/type2_demo_household_changes.csv` | 5 changes across 2 deliveries, to households that also appear in the CI sample |
| Delivery view | `models/demo/demo_household_delivery.sql` | The survey as delivered in delivery `var('type2_demo_delivery')`: the published 801 households, plus the changes up to that delivery |
| Type 2 snapshot | `snapshots/household_history_demo.yml` | dbt snapshot (timestamp strategy on the delivery date) with columns `valid_from` and `valid_to`; the current version ends 9999-12-31 |
| Tests | the snapshot YAML, `tests/dbt/type2_demo/` | No overlapping or gapped ranges per household (`dbt_utils.mutually_exclusive_ranges`, gaps not allowed); unique (household, valid_from); one current version per household; the as-of join gives every trip at most one version, and exactly one once the household is surveyed |
| Runner | `scripts/type2_demo.py` | Drops the snapshot, replays deliveries 1, 2, 3 and 3 again, checks the version counts, writes the report, then re-parses with the demo off |
| Reset | `macros/type2_demo_reset.sql` | Drops only the snapshot, and commits (run-operation does not) |

The whole demo is switched off unless `--vars '{type2_demo: true}'` is passed
(`dbt_project.yml`). Ordinary `dbt build`, the docs and the brief never see it.

## Results

| Check | Result | Evidence |
|---|---|---|
| Replay on the full data | Versions 801 → 804 → 806 → 806, each as the changes imply. All 13 demo nodes pass after every delivery. Replaying delivery 3 adds nothing. | `type2_demo.md`, `type2_demo_full_data_run.log` |
| Replay on the CI sample | Versions 4 → 7 → 9 → 9, all tests pass. Two runs in a row give identical reports. | `type2_demo_ci_sample.md`, `type2_demo_ci_sample_run.log` |
| No overlapping ranges: negative test | On a copy of the CI warehouse, one version was stretched to overlap the next and another household's current version was closed. Three tests failed: range test 2 rows, one current version 1, as-of join 26 trips matched twice. The other 7 tests passed, and the clean warehouse passes 10 of 10. | `negative_test_overlap.log` |
| As-of join | Household 109's trips split across its three income versions: 306 / 343 / 236 lines. Household 1235's 52 lines before it was first surveyed (2017-05-01) match no version. | `type2_demo.md` |
| Demo off by default | `dbt build` is unchanged on both targets: PASS=189, NO-OP=2, TOTAL=191. Control totals 23 of 23. The default manifest has no enabled demo node. | `dbt_build_full_data_demo_off.log`, `dbt_build_ci_sample_demo_off.log`, `control_totals.log` |
| Kept out of findings | Nothing in `reports/`, `powerbi/`, `src/`, `docs/`, `analyses/`, the app, the exposures or the published models mentions the demo. `tests/test_type2_demo.py` fails if one ever does. | `tests/test_type2_demo.py` |
| Fabric | A third pass of the offline compile builds the demo's model, snapshot query and 10 tests with no connection; the T-SQL lint is clean. The far-future end date renders as `cast('9999-12-31' as datetime2(6))`. | `fabric_compile.log` |
| CI | `dbt.yml` replays the demo on the CI sample on every push. | `.github/workflows/dbt.yml` |

## Notes

- **Why the timestamp strategy.** `valid_from` is the delivery date (2017-01-01, 2017-05-01, 2017-09-01), so the history is the same on every run. The check strategy would stamp each version with the time of the run instead.
- **Why a far-future end date.** With `valid_to` = 9999-12-31 for the current version instead of NULL, the as-of join is a plain range test, `valid_from <= d < valid_to`.
- **Hard deletes are not demonstrated.** dbt closes a deleted row at the time of the snapshot run, not at a delivery date, so the result would not be reproducible.
- **Three bugs fixed while building:**
  - dbt_project.yml cannot read its own `vars`, so `var('type2_demo', false)` carries a default;
  - the first "one current version" test missed a household with no current version, and the negative test caught that;
  - `run-operation` does not commit, so the first reset's drop was rolled back.
- **Not run on Fabric.** The demo is off by default, so the R2-07 release did not include it. It compiles for Fabric offline (`../02_fabric_run/fabric_compile.md`), and dbt-fabric's snapshot supports the column names and the end date used here.
