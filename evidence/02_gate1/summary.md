# Gate 1 pre-check: Release 1 (branch release/1-da)

Run on 17 Dec 2026 against commit `9839337` (R1-01 to R1-10 complete). R1-11, the
gate itself (Sun 27 Dec), is the owner's checkpoint; this is the evidence for it.

| Check | Result | Log |
|---|---|---|
| Full pipeline on the full data (`python -m retail.pipeline`) | exit 0; `dbt build` PASS=189, WARN=0, ERROR=0, NO-OP=2 of 191; quality gate clean | `full_pipeline.log` |
| `dbt build --target ci` on the committed sample | exit 0; PASS=189, WARN=0, ERROR=0, NO-OP=2 of 191 | `dbt_build_ci_sample.log` |
| Control totals | 23 of 23 match | `control_totals.md` |
| pytest (default suite, copilot evals included) | 80 passed, 3 skipped (the opt-in full-data tests, run below) | `pytest.log` |
| pytest full-data tests (`RETAIL_FULL_DATA_TESTS=1`: F01 promotions recovery, full vs incremental replay, RFM snapshot) | 3 passed | `pytest_full_data.log` |
| ruff | all checks passed | |

**Regenerated outputs.** Rerunning the pipeline changed no committed report except
`reports/stats_results.json`, where six p-values moved in their last few digits
(for example 0.03239832001439971 to 0.03239832001440019): floating-point summation
order, not a data change. Every reported figure and interval was identical, so the
committed file was restored, as with earlier runs.

**Known open items, not gate failures:**

- The Power BI report text (`powerbi/Retail_Analytics.Report`, `powerbi/tools/build_report.py`),
  the Promotion Lift TMDL descriptions and `docs/powerbi_design_guide.md` still use the
  pre-Release 1 wording ("lift", "upper bound"). The README's Power BI entry point says so.
- Nothing has run on Microsoft Fabric; that is Release 2.
