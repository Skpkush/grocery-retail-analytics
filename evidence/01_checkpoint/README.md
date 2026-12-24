# R1-11 checkpoint: Release 1 without AI

**Owner:** you. **Budget:** about 10 hours. **Due:** before Gate 1, Sun 27 Dec 2026.

From the plan: *study Release 1; rebuild the revenue bridge without AI; explain the
clustered bootstrap out loud.* **Acceptance:** your SQL closes to the Q4 minus Q3
control totals. **Evidence:** this folder.

This kit was prepared with AI help: the checker, this guide and the empty query
file. The query, the explanation and the notes are yours, and nothing here contains
the answer.

## 1. Study (about 4 hours)

Read these in order. After each, close it and say out loud what it does.

| Read | So you can explain |
|---|---|
| `evidence/01_baseline/revenue_bridge.md` | What a trip and basket value are, and why a midpoint split leaves no remainder |
| `models/marts/analytics/mart_revenue_bridge.sql` | How the model gets from lines to quarters to effects |
| `tests/dbt/assert_revenue_bridge_closes.sql` | What would make the build fail, and why that test exists |
| `docs/methodology.md`, "Coupons" section | What "habitual" means and why it is a proxy |
| `src/retail/sensitivity.py`, `clustered_bootstrap_ci` | What is resampled, how many times, with which seed |
| `reports/sensitivity.md`, "Published figure" table | Why the households-resampled interval is wider than Wilson's |
| `reports/executive_brief.md` | Every headline number and where it comes from |

## 2. Rebuild the bridge (about 3 hours)

1. Close the model file. Write your query in `my_bridge.sql`. Time yourself.
2. Check it:

   ```powershell
   .venv\Scripts\python scripts/check_bridge.py evidence/01_checkpoint/my_bridge.sql --log
   ```

   It prints PASS or FAIL for the change, each effect and whether the effects add up,
   with a hint that points at the concept, not the SQL. `--log` records every attempt
   in `attempts.md`, failures included.
3. Repeat until all four checks pass.

## 3. Explain the clustered bootstrap out loud (about 1 hour)

Record yourself (phone audio is fine) or explain it to a friend, in under five
minutes, without notes. Cover:

- What a bootstrap interval is, in one sentence a manager would follow.
- What gets resampled here (households, not redemptions) and why.
- What goes wrong if you resample redemptions instead, and which way the interval moves.
- Why the published coupon interval is wider than the Wilson interval beside it.
- Why the promotion intervals resample products rather than product-store pairs.
- What the interval does **not** tell you (it is still a proxy, not a causal effect).

Then check yourself against `src/retail/sensitivity.py` and note anything you got wrong.

## 4. Record it (about 30 minutes)

Write `notes.md` in this folder:

- Date, time taken for the query, number of attempts.
- What you got wrong first, and what fixed it.
- Where the recording is (a file here, or a link), and what you got wrong in it.
- The answer to the gate's interview check: *Could falling trip counts and rising
  sales happen together? Show the numbers.*

Then update the R1-11 row in `evidence/index.md` yourself.

## 5. Gate 1 and the tag

Gate 1 needs every test green on the full data and the sample (done on 17 Dec,
`evidence/02_gate1/summary.md`), R1-11 passed, and v2.1 tagged. When R1-11 is done,
open `powerbi/Retail_Analytics.pbip` once to check the reworded pages. All three releases were
merged before the checkpoints (`evidence/index.md`, Plan changes), so tag Release 1's own last
commit, not `main`:

```powershell
git fetch origin
git tag -a v2.1 7650e56 -m "Release 1: DA case study"
```

Pushing the tag is your call.
