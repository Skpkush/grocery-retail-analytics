# Report guide

How to read `powerbi/Retail_Analytics.pbip`: what each page answers, how to follow a number to
its cause, and what the report can't tell you. For layout and formatting, see
[`powerbi_design_guide.md`](powerbi_design_guide.md). Every number here is a DAX value that matches
SQL in [`reports/reconciliation.md`](../reports/reconciliation.md).

## Pages

| Page | Question it answers | Follow it further |
|---|---|---|
| 1. Executive Overview | How did the last quarter go, and what is the trend? | Revenue Drivers, for why |
| 2. Revenue Drivers | Did sales change because of more trips, or more spent per trip? Which departments? | Right-click a department > Department Detail; right-click a segment > Segment Movement |
| 3. Customer Analytics | Which customers bring in the sales? | |
| 4. Product Analytics | What sells, and what is bought together? | Right-click a department > Department Detail |
| 5. Store Performance | Which stores do panel households use, and how do those stores compare? | Click a store to filter the page |
| 6. Promotion Effectiveness | What is associated with promotions, and can campaign effects be measured? | Right-click a campaign test > Campaign Type Detail |
| 7. Business Recommendations | What should be done, and how sure are we? | |
| Department Detail, Segment Movement, Campaign Type Detail | Hidden pages, reached by drill-through | Back button, top right |

Executive Overview, Revenue Drivers and Store Performance share one **Quarter** slicer: choosing a
quarter on one page sets it on the others. It starts at Q4 2017. Q1 isn't offered, because the data has no quarter before it.

Each page title is a question. The green sentence under it is the answer, written by DAX from the
numbers in the filter, so it changes when you choose another quarter. On Executive Overview, the five
buttons above the trend change what it measures.

## Three journeys

### 1. Where did Q4 growth come from?

1. **Executive Overview.** Q4 sales are up 6.2% on Q3, with 1.1% fewer trips and 7.4% more spent on each.
2. Open **Revenue Drivers**. Sales rose by **+$64,390**. Fewer trips took away **−$11,909**; more spent per trip added **+$76,299**.
3. Read the department chart. **GROCERY** rose +$39,965 and **DRUG GM** +$24,172, together about the whole rise. PRODUCE fell by $5,290 and MEAT-PCKGD by $4,138. Every department added up gives the +$64,390.
4. Right-click **GROCERY** > **Drill through** > **Department Detail** for its categories and weekly sales. The quarter comes with you.

**Conclusion:** Q4 growth came from bigger baskets in Grocery and Drug GM, not from more trips. The
report shows where the growth was, not why: Q4 includes the holidays, and there is only one year of
data, so a seasonal rise can't be separated from real growth.

![Revenue Drivers](images/powerbi_2_revenue_drivers.png)

### 2. Where did the at-risk households come from?

1. On **Revenue Drivers**, the segment chart shows **259** households at risk at the end of December.
2. Right-click **3. At risk** > **Drill through** > **Segment Movement**.
3. **76.8%** of them moved in during December: **128 came from Loyal** and **48 from Champions**. Another 60 were already at risk in November.

**Conclusion:** two in three at-risk households (176 of 259) were Loyal or Champions one month earlier.
A win-back offer should go out within weeks of the drop, not at the end of the year.

These monthly segments use the last 3 months of purchases. Customer Analytics uses the whole year, so
its at-risk count (318) is different, and both are right. Segments are quintiles, so some households
move each month even when little has changed.

![Segment Movement](images/powerbi_drill_segment_movement.png)

### 3. Did Type C campaigns work?

1. On **Promotion Effectiveness**, the campaign table shows a Type C launch effect of **+$3.12** per household per week, and it's statistically significant (p = 0.03). On its own it looks like a win.
2. Right-click that row > **Drill through** > **Campaign Type Detail**.
3. The page puts the placebo test beside it: **−$5.26** before launch, when nothing had been sent. The placebo check **fails**, so the launch bar is grey.

**Conclusion:** the +$3.12 can't be read as a campaign effect, because targeted households were
already trending differently. Types A and B fail the same check. A randomised holdout would settle it
([`experiment_design.md`](experiment_design.md)).

This page takes only the campaign type from the row you click. Otherwise the click would also filter
to "Launch effect" and hide the placebo.

![Campaign Type Detail](images/powerbi_drill_campaign_type.png)

## Reading Store Performance

- Sales are to **panel households only**. They don't show how big a store is, only how much this panel spends there.
- Many stores have a handful of panel households, so one household can swing their growth. The chart and table compare only stores where **30 or more** panel households shopped in the quarter: in Q4, **96 of 248 stores**, with 91.5% of sales. The cards count every store.
- The source has no store name, region or size, so stores appear by id and can't be grouped.

## Tooltips

Hover over any chart for the measures behind it. On Revenue Drivers and Product Analytics, a department
bar opens a small page: its sales, year trend, reach, own-brand share and discount rate.

| Chart | The tooltip adds |
|---|---|
| What moved sales? | Net sales, and the trips and basket value effects |
| How did sales move through the year? | Trips and spend per trip |
| Trips or spend per trip? | Total change and net sales |
| Which customers were left? | Share that moved in during the month |
| Reach against spend per trip | Net sales vs the prior quarter, trips per household |
| What do they buy there? | Change vs the prior quarter, own-brand share, discount rate |
| How do sales move month by month? | Trips, households, change vs the prior month |
| Segment a month earlier | Share of the segment |
| Effect per household per week | 95% interval and p-value |

## Who sees what

Under row-level security, a store or district manager sees only their stores' sales and the households
that shop there. The promotion and campaign estimates are **national** and are labelled so: they stay the
same for everyone, because they pool all stores and can't be re-estimated for one
([`evidence/03_rls`](../evidence/03_rls/README.md)).

## What the report can't tell you

- **Cause.** Promotions and campaigns weren't randomised. Their results are observed associations.
- **Profit.** There is no cost or margin data.
- **The whole business.** The data covers 2,469 loyalty households in 2017.
- **Seasonality.** One year has no earlier year to compare with.
