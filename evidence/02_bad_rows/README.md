# F06: unknown product, negative amount, missing required field

**Status: passed (22 Dec 2026)** on the CI sample and on Fabric with the full data. The rule: an unknown product is
quarantined; the other two block the build.

The delivered data has none of these problems except the known 4,836 lines with an unknown product: no missing or blank
field, no negative quantity, sale or discount in 1,469,307 lines. So the test puts one bad value in one sales line and
runs a full `dbt build`.

## Results, one bad value at a time (CI sample)

| Bad value | Before | After |
|---|---|---|
| Unknown product | Quarantined, build passes | Same |
| Missing `product_id`, `household_id`, `basket_id`, time of sale | Blocked | Blocked |
| Missing `store_id` | Blocked, but only in the Power BI tables | Blocked at staging |
| Blank `household_id`, `store_id` | Blocked by chance: another line of the same basket disagreed | Blocked at staging |
| **Blank `product_id`** | **Passed** and went to quarantine as an "unknown product" | Blocked |
| **Blank `basket_id`** | **Passed** | Blocked |
| **Missing `sales_value`** | **Passed** | Blocked |
| **Missing `quantity`, `retail_disc`, `week`** | **Passed** | Blocked |
| Negative `sales_value` or discount | Blocked | Blocked |
| **Negative `quantity`** | **Passed** | Blocked |
| **Negative sale on an unknown product** | **Passed**: quarantined with its negative amount | Blocked |

Logs: `probe_before.log`, `probe_after.log`.

**Why a missing amount passed:** SQL sums skip missing values, on the source side and on the warehouse side alike, so the
totals still agreed to the cent. The "not negative" test ignores missing values too.

## The fix

Two dbt tests on the staging model, which holds every delivered line, including those that are later quarantined or older
than the incremental window:

- `assert_required_transaction_fields_present`: all 11 columns, missing or blank; names the field.
- `assert_no_negative_transaction_amounts`: quantity, sale and the three discounts.

dbt now runs 201 data tests (199 before). No model changed, so no published number changed.

## On Fabric

`python scripts/bad_rows_rehearsal.py`, output in `fabric_drill.log`. Neither bad delivery was published.

| Delivery (1,469,307 lines) | Result |
|---|---|
| One sale with an unknown product | Staged build passed (252 of 252). The line is in quarantine (4,837 lines, one more than before) and not in `fct_sales` (1,464,470, one fewer). Live tables untouched |
| One sale without an amount, one negative sale | **Blocked** in 69 s by both new tests; 159 later steps skipped. Live tables untouched |
| The original file | Published in 202 s, 252 of 252 passed, same row counts in all 38 tables |

## Tests

`tests/test_bad_rows.py`: the unknown product; every required field (missing, empty, only spaces) and every amount
(negative), each found by name; and a release that stays blocked, with the live tables unchanged, when the negative line is
also a quarantined one.

## Limits

- The two tests cover the sales file. The product, household and coupon files keep the key tests they had.
- A return sent as a negative quantity would block the release. The source has none. If that changes, returns need a
  business rule first.
