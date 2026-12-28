# Grocery Retail Analytics

![dbt build](https://github.com/Skpkush/grocery-retail-analytics/actions/workflows/dbt.yml/badge.svg)
![CI](https://github.com/Skpkush/grocery-retail-analytics/actions/workflows/ci.yml/badge.svg)
![Data pipeline](https://github.com/Skpkush/grocery-retail-analytics/actions/workflows/data-pipeline.yml/badge.svg)
![dbt](https://img.shields.io/badge/dbt-core%201.10%2B-FF694B?logo=dbt&logoColor=white)
![Microsoft Fabric](https://img.shields.io/badge/Microsoft%20Fabric-Warehouse-117865)
![Power BI](https://img.shields.io/badge/Power%20BI-Direct%20Lake-F2C811?logo=powerbi&logoColor=black)
![DuckDB](https://img.shields.io/badge/DuckDB-local%20reference-FFF000?logo=duckdb&logoColor=black)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)

**A dbt project that models 1.46 million real grocery transactions into a tested star
schema, then uses it to measure whether a retailer's loyalty discounts, coupons and
campaigns change shopping behaviour.** The same code builds on DuckDB and on Microsoft
Fabric, and a Power BI report reads the Fabric Warehouse, limited to the stores each viewer
may see.

![Power BI Executive Overview](docs/images/powerbi_1_executive_overview.png)

**[Watch the 3-minute walkthrough](https://github.com/Skpkush/grocery-retail-analytics/releases/tag/v2.3)** (captions, no sound).

## The business question

A grocery retailer spends heavily on loyalty discounts, coupon campaigns and in-store
promotions. Which households actually drive the business, and is the promotional
spending changing behaviour, or mostly discounting purchases that would have happened
anyway?

The data is 84.51° / dunnhumby's *The Complete Journey*: 1,469,307 transaction lines from
2,469 loyalty-card households over calendar year 2017, plus products, demographics,
27 campaigns, coupons and 20.9 million promotion listings.

## Start here

| You are | Read first | Then |
|---|---|---|
| A data analyst or hiring manager | [`reports/executive_brief.md`](reports/executive_brief.md): one page, every number listed with the query or test behind it | [`reports/findings.md`](reports/findings.md), [`reports/sensitivity.md`](reports/sensitivity.md), [`docs/experiment_design.md`](docs/experiment_design.md), [`docs/methodology.md`](docs/methodology.md), the queries in [`analyses/`](analyses) |
| A Power BI developer | [`powerbi/Retail_Analytics.pbip`](powerbi) and [`docs/report_guide.md`](docs/report_guide.md) | [Published report and access tests](evidence/03_service/README.md), [`docs/kpi_definitions.md`](docs/kpi_definitions.md) (SQL and DAX side by side), [`reports/reconciliation.md`](reports/reconciliation.md), [`docs/powerbi_design_guide.md`](docs/powerbi_design_guide.md) |
| An analytics engineer | [`models/`](models) and [`dbt_project.yml`](dbt_project.yml) | [First Fabric run and parity](evidence/02_fabric_run/README.md), [recovery rehearsal](evidence/02_recovery/README.md), [`macros/replace_window.sql`](macros/replace_window.sql) (incremental strategy), [`tests/dbt/`](tests/dbt), [`tests/test_incremental.py`](tests/test_incremental.py), [`tests/test_replay.py`](tests/test_replay.py), [`docs/data_quality.md`](docs/data_quality.md), [`evidence/index.md`](evidence/index.md) |
| Preparing to discuss it | [`docs/interview_qa.md`](docs/interview_qa.md) | |

---

## Architecture

```mermaid
flowchart TB
    A["8 source files<br/>(completejourney, CC0)"] -->|"python -m retail.ingest<br/>download + checksum"| B["data/landing/*.parquet"]
    B --> C["One dbt project<br/>staging → intermediate → marts"]
    T["201 data tests<br/>7 unit tests"] -.->|"dbt build"| C
    C --> E["DuckDB<br/>local reference"]
    B -->|"python -m retail.fabric_load<br/>delivery manifest"| L["Fabric Lakehouse<br/>8 Delta tables"]
    L --> S["Fabric Warehouse<br/>staging schema"]
    C --> S
    S -->|"published only if<br/>every test passes"| W["Fabric Warehouse<br/>live schema, 38 tables"]
    W -->|"Direct Lake"| F["Power BI report<br/>86 DAX measures, store-level access"]
    E --> G["Streamlit app"]
    E --> H["src/retail/stats.py<br/>DiD regression, CIs"]
    W -.->|"compared with DuckDB<br/>38 of 38 tables match"| E
```

On DuckDB, dbt reads the landed Parquet files directly, so anyone can run the project with
no load step and no cloud cost. On Fabric, it reads the Lakehouse tables. `dbt build` runs every model, data test and unit test in dependency order;
an error-level test failure stops the build before anything reaches a dashboard.

### Lineage

![dbt lineage graph](docs/images/dbt_lineage.png)

*Sources (green) → staging → intermediate → marts → the Power BI report and Streamlit
app, declared as dbt exposures (orange). Generated with `dbt docs generate`.*

| Layer | Models | Materialization | What happens here |
|---|---|---|---|
| `staging` | 8 `stg_completejourney__*` | view | One per source table: rename, cast types, trim text, convert UTC to store-local time. No joins. |
| `intermediate` | 4 `int_*` | ephemeral (views on Fabric) | Joins and business logic: product flags on each line, promotion de-duplication, RFM scores, prior-purchase look-back. |
| `marts/core` | 5 `dim_*`, 5 `fct_*`, `quarantine_transactions` | table, 2 incremental | The star schema Power BI reads. `fct_sales` and `fct_promotions` are incremental. |
| `marts/analytics` | 11 models, including `mart_revenue_bridge`, `mart_rfm_segments`, `mart_rfm_migration`, `mart_coupon_redemptions`, `mart_promotion_pairs`, `mart_campaign_did` | table | Segments and test inputs defined once, so they mean the same thing in SQL, Python and Power BI. |
| `marts/powerbi` | 13 `pbi_*` | table | One table per Power BI model table, which Direct Lake reads. |

**Incremental strategy.** `fct_sales` (1,464,471 rows) has no line-level key: identical
lines are legitimate (the same item scanned twice). So instead of merging row by row, each
run replaces whole trading days, from the latest loaded date minus a 3-day lookback. Late
lines inside that window are picked up without duplicates. `fct_promotions` (20,927,744
rows) does the same by retail week. If the source corrects older data,
a full refresh rebuilds every row behind the same tests: the default for releases on Fabric,
`python -m retail.release --full-refresh` on DuckDB.

---

## On Microsoft Fabric

Run on the full data in a private Fabric workspace (trial capacity), December 2026.

| Question | Result | Evidence |
|---|---|---|
| Does Fabric give the same numbers as DuckDB? | 38 of 38 tables and 23 of 23 control totals match, decimals to six places | [parity](evidence/03_service/access/parity_after_test.md) |
| Does loading the same files twice add rows? | No: 22,627,890 rows the first time, 0 the second | [first run](evidence/02_fabric_run/README.md) |
| What happens when a delivery is bad? | A failed test blocks it, and the live tables are untouched | [recovery](evidence/02_recovery/README.md) |
| What if publishing stops half-way? | It rolls back; the retry took 245 s and added no duplicates | [recovery](evidence/02_recovery/README.md) |
| How fast can a wrong release be undone? | 17 s with a restore point | [recovery](evidence/02_recovery/README.md) |
| Does the published report match SQL? | 170 of 170 values | [report check](evidence/03_service/values.md) |
| Does each viewer see only their stores? | Tested with a second account: denied without access, nothing without a store, one store when mapped to one | [access tests](evidence/03_service/README.md) |

Seven release attempts failed before the first good one, mostly on things only Fabric rejects. The
comparison with DuckDB then found a rounding error that every test had passed; it is fixed.

**Weekly load:** GitHub is set to deliver the source files every Monday with its own Fabric sign-in
([evidence](evidence/02_weekly_load/README.md)). It works when started by hand, but the
first scheduled run (28 Dec 2026) never started; the next is due on 4 Jan 2027. It refreshes the source
tables only: a release is started by a person.
Setup, access and cost controls are in [`docs/fabric_setup.md`](docs/fabric_setup.md), and the
recovery runbook is [`docs/recovery.md`](docs/recovery.md).

---

## Key findings

All numbers below are produced by the code in this repository on the full dataset
([`reports/findings.md`](reports/findings.md) is generated, not typed). The data has no
costs or margins, so no savings or ROI are claimed.

1. **A small group of households carries the business.** The top 10% of households
   generate 34.2% of merchandise sales. RFM "Champions" are 513 households (21%) and
   45.7% of sales. 318 "At risk" frequent shoppers, about 26 days since their last visit,
   still hold 13.4% of annual sales: the first target for a win-back offer.
2. **Half of coupon redemptions follow a purchase of something the coupon covers; for the
   redeemed product itself it is about a quarter.** 50.6% of 2,046 redemptions (95% CI
   47.8–53.4%, households resampled) came from households that bought any covered product
   in the previous 56 days, but only 24.9% (95% CI 21.9–28.3%) bought the product they
   redeemed on, where it can be identified. Recommendation: define "recent buyer" by product
   before excluding anyone from a coupon mailing, and test it with a holdout
   ([sensitivity](reports/sensitivity.md)).
3. **Campaign effects cannot be measured with this data.** All three campaign types fail
   the placebo test against the 910 never-targeted households. Type C shows +$3.12 per
   household per week at launch beside −$5.26 before launch: targeted households were
   already moving differently, so the launch figure is not a campaign effect
   ([event-study chart](docs/images/campaign_event_study.svg)). Recommendation: a randomised
   holdout from every target list, analysed across campaigns. At 5% significance and 80%
   power a 10% holdout detects $4.44 per household per week, not $3.12; detecting $3.12
   needs a 30% holdout ([experiment brief](docs/experiment_design.md)).
4. **Promoted weeks are associated with higher sales, most with a display and a mailer
   together.** Against the same product in the same store in unpromoted weeks, sales were
   224.8% higher with both (95% CI 213.3–238.0%), 129.2% with a display only and 131.1%
   with a mailer only; on the 69,903 pairs that had all three, 192.7%, 99.8% and 99.7%.
   These are observed associations: promotions are not randomly assigned.
5. **Meal ingredients are bought together.** Onions and potatoes share a basket 4.6 times
   more often than chance; onions with other vegetables and with tomatoes follow at 4.5.

---

## Data quality and testing

`dbt build` runs **201 data tests and 7 unit tests** and passes with 0 errors on
both the full data and the CI sample. The sample gives one expected warning: it doesn't contain one of the
stores in the invented user-to-store mapping. The full data gives none.

- **25 business data quality checks**, 24 of them migrated from the original Python quality gate,
  each tagged `meta.dq_check`. 18 are blocking (for example: source rows = `fct_sales` +
  quarantine, sales reconcile to the cent, the derived retail week matches the retailer's
  own week on every line). 7 track known source issues with a ceiling, as `severity: warn`
  with `warn_if` (for example, 4,836 lines whose product is missing are quarantined, not
  deleted). [`docs/data_quality.md`](docs/data_quality.md) lists each check, its live count
  and the dbt tests behind it.
- **Key tests on every mart:** `unique` + `not_null` on primary keys,
  `dbt_utils.unique_combination_of_columns` on composite grains, `relationships` on every
  foreign key, `accepted_values` on segments and categories.
- **Unit tests** check the trickiest rules on hand-built rows: store-local trading dates
  across daylight saving and New Year, fuel and gift card flags, coupon de-duplication,
  `fct_sales` rules, basket aggregation, and households without survey answers.
- **Checked against the previous pipeline.** Before retiring the old hand-run SQL, every
  dbt table was compared row by row with it on the full data: all rows match, and the
  difference-in-differences results are identical.
- **Power BI checked against SQL.** 170 values from the Power BI model are recomputed in SQL
  and all 170 match ([`reports/reconciliation.md`](reports/reconciliation.md)).

**CI.** The full dataset is never committed. [`sample_data/`](sample_data) holds 9 whole
households (5,899 transaction lines) picked across six strata (targeted or not, survey or
not, coupon redeemer or not), plus the rows of every other table they touch.
[`.github/workflows/dbt.yml`](.github/workflows/dbt.yml) runs `dbt build --target ci` and
`dbt docs generate` on it on every push. A second workflow runs the whole pipeline on the
real data.

---

## The Power BI report

Seven pages, each titled with a business question and answered in one sentence that DAX writes from
the filtered numbers, plus three drill-through pages (department, customer segment, campaign type). [`docs/report_guide.md`](docs/report_guide.md) walks
through three questions from headline to cause: where Q4 growth came from, where at-risk
households came from, and why the Type C campaign result can't be trusted.
The published report reads the Fabric Warehouse through Direct Lake. The copy in this repository reads
the same marts from Parquet files (`src/retail/export_powerbi.py`), so it opens without a Fabric account.
The pictures below come from the published report.

| | |
|---|---|
| ![Revenue Drivers](docs/images/powerbi_2_revenue_drivers.png) | ![Store Performance](docs/images/powerbi_5_store_performance.png) |
| **Revenue Drivers:** the sales change split into trips and spend per trip, with a waterfall of the year. | **Store Performance:** stores with 30+ panel households compared on reach, basket value and growth. |
| ![Customer Analytics](docs/images/powerbi_3_customer_analytics.png) | ![Promotion Effectiveness](docs/images/powerbi_6_promotion_effectiveness.png) |
| **Customer Analytics:** each segment's share of households beside its share of sales. | **Promotion Effectiveness:** promoted weeks with 95% intervals, and each campaign's launch effect beside the placebo it fails. |

The model is a star schema (Sales fact with Product, Household, Store and Date dimensions)
with 86 DAX measures, including a revenue bridge (trips and basket value effects by department)
and RFM migration; a Time Comparison calculation group (quarter, month, to-date, week and
rolling 4-week items) and a Metric field parameter; the report layout is generated from code
([`powerbi/tools/build_report.py`](powerbi/tools/build_report.py)). The same model runs in
Direct Lake on the Fabric Warehouse ([`powerbi/tools/make_direct_lake.py`](powerbi/tools/make_direct_lake.py));
[`reports/filter_matrix.md`](reports/filter_matrix.md) shows what each slicer filters.
Row-level security by store (role Store Scope, with a synthetic user-to-store mapping)
limits a store or district manager to their stores' sales and the households that shop
there; [`reports/rls_f10.md`](reports/rls_f10.md) checks one store, several stores and an
unmapped user against SQL, drill-through included.
In Power BI Desktop the median page loads in 323 ms with an empty cache
([`reports/performance.md`](reports/performance.md)); one KPI card is just over the 500 ms limit for a visual.

---

## The app

**[Open the live app](https://grocery-retail-analytics-gej2xcqxwhwypm7lvjhher.streamlit.app/)**, with no
sign-in. Each analysis page asks a business question and answers it in a sentence, then shows the
evidence. The overview compares any quarter of 2017 with the one before. Visitors can also ask
questions in plain English, run read-only SQL, and see the data checks and the comparison of Power BI
with SQL. If nobody has opened it for 12 hours, Streamlit shows a sleeping page: press the button to
wake it, which took about 40 seconds when timed.

![Overview page of the Streamlit app](docs/images/streamlit_overview.png)

---

## Tech stack

- **Transformation and testing:** dbt-core, dbt-duckdb, dbt-fabric, dbt_utils, dbt_expectations
- **Platform:** Microsoft Fabric (Lakehouse, Warehouse, Direct Lake), with DuckDB as the local reference
- **Analysis:** SQL, Python (pandas, statsmodels for the DiD regression, NumPy bootstrap)
- **Reporting:** Power BI (DAX, Direct Lake, row-level security), Streamlit, Plotly
- **Quality:** dbt tests and unit tests, pytest, ruff, GitHub Actions

---

## Run it locally

Needs Python 3.11. From the repository root:

```bash
pip install -r requirements.txt -e .   # 1. install dbt-duckdb and the retail package
python -m retail.ingest                # 2. download the source data (a few minutes)
dbt deps && dbt build                  # 3. build and test every model
```

- **No download:** `dbt deps && dbt build --target ci` runs everything on the committed sample.
- **Everything else** (statistics, reports, docs, Power BI export): `python -m retail.pipeline`.
- **Docs and lineage:** `dbt docs generate && dbt docs serve`.
- **App:** `streamlit run app.py`.
- **App in Docker:** `docker build --build-arg SKIP=promotions -t retail-analytics .`, then
  `docker run -p 8501:8501 retail-analytics` and open http://localhost:8501. The build downloads the
  data and runs dbt with its tests.
- **Power BI:** open `powerbi/Retail_Analytics.pbip`, point the `DataFolder` parameter at
  `powerbi/data/`, then refresh.
- **On your own Fabric workspace:** follow [`docs/fabric_setup.md`](docs/fabric_setup.md).
- With less than about 8 GB of RAM, set `RETAIL_SKIP_TABLES=promotions` before step 2 to
  skip the 20.9M-row promotions file.

---

## Folder structure

```text
models/
  staging/          stg_* views, one per source, plus _sources.yml
  intermediate/     int_* ephemeral models: joins and business logic
  marts/core/       dim_* and fct_* star schema (fct_sales, fct_promotions incremental)
  marts/analytics/  RFM segments, coupon redemptions, basket affinity, DiD panel and summary
  marts/powerbi/    pbi_* tables, one per Power BI model table (Direct Lake reads them on Fabric)
  exposures.yml     Power BI report and Streamlit app
app.py              Streamlit app (look and shared parts in src/retail/ui.py, theme in .streamlit/)
  marts/_semantic_layer.yml  dbt Semantic Layer: 6 semantic models, 16 metrics (MetricFlow)
tests/dbt/          17 singular dbt tests
tests/dbt/generic/  count_within_limit: a known source limitation, tolerated up to a ceiling
seeds/powerbi/      statistics the report shows (promotion lift, campaign tests), from src/retail/stats.py
snapshots/          Type 2 history demo (invented changes, off by default): scripts/type2_demo.py
analyses/           13 business-question queries (dbt analyses, use ref())
sample_data/        CI sample (CSV), rebuilt by scripts/make_ci_sample.py
src/retail/         ingest, Lakehouse loader, dbt and release runners, quality report, statistics, Power BI export, app logic
tests/              pytest suite (warehouse, reconciliation, SQL guard, copilot)
powerbi/            Power BI project (PBIP): Import model, generated Direct Lake model, report builder, filter matrix
docs/               data model, data quality, KPI definitions, methodology, recovery runbook, Fabric setup and access, experiment brief, interview Q&A, screenshots
reports/            generated executive brief, findings, sensitivity, insights, reconciliation and report speed
dbt_project.yml  packages.yml  profiles.yml (no secrets: Fabric settings come from environment variables)
```

---

## Limitations

- **Panel households, not total store sales:** the data covers 2,469 loyalty-card households.
- **One year only,** so there are no year-on-year comparisons or reliable seasonality.
- **No cost data,** so nothing here measures margin or profit.
- **Nothing was randomised.** Promotion results are observed associations; campaign impact
  cannot be identified at all (finding 3).
- **The published report is private.** It runs on a time-limited Fabric trial, so the evidence is saved
  as files here. The user-to-store mapping is invented, and one account and one store were tested online.
- **Demographics cover a minority:** 801 of 2,469 households answered the survey.

## Data

*The Complete Journey* by 84.51° (dunnhumby), via the CC0-licensed
[`completejourney`](https://github.com/bradleyboehmke/completejourney) package. The raw data
is downloaded at run time and is not stored in this repository.

Built by Sumit Kumar Prajapat ([@Skpkush](https://github.com/Skpkush)).
