# Methodology and known limitations

## Data quality decisions

- **Orphan lines:** 4,836 transaction lines ($173 of sales across 17 product IDs)
  reference products missing from the product master. They are quarantined, not
  deleted, and the quality gate reconciles landing = fact + quarantine to the cent.
- **Fuel and gift cards** are excluded from merchandise metrics. Fuel quantities
  are not units, and gift card activations are liabilities, not revenue.
- **Promotions:** 12,785 product x store x week keys appear more than once in the
  source. They are merged to one row (promoted if any listing says so).
- **Demographics** exist for 801 of 2,469 households (32%). Demographic findings
  describe surveyed households only.
- **Time zone:** source timestamps are UTC. The first version of the pipeline used
  a fixed 05:00 cut-off, and the quality gate caught 785 rows assigned to the
  wrong week during daylight saving time. Converting to US Eastern time fixed it,
  and every row now matches the retailer's week number.

## Campaign impact (difference-in-differences)

- **Design:** treated = households targeted by a campaign; control = the 910
  households never targeted by any campaign. Outcome = weekly merchandise spend.
  The pre-period is the 8 weeks before launch and the post-period is the campaign
  window. OLS with campaign fixed effects and household-clustered standard errors,
  on the 17 campaigns with 16 weeks of history inside the data.

- **Placebo test:** the same model on the 8 weeks before the pre-period. A
  significant placebo "effect" means treated and control households were already
  on different trends, so the parallel-trends assumption fails.
- **Result:** the placebo test fails for all three campaign types (p < 0.001 for
  each), so all three are unsuitable for causal claims. Type C shows +$3.12 per
  household per week at launch (95% CI +$0.26 to +$5.97) beside -$5.26 before
  launch (95% CI -$7.98 to -$2.54): the launch figure sits on top of a pre-launch
  movement of the same size, and cannot be read as a campaign effect. Types A and
  B show -$0.18 and -$0.62 at launch (intervals include zero) and -$2.75 and
  -$2.78 before launch. The campaign "lift" is therefore not identified.
- **Event study** (`src/retail/event_study.py`, chart in
  `docs/images/campaign_event_study.svg`): the same model with one week at a time
  in place of the campaign window, from 16 weeks before launch to 8 full weeks
  after it (`fct_campaign_event_weeks`). Its placebo-window estimate reproduces
  the published placebo exactly, with the sign reversed. The weekly points show
  the treated-minus-control gap moving before launch for every type.
- **Robustness:** the published model gives each campaign its own spending level
  but one shared change over time. Giving each campaign its own change instead
  moves Type C to +$3.45 at launch and -$5.59 before launch
  (`reports/event_study.json`); the conclusion does not change.
- **Recommendation:** a persistent randomised holdout from every target list, with the
  campaigns analysed together (`docs/experiment_design.md`). At 5% significance and 80%
  power a 10% holdout detects $4.44 per household per week across the 16 campaigns, not
  the $3.12 Type C showed; a 30% holdout detects $2.88.

## Coupons: redemptions following an earlier purchase (proxy)

- **Published definition:** a redemption is "habitual" when the household bought any
  product covered by that coupon in the 56 days before redeeming. Redemptions on or
  after 26 Feb 2017 are scored, so each has a full look-back: 1,036 of 2,046 (50.6%).
- **Sensitivity** (`reports/sensitivity.md`, `mart_coupon_redemption_lookbacks`):
  28, 56 and 84-day windows on one common cohort (the 2,010 redemptions with 84 days
  of history), and a product-level definition: the household bought the product it
  redeemed the coupon on. The redemption record names no product, so the redeemed
  product is a covered product bought that day with a manufacturer coupon discount;
  this identifies it for 1,073 of the 2,010.
- **Result:** any covered product 38.8% / 50.8% / 57.5% at 28 / 56 / 84 days; the
  redeemed product 16.7% / 24.9% / 30.8%. Broad coupons drive the published figure:
  for coupons covering more than 200 products, 97.3% count as habitual under it.
- **Interval:** a household-clustered bootstrap (2,000 resamples of households),
  because one household's redemptions are not independent; Wilson intervals, which
  assume independence, are shown beside it.
- **Caveat:** this is a proxy. A habitual buyer might still have bought more
  because of the coupon.

## Promotions (observed association)

- **Comparison:** each product x store pair's average weekly sales in promoted
  weeks, against the same pair's unpromoted weeks (weeks 2-52; a week with no
  sale counts as $0). Difference = sum of promoted averages / sum of baseline
  averages - 1. Published: +224.8% display + mailer, +129.2% display only, +131.1%
  mailer only.
- **Common pairs** (`reports/sensitivity.md`, `mart_promotion_pairs`): each
  published figure uses a different set of pairs. On the 69,903 pairs that had all
  three types the figures are +192.7%, +99.8% and +99.7%.
- **Post-promotion check:** leaving the 1, 2 or 4 weeks after a promotion out of
  the baseline raises every figure (display + mailer +215.4% at 4 weeks): those
  weeks sold more, not less, so there is no post-promotion dip inflating the
  comparison.
- **Interval:** a bootstrap over products (1,000 resamples), because a product's
  pairs across stores are not independent. The intervals in
  `reports/stats_results.json` resample pairs and are narrower.
- **Caveat:** promotions are not randomly assigned, so these are observed
  associations, not causal effects; the weeks around a promotion also have higher
  sales, which fits promotions timed to demand.

## Segments

- **RFM:** quintile scores on recency, frequency and monetary value; the snapshot
  date is 2018-01-01.
- **Deal dependence:** each household's share of merchandise spend bought with a
  loyalty discount.
