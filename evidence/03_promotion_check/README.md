# F11: one promotion output altered in a test copy

**Status: passed (22 Dec 2026)** on the full data and on the CI sample. The rule: alter one promotion output in a test copy, and
the independent comparison must fail.

## The independent comparison

`python scripts/promotion_check.py` starts again from the landed source files and compares every promotion output. It differs
from the published calculation in three ways: it reads no dbt model, it uses the retailer's own week number instead of converting
dates, and it counts weeks in arrays instead of SQL joins.

| Output | What is compared |
|---|---|
| `fct_promotions` | Row count and a checksum over every value of 20,927,744 rows |
| `mart_promotion_pairs` | All 14 values of 366,900 product x store pairs; sales to a millionth of a dollar |
| `stats_results.json`, `sensitivity.json`, `powerbi_dax_results.json`; Power BI tables `analysis_promotion_lift`, `pbi_promotion_lift` | 190 figures: pairs, percentages, intervals |

**Unaltered, everything matches.** The published differences (display + mailer 224.8%, display only 129.2%, mailer only 131.1%)
were reproduced from the raw files. They remain observed associations, not effects of the promotions.

## One change at a time, in a copy of the full warehouse

Output: `drill.log`. The real warehouse is opened read-only.

| Change | Comparisons before F11 | Now |
|---|---|---|
| One pair's display + mailer sales, plus $1 | **Not noticed** | Fails, names the pair and column |
| One pair's baseline, one week fewer | **Not noticed** | Fails, names the pair and column |
| One pair deleted | Failed | Fails, names the pair |
| One listing's mailer flag turned off (1 of 20.9 million) | **Not noticed** | Fails |
| Power BI table in the warehouse: one interval bound, plus 0.1 | **Not noticed** | Fails, names the value |
| Power BI table in the warehouse: one percentage, plus 0.1 | **Not noticed** | Fails, names the value |
| Published percentage, plus 0.1 | Failed | Fails, names the value |
| Sensitivity result, plus 0.1 | **Not noticed** | Fails, names the value |
| Value captured from Power BI, plus 0.1 | Failed | Fails, names the value |

"Comparisons before F11" are the two that existed for promotion results: the pairs table against the report, rounded to 0.1%
(`tests/test_sensitivity.py`), and the captured Power BI values against the report (`tests/test_reconciliation.py`). Rounding hid
single rows, and both compared figures that share the same cleaned inputs.

## Tests

`tests/test_promotion_check.py` repeats all nine changes on the CI sample in every test run, and compares the published outputs
with the raw files when the full data is present.

## Limits

- The merchandise and promotion rules (fuel, gift cards, "a key is promoted if any listing says so") are written out a second
  time here. If a rule itself is wrong, both calculations follow it.
- The bootstrap intervals use the project's own formula, run on the recomputed pairs.
- The pair-level intervals in `stats_results.json` (`ci95_pct`) are not compared. The published intervals are the ones that
  resample products.
