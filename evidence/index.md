# Evidence index

A task is done only when its acceptance test passes and its evidence is saved
here. Every entry is marked **passed**, **simulated** (run on the CI sample or a
fixture instead of the full data), **pending** or **blocked**.

## Release 1: DA case study (`release/1-da`)

| Task | What | Status | Evidence |
|---|---|---|---|
| R1-01 | Landing manifest (mode, raw hash, row count); placeholders never reused as data | passed (F02, fixture data) | `tests/test_ingest.py`, `01_baseline/failure_tests.md` |
| R1-02 | Empty-target recovery in `fct_promotions` and `fct_sales`; blocking empty-source test | passed (F01 on the full data: 20,927,744 keys; also on the CI sample) | `tests/test_incremental.py`, `01_baseline/failure_tests.md` |
| R1-03 | Replay safety: identical scans kept, rerun changes nothing, a withdrawn day or week is cleared | passed (F03, F05 on the CI sample; full vs incremental EXCEPT ALL (0, 0) both ways on the full data) | `tests/test_replay.py`, `01_baseline/failure_tests.md` |
| R1-04 | `mart_revenue_bridge` with department and own-brand drill-down | passed (Q4 − Q3 = +$64,390.19 = trips −$11,908.72 + basket value +$76,298.91, full data) | `tests/dbt/assert_revenue_bridge_closes.sql`, unit test in `models/marts/analytics/_analytics__models.yml`, `01_baseline/revenue_bridge.md` |
| R1-05 | Monthly household snapshot and `mart_rfm_migration` | passed (F08 on the CI sample and full data; no household before its first trip; every month balances) | `tests/test_rfm_snapshot.py`, `tests/dbt/assert_household_snapshot_starts_at_first_trip.sql`, `tests/dbt/assert_rfm_migration_balances.sql`, `01_baseline/rfm_migration.md` |
| R1-06 | Coupon rework: 28/56/84 days on one cohort, product-level definition, breadth table, household-clustered bootstrap | passed (every claim states population, period, sample size and a 95% interval; the published 1,036 of 2,046 is reproduced exactly) | `reports/sensitivity.md`, `reports/sensitivity.json`, `tests/test_sensitivity.py`, `tests/dbt/assert_coupon_lookbacks_reproduce_published_flag.sql` |
| R1-07 | Promotion rework: common product x store pairs, post-promotion sensitivity, observed-association wording | passed (overlap and coverage of the common pairs reported; display + mailer +224.8% published vs +192.7% on the 69,903 common pairs, -32.1 points; product-resampled intervals; published figures reproduced exactly) | `reports/sensitivity.md`, `reports/sensitivity.json`, `tests/test_sensitivity.py`, `models/marts/analytics/mart_promotion_pairs.sql` |
| R1-08 | Campaign event-study chart; corrected wording in findings, app and methodology | passed (Type C shows +$3.12 at launch beside -$5.26 before launch; all 3 types flagged unsuitable for causal claims; the event study's placebo window reproduces the published placebo exactly; coupon and promotion findings reworded from R1-06/R1-07) | `reports/findings.md`, `docs/images/campaign_event_study.svg`, `reports/event_study.json`, `tests/test_event_study.py`, `tests/dbt/assert_event_weeks_tile_the_did_panel.sql` |
| R1-09 | Experiment brief: power of a randomised holdout at 5% significance and 80% power | passed (No: a 10% holdout detects $7.23 / $21.91 / $19.88 per household per week on a typical Type A / B / C campaign and $4.44 across all 16 campaigns, against a minimum effect of $3.12; a 30% pooled holdout detects $2.88; closed form agrees with simulation, 79% power at its MDE) | `docs/experiment_design.md`, `reports/experiment_power.json`, `tests/test_experiment.py` |
| R1-10 | Executive brief, README entry points (DA / Power BI / AE), interview Q&A | passed (62 facts, each from a warehouse query, an analysis or a tested results file, listed with its check; the templates contain no typed-in numbers; SQL facts re-run to the committed values; README test counts match the dbt manifest and its findings numbers appear in the generated reports; insights coupon and promotion items reworded to match R1-06/R1-07) | `reports/executive_brief.md`, `reports/executive_brief.json`, `docs/interview_qa.md`, `tests/test_executive_brief.py` |
| Power BI wording | Report text, model descriptions and design guide brought in line with R1-06 to R1-08 before tagging v2.1 | passed (no retired claim in any report visual, TMDL file, the generator or the design guide; the saved report already has the generator's wording; recommendation cards match `findings.json`; exported promotion intervals resample products; the 58 reconciled values unchanged) | `tests/test_powerbi_wording.py`, `powerbi/tools/build_report.py --sync-text` |
| Gate 1 pre-check | Full pipeline, both dbt builds, control totals, full test suite including the full-data tests | passed (dbt 189 pass / 0 error on the full data and the CI sample; 23 of 23 control totals; pytest 80 passed + 3 full-data passed; ruff clean) | `02_gate1/summary.md` and its logs |
| R1-11 | Checkpoint without AI: rebuild the bridge, explain the clustered bootstrap, notes | pending (moved to the end of the project by the owner on 20 Dec 2026; see Plan changes) | `01_checkpoint/` |
| Baseline | Control totals on the full data | passed (23 of 23, bridge included) | `01_baseline/control_totals.md`, `scripts/control_totals.py` |

## Release 2: AE on Fabric (`release/2-fabric`)

| Task | What | Status | Evidence |
|---|---|---|---|
| R2-01 | Cross-database macros (booleans, time zone, dates, types) and a `fabric` target in `profiles.yml` | passed for DuckDB and the offline compile (30 of 30 relations identical to the Release 1 baseline, doubles to 6 dp; 34 models and 152 data tests compile for Fabric with no connection, T-SQL lint clean). Not yet run on Fabric: that is R2-07 | `02_parity/README.md`, `02_parity/duckdb_r2_vs_r1_baseline.md`, `02_parity/fabric_compile.md`, `tests/test_fabric_compile.py` |
| R2-02 | Contracts on the 14 published marts, generic `count_within_limit` test, dbt Semantic Layer, delivery freshness, slim CI | passed on DuckDB (contracts enforced: a type change stops the build; 30 of 30 relations still identical to R1; MetricFlow reproduces 22 of 22 metric checks against the control totals; freshness passes, warns at 10 days and errors at 20; slim CI builds 20 parents and tests only the changed mart). Fabric contract types are checked at the first Fabric run (R2-07); the pull-request path runs on GitHub at the next PR | `02_contracts/README.md`, `02_contracts/metric_checks.md`, `models/marts/_semantic_layer.yml`, `scripts/slim_ci.sh`, `tests/test_r2_contracts.py` |
| R2-03 | Labelled Type 2 history demo: a dbt snapshot with `valid_from` / `valid_to`, replayed over three deliveries of invented survey changes | passed on DuckDB (full data 801 → 804 → 806 → 806 versions, CI sample 4 → 7 → 9 → 9; no overlapping or gapped ranges, one current version each, as-of join unique; the same tests fail on a corrupted copy; off by default, so `dbt build` stays 189 / 191; nothing in reports, docs, the app or Power BI reads it). Not yet run on Fabric: R2-07 | `snapshots/household_history_demo.yml`, `02_type2/README.md`, `02_type2/type2_demo.md`, `scripts/type2_demo.py`, `tests/test_type2_demo.py` |
| R2-04 | Lakehouse loader (`src/retail/fabric_load.py`, delta-rs) with a Delta delivery manifest; scheduled workflow `fabric-load.yml` | passed on a local Lakehouse with the full data (first delivery 8 tables, 22,627,890 rows; **repeated delivery 8 tables unchanged, 0 rows written**, same Delta versions; every table identical to its landed file, EXCEPT ALL 0 / 0; changed, placeholder, interrupted and tampered deliveries tested). Credentials only from GitHub secrets. Not yet delivered to OneLake: R2-07 | `02_lakehouse/README.md`, `02_lakehouse/delivery_manifest.md`, `02_lakehouse/lakehouse_vs_landing.md`, `tests/test_fabric_load.py`, `.github/workflows/fabric-load.yml` |
| R2-05 | Release gating: `dbt build` into `<schema>_staging`, promotion of 22 tables in one transaction only after every test passes, `release_log` (`macros/release.sql`, `src/retail/release.py`) | passed on DuckDB. **F09**, four releases in a row on the CI sample: promoted; blocked by a failed unique test (live unchanged, EXCEPT ALL 0 / 0); promotion stopped after 5 of 22 tables and rolled back (live unchanged); retry promoted and equal to a clean build. Full data: 189 of 191 passed, 22 tables promoted, control totals 23 / 23, live identical to before (33 / 33). Fabric promotion batch compiles and lints clean; running it is R2-07 / R2-08 | `../docs/recovery.md`, `02_release/README.md`, `tests/test_release.py`, `02_release/fabric_compile.md` |
| R2-06 | `docs/fabric_setup.md`: setup steps, every setting and where its value lives, access matrix (owner Admin, service principal Contributor with no Azure role, readers Viewer), cost controls (trial, F2 paused when idle, weekly schedule, no Spark, budget alerts); `.env.example`; credential scan in CI | passed: no credential in Git, 386 tracked files and 46 commits on all branches, 0 findings; the scanner catches planted secrets of 6 formats and literal values, including one removed from the tree but still in history. Nothing created in Azure or Fabric yet: R2-07 | `../docs/fabric_setup.md`, `02_fabric_setup/README.md`, `02_fabric_setup/credential_scan.log`, `tests/test_no_credentials.py` |

## Release 3: Power BI on the Warehouse (`release/3-pbi`)

| Task | What | Status | Evidence |
|---|---|---|---|
| R3-01 | Direct Lake model generated from the Import model (Import kept as the local fallback), on 10 `pbi_*` Warehouse tables; date roles for purchase, redemption and targeting on one shared Date table; Campaign table and campaign relationships | passed on the Import model: **the original 58 values still match** (58 of 58, refreshed in Power BI Desktop from the `pbi_*` export, which is identical to the previous export, EXCEPT ALL 0 / 0); **filter matrix written** (9 single-direction relationships, no ambiguous path). Both models load offline; the Direct Lake model has not run on Fabric yet: R2-07 / R3-06 | `03_model/README.md`, `../reports/filter_matrix.md`, `../reports/reconciliation.md`, `tests/test_powerbi_model.py` |

## Failure test matrix

| ID | Release | Status | Where |
|---|---|---|---|
| F01 | R1 | passed (full data and CI sample) | `01_baseline/failure_tests.md` |
| F02 | R1 | passed (fixture data; reuse confirmed on the full data) | `01_baseline/failure_tests.md` |
| F03 | R1 | passed (CI sample and full data) | `01_baseline/failure_tests.md` |
| F05 | R1 | passed (CI sample and full data) | `01_baseline/failure_tests.md` |
| F08 | R1 | passed (CI sample and full data) | `01_baseline/rfm_migration.md` |

## Plan changes

| Date | Change | Why | Effect |
|---|---|---|---|
| 20 Dec 2026 | Release 2 and 3 work starts before R1-11, PR #1 merge and the v2.1 tag; R1-11, R2-09 and R3-07 (the checkpoints done without AI) move to the end | Owner's decision: build the complete project first, then study and pass the checkpoints | `release/2-fabric` branches from `release/1-da`, not `main`. v2.1 is not tagged until R1-11 passes, so "v2.1" is not claimed anywhere yet |
