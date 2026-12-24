# KPI definitions

_Generated from `src/retail/metrics.py` (SQL metric layer) and the Power BI TMDL files. The two sides are reconciled value-by-value in `reports/reconciliation.md`._

All KPIs use **merchandise only** (`is_merch`: fuel, gift cards and non-merchandise excluded) and the panel households' purchases, not total store sales.

## Core KPIs: SQL and DAX

### Net Sales

Merchandise sales the retailer received.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(SUM(s.sales_value), 2)
```

DAX (Power BI):

```dax
SUM ( Sales[sales_value] )
```

### Gross Sales

Shelf-price sales before retailer-funded discounts.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(SUM(s.gross_sales), 2)
```

DAX (Power BI):

```dax
SUM ( Sales[gross_sales] )
```

### Retailer Discount

Loyalty discounts plus coupon matches, funded by the retailer.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(SUM(s.retail_disc + s.coupon_match_disc), 2)
```

DAX (Power BI):

```dax
SUM ( Sales[retail_disc] ) + SUM ( Sales[coupon_match_disc] )
```

### Manufacturer Coupons

Manufacturer-funded coupon value.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(SUM(s.coupon_disc), 2)
```

DAX (Power BI):

```dax
SUM ( Sales[coupon_disc] )
```

### Discount Rate %

Retailer-funded discount as a percent of gross sales.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(100.0 * SUM(s.retail_disc + s.coupon_match_disc) / NULLIF(SUM(s.gross_sales), 0), 1)
```

DAX (Power BI):

```dax
DIVIDE ( [Retailer Discount], [Gross Sales] )
```

### Baskets

Shopping trips.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
COUNT(DISTINCT s.basket_id)
```

DAX (Power BI):

```dax
DISTINCTCOUNT ( Sales[basket_id] )
```

### Households

Households that shopped.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
COUNT(DISTINCT s.household_id)
```

DAX (Power BI):

```dax
DISTINCTCOUNT ( Sales[household_id] )
```

### Units Sold

Units sold (fuel excluded).

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
SUM(s.units)
```

DAX (Power BI):

```dax
SUM ( Sales[units] )
```

### Avg Basket Value

Net sales per basket.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(SUM(s.sales_value) / NULLIF(COUNT(DISTINCT s.basket_id), 0), 2)
```

DAX (Power BI):

```dax
DIVIDE ( [Net Sales], [Baskets] )
```

### Units per Basket

Units per basket.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(SUM(s.units) / NULLIF(COUNT(DISTINCT s.basket_id), 0), 2)
```

DAX (Power BI):

```dax
DIVIDE ( [Units Sold], [Baskets] )
```

### Sales per Household

Net sales per shopping household.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(SUM(s.sales_value) / NULLIF(COUNT(DISTINCT s.household_id), 0), 2)
```

DAX (Power BI):

```dax
DIVIDE ( [Net Sales], [Households] )
```

### Private Label Share %

Share of net sales from the retailer's own brand.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(100.0 * SUM(CASE WHEN p.brand = 'Private' THEN s.sales_value END) / NULLIF(SUM(s.sales_value), 0), 1)
```

DAX (Power BI):

```dax
DIVIDE ( CALCULATE ( [Net Sales], Product[brand] = "Private" ), [Net Sales] )
```

### Promo Sales Share %

Share of net sales sold with a loyalty discount.

SQL (metric layer, `s` = fct_sales, `p` = dim_product):

```sql
ROUND(100.0 * SUM(CASE WHEN s.retail_disc > 0 THEN s.sales_value END) / NULLIF(SUM(s.sales_value), 0), 1)
```

DAX (Power BI):

```dax
DIVIDE ( CALCULATE ( [Net Sales], Sales[retail_disc] > 0 ), [Net Sales] )
```

## Other Power BI measures

| Measure | DAX |
| --- | --- |
| Affinity Lift | `MAX ( 'Basket Affinity'[lift] )` |
| Avg Basket QoQ % | `VAR Prior = CALCULATE ( [Avg Basket Value], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) RETURN DIVIDE ( [Avg Basket Value] - Prior, Prior )` |
| Axis End Sales | `CEILING ( 1.03 * MAXX ( DISTINCT ( 'Date'[quarter_name] ), [Net Sales] ), 1000 )` |
| Axis Start Sales | `FLOOR ( 0.93 * MINX ( DISTINCT ( 'Date'[quarter_name] ), [Net Sales] ), 1000 )` |
| Baskets QoQ % | `VAR Prior = CALCULATE ( [Baskets], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) RETURN DIVIDE ( [Baskets] - Prior, Prior )` |
| Baskets per Household | `DIVIDE ( [Baskets], [Households] )` |
| Bridge Basket Value Effect | `VAR T2 = [Bridge Trips] VAR T1 = CALCULATE ( [Bridge Trips], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) VAR S2 = [Net Sales] VAR S1 = CALCULATE ( [Net Sales], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) RETURN IF ( HASONEVALUE ( 'Date'[quarter_number] ) && T1 > 0 && T2 > 0, ( DIVIDE ( S2, T2 ) - DIVIDE ( S1, T1 ) ) * ( T1 + T2 ) / 2 )` |
| Bridge Sales Change | `VAR Prior = CALCULATE ( [Net Sales], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) VAR Trips1 = CALCULATE ( [Bridge Trips], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) RETURN IF ( HASONEVALUE ( 'Date'[quarter_number] ) && Trips1 > 0, [Net Sales] - Prior )` |
| Bridge Trips | `CALCULATE ( [Baskets], REMOVEFILTERS ( Product ) )` |
| Bridge Trips Effect | `VAR T2 = [Bridge Trips] VAR T1 = CALCULATE ( [Bridge Trips], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) VAR S2 = [Net Sales] VAR S1 = CALCULATE ( [Net Sales], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) RETURN IF ( HASONEVALUE ( 'Date'[quarter_number] ) && T1 > 0 && T2 > 0, ( T2 - T1 ) * ( DIVIDE ( S1, T1 ) + DIVIDE ( S2, T2 ) ) / 2 )` |
| Campaign Effect | `SELECTEDVALUE ( 'Campaign Tests'[effect_per_household_week] )` |
| Campaign Reading | `SWITCH ( [Placebo Check], "Fails", "Can't be read as a campaign effect: targeted households were already trending differently before launch.", "Passes", "Placebo passed: read the launch effect with its 95% interval." )` |
| Category Sales Share % | `DIVIDE ( [Net Sales], CALCULATE ( [Net Sales], REMOVEFILTERS ( Product ) ) )` |
| Color Basket Value QoQ | `IF ( [Avg Basket QoQ %] >= 0, "#15803D", "#B91C1C" )` |
| Color Baskets QoQ | `IF ( [Baskets QoQ %] >= 0, "#15803D", "#B91C1C" )` |
| Color Bridge Change | `IF ( [Bridge Sales Change] >= 0, "#0F766E", "#D97706" )` |
| Color Campaign Test | `IF ( SELECTEDVALUE ( 'Campaign Tests'[test] ) = "Placebo (pre-launch)", "#D97706", IF ( [Placebo Check] = "Passes", "#0F766E", "#94A3B8" ) )` |
| Color Discount Change | `IF ( [Discount Rate Change pts] <= 0, "#15803D", "#B91C1C" )` |
| Color Effect | `IF ( SELECTEDVALUE ( 'Campaign Tests'[effect_per_household_week] ) < 0, "#B91C1C", "#15803D" )` |
| Color Households QoQ | `IF ( [Households QoQ %] >= 0, "#15803D", "#B91C1C" )` |
| Color Placebo Highlight | `IF ( SELECTEDVALUE ( 'Campaign Tests'[test] ) = "Placebo (pre-launch)" && SELECTEDVALUE ( 'Campaign Tests'[significant] ) = TRUE (), "#FEF3C7", "#FFFFFF" )` |
| Color RFM Segment | `SWITCH ( SELECTEDVALUE ( Household[rfm_segment] ), "1. Champions", "#0F766E", "3. At risk", "#D97706", "#94A3B8" )` |
| Color Sales QoQ | `IF ( [Net Sales QoQ %] >= 0, "#15803D", "#B91C1C" )` |
| Discount Rate Change pts | `VAR Prior = CALCULATE ( [Discount Rate %], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) RETURN IF ( NOT ISBLANK ( Prior ), ( [Discount Rate %] - Prior ) * 100 )` |
| Effect CI High | `SELECTEDVALUE ( 'Campaign Tests'[ci_high] )` |
| Effect CI Low | `SELECTEDVALUE ( 'Campaign Tests'[ci_low] )` |
| Habitual Redemption % | `DIVIDE ( [Habitual Redemptions], [Scored Redemptions] )` |
| Habitual Redemptions | `CALCULATE ( COUNTROWS ( 'Coupon Redemptions' ), 'Coupon Redemptions'[is_scored] = TRUE (), 'Coupon Redemptions'[is_habitual] = TRUE () )` |
| Headline Customers | `VAR C = CALCULATE ( [Segment Sales Share %], Household[rfm_segment] = "1. Champions" ) VAR H = CALCULATE ( [Segment Household Share %], Household[rfm_segment] = "1. Champions" ) VAR R = CALCULATE ( [Segment Sales Share %], Household[rfm_segment] = "3. At risk" ) RETURN "Champions are " & FORMAT ( ABS ( H ), "0.0%", "en-US" ) & " of households and " & FORMAT ( ABS ( C ), "0.0%", "en-US" ) & " of sales. At-risk households still hold " & FORMAT ( ABS ( R ), "0.0%", "en-US" ) & "."` |
| Headline Department | `VAR D = SELECTEDVALUE ( Product[department] ) VAR Share = [Category Sales Share %] VAR Sales = [Net Sales] RETURN IF ( NOT ISBLANK ( D ), SUBSTITUTE ( UPPER ( LEFT ( D, 1 ) ) & LOWER ( MID ( D, 2, 60 ) ), " gm", " GM" ) & ": " & IF ( ABS ( Sales ) >= 1000000, "$" & FORMAT ( ABS ( Sales ) / 1000000, "0.00", "en-US" ) & "M", "$" & FORMAT ( ABS ( Sales ) / 1000, "0.0", "en-US" ) & "K" ) & " in sales, " & FORMAT ( ABS ( Share ), "0.0%", "en-US" ) & " of all sales.", "Every department. Right-click one on Revenue Drivers or Product Analytics to see it alone." )` |
| Headline Drivers | `VAR T = [Bridge Trips Effect] VAR B = [Bridge Basket Value Effect] VAR Dept = ADDCOLUMNS ( ALLNOBLANKROW ( Product[department] ), "@c", [Bridge Sales Change] ) VAR Up = TOPN ( 1, Dept, [@c], DESC ) VAR Down = TOPN ( 1, Dept, [@c], ASC ) VAR UpName = SUBSTITUTE ( UPPER ( LEFT ( MAXX ( Up, Product[department] ), 1 ) ) & LOWER ( MID ( MAXX ( Up, Product[department] ), 2, 60 ) ), " gm", " GM" ) VAR UpValue = MAXX ( Up, [@c] ) VAR DownName = SUBSTITUTE ( UPPER ( LEFT ( MAXX ( Down, Product[department] ), 1 ) ) & LOWER ( MID ( MAXX ( Down, Product[department] ), 2, 60 ) ), " gm", " GM" ) VAR DownValue = MINX ( Down, [@c] ) RETURN IF ( NOT ISBLANK ( T ), "Spend per trip " & IF ( B >= 0, "added ", "took away " ) & IF ( ABS ( B ) >= 1000000, "$" & FORMAT ( ABS ( B ) / 1000000, "0.00", "en-US" ) & "M", "$" & FORMAT ( ABS ( B ) / 1000, "0.0", "en-US" ) & "K" ) & "; the number of trips " & IF ( T >= 0, "added ", "took away " ) & IF ( ABS ( T ) >= 1000000, "$" & FORMAT ( ABS ( T ) / 1000000, "0.00", "en-US" ) & "M", "$" & FORMAT ( ABS ( T ) / 1000, "0.0", "en-US" ) & "K" ) & ". " & UpName & IF ( UpValue >= 0, " rose ", " fell " ) & IF ( ABS ( UpValue ) >= 1000000, "$" & FORMAT ( ABS ( UpValue ) / 1000000, "0.00", "en-US" ) & "M", "$" & FORMAT ( ABS ( UpValue ) / 1000, "0.0", "en-US" ) & "K" ) & ", " & DownName & IF ( DownValue >= 0, " rose ", " fell " ) & IF ( ABS ( DownValue ) >= 1000000, "$" & FORMAT ( ABS ( DownValue ) / 1000000, "0.00", "en-US" ) & "M", "$" & FORMAT ( ABS ( DownValue ) / 1000, "0.0", "en-US" ) & "K" ) & "." )` |
| Headline Overview | `VAR Q = SELECTEDVALUE ( 'Date'[quarter_name] ) VAR S = [Net Sales QoQ %] VAR T = [Baskets QoQ %] VAR B = [Avg Basket QoQ %] VAR Sales = [Net Sales] RETURN IF ( NOT ISBLANK ( S ), Q & " sales " & IF ( S >= 0, "rose ", "fell " ) & FORMAT ( ABS ( S ), "0.0%", "en-US" ) & " to " & IF ( ABS ( Sales ) >= 1000000, "$" & FORMAT ( ABS ( Sales ) / 1000000, "0.00", "en-US" ) & "M", "$" & FORMAT ( ABS ( Sales ) / 1000, "0.0", "en-US" ) & "K" ) & ": " & FORMAT ( ABS ( T ), "0.0%", "en-US" ) & IF ( T >= 0, " more", " fewer" ) & " trips, " & FORMAT ( ABS ( B ), "0.0%", "en-US" ) & IF ( B >= 0, " more", " less" ) & " spent on each." )` |
| Headline Products | `VAR D = TOPN ( 1, ADDCOLUMNS ( ALLNOBLANKROW ( Product[department] ), "@s", [Net Sales] ), [@s], DESC ) VAR C = TOPN ( 1, ADDCOLUMNS ( ALLNOBLANKROW ( Product[product_category] ), "@s", [Net Sales] ), [@s], DESC ) VAR DShare = DIVIDE ( MAXX ( D, [@s] ), CALCULATE ( [Net Sales], REMOVEFILTERS ( Product ) ) ) RETURN SUBSTITUTE ( UPPER ( LEFT ( MAXX ( D, Product[department] ), 1 ) ) & LOWER ( MID ( MAXX ( D, Product[department] ), 2, 60 ) ), " gm", " GM" ) & " brings in " & FORMAT ( ABS ( DShare ), "0.0%", "en-US" ) & " of sales. " & SUBSTITUTE ( UPPER ( LEFT ( MAXX ( C, Product[product_category] ), 1 ) ) & LOWER ( MID ( MAXX ( C, Product[product_category] ), 2, 60 ) ), " gm", " GM" ) & " is the largest category, at " & IF ( ABS ( MAXX ( C, [@s] ) ) >= 1000000, "$" & FORMAT ( ABS ( MAXX ( C, [@s] ) ) / 1000000, "0.00", "en-US" ) & "M", "$" & FORMAT ( ABS ( MAXX ( C, [@s] ) ) / 1000, "0.0", "en-US" ) & "K" ) & "."` |
| Headline Promotions | `VAR Types = COUNTROWS ( ALL ( 'Campaign Tests'[campaign_type] ) ) VAR Failing = COUNTROWS ( FILTER ( ALL ( 'Campaign Tests'[campaign_type] ), [Placebo Check] = "Fails" ) ) + 0 RETURN "Products sold more in promoted weeks. Campaign effects can't be read: " & Failing & " of " & Types & " campaign types fail the placebo check."` |
| Headline Segment | `VAR S = SELECTEDVALUE ( 'RFM Migration'[to_segment] ) VAR Moved = [Moved In %] RETURN IF ( NOT ISBLANK ( S ), MID ( S, 4, 50 ) & ": " & FORMAT ( [Migrating Households], "#,0", "en-US" ) & " households, and " & FORMAT ( ABS ( Moved ), "0.0%", "en-US" ) & " of them arrived during the month.", "Every segment. Right-click one on Revenue Drivers to see where its households came from." )` |
| Headline Stores | `VAR Share = [Sales in Stores with 30+ Households %] RETURN FORMAT ( [Stores with 30+ Households], "0", "en-US" ) & " of " & FORMAT ( [Stores with Sales], "0", "en-US" ) & " stores had 30 or more panel households, and they took " & FORMAT ( ABS ( Share ), "0.0%", "en-US" ) & " of sales."` |
| Household Redemption Rate % | `VAR Redeemers = SUMX ( VALUES ( 'Campaign Targets'[campaign_id] ), VAR c = 'Campaign Targets'[campaign_id] RETURN CALCULATE ( DISTINCTCOUNT ( 'Coupon Redemptions'[household_id] ), 'Coupon Redemptions'[campaign_id] = c ) ) RETURN DIVIDE ( Redeemers, [Targeted Households] )` |
| Households QoQ % | `VAR Prior = CALCULATE ( [Households], DATEADD ( 'Date'[date_key], -1, QUARTER ) ) RETURN DIVIDE ( [Households] - Prior, Prior )` |
| Launch Effect | `CALCULATE ( [Campaign Effect], 'Campaign Tests'[test] = "Launch effect" )` |
| Lift CI High % | `DIVIDE ( MAX ( 'Promotion Lift'[ci_high_pct] ), 100 )` |
| Lift CI Low % | `DIVIDE ( MAX ( 'Promotion Lift'[ci_low_pct] ), 100 )` |
| Loyalty Discount Sales | `CALCULATE ( [Net Sales], Sales[retail_disc] > 0 )` |
| Migrating Households | `VAR LastSnapshot = CALCULATE ( MAX ( 'RFM Migration'[snapshot_date] ), REMOVEFILTERS ( 'RFM Migration'[from_segment], 'RFM Migration'[to_segment], 'RFM Migration'[is_unchanged] ) ) RETURN CALCULATE ( COUNTROWS ( 'RFM Migration' ), 'RFM Migration'[snapshot_date] = LastSnapshot )` |
| Moved In % | `DIVIDE ( CALCULATE ( [Migrating Households], 'RFM Migration'[is_unchanged] = FALSE () ), [Migrating Households] )` |
| Net Sales MoM % | `VAR Prior = CALCULATE ( [Net Sales], DATEADD ( 'Date'[date_key], -1, MONTH ) ) RETURN IF ( HASONEVALUE ( 'Date'[month_name] ), DIVIDE ( [Net Sales] - Prior, Prior ) )` |
| Net Sales PQ | `CALCULATE ( [Net Sales], DATEADD ( 'Date'[date_key], -1, QUARTER ) )` |
| Net Sales QoQ % | `DIVIDE ( [Net Sales] - [Net Sales PQ], [Net Sales PQ] )` |
| Placebo Check | `VAR Significant = CALCULATE ( SELECTEDVALUE ( 'Campaign Tests'[significant] ), 'Campaign Tests'[test] = "Placebo (pre-launch)" ) RETURN IF ( NOT ISBLANK ( [Placebo Effect] ), IF ( Significant, "Fails", "Passes" ) )` |
| Placebo Effect | `CALCULATE ( [Campaign Effect], 'Campaign Tests'[test] = "Placebo (pre-launch)" )` |
| Prior Segment Share % | `DIVIDE ( [Migrating Households], CALCULATE ( [Migrating Households], REMOVEFILTERS ( 'RFM Migration'[from_segment], 'RFM Migration'[is_unchanged] ) ) )` |
| Product Penetration % | `DIVIDE ( [Households], COUNTROWS ( ALLNOBLANKROW ( Household ) ) )` |
| Promotion Lift % | `DIVIDE ( MAX ( 'Promotion Lift'[lift_pct] ), 100 )` |
| Redemptions | `COUNTROWS ( 'Coupon Redemptions' )` |
| Repeat Household Rate % | `VAR HH = ADDCOLUMNS ( VALUES ( Sales[household_id] ), "@trips", CALCULATE ( DISTINCTCOUNT ( Sales[basket_id] ) ) ) RETURN DIVIDE ( COUNTROWS ( FILTER ( HH, [@trips] >= 2 ) ), COUNTROWS ( HH ) )` |
| Rolling 4-Week Sales | `VAR Wk = MAX ( 'Date'[retail_week] ) VAR Weeks = CALCULATETABLE ( VALUES ( 'Date'[retail_week] ), REMOVEFILTERS ( 'Date' ), 'Date'[retail_week] > Wk - 4, 'Date'[retail_week] <= Wk, 'Date'[days_in_week] = 7 ) RETURN IF ( COUNTROWS ( Weeks ) = 4, AVERAGEX ( Weeks, VAR w = 'Date'[retail_week] RETURN CALCULATE ( [Net Sales], REMOVEFILTERS ( 'Date' ), 'Date'[retail_week] = w ) ) )` |
| Sales Change Share % | `DIVIDE ( ABS ( [Bridge Sales Change] ), CALCULATE ( [Net Sales], REMOVEFILTERS ( Product ) ) )` |
| Sales in Stores with 30+ Households % | `DIVIDE ( CALCULATE ( [Net Sales], FILTER ( VALUES ( Sales[store_id] ), [Households] >= 30 ) ), [Net Sales] )` |
| Scored Redemptions | `CALCULATE ( COUNTROWS ( 'Coupon Redemptions' ), 'Coupon Redemptions'[is_scored] = TRUE () )` |
| Segment Household Share % | `DIVIDE ( [Households], CALCULATE ( [Households], REMOVEFILTERS ( Household ) ) )` |
| Segment Sales Share % | `DIVIDE ( [Net Sales], CALCULATE ( [Net Sales], REMOVEFILTERS ( Household ) ) )` |
| Spark Avg Basket Value | `VAR Months = ADDCOLUMNS ( CALCULATETABLE ( DISTINCT ( 'Date'[month_number] ), REMOVEFILTERS ( 'Date' ) ), "@v", VAR m = 'Date'[month_number] RETURN CALCULATE ( [Avg Basket Value], REMOVEFILTERS ( 'Date' ), 'Date'[month_number] = m ) ) VAR Lo = MINX ( Months, [@v] ) VAR Hi = MAXX ( Months, [@v] ) VAR Points = ADDCOLUMNS ( Months, "@x", 4 + ( 'Date'[month_number] - 1 ) * 192 / 11, "@y", 32 - 26 * DIVIDE ( [@v] - Lo, Hi - Lo, 0.5 ) ) VAR Chosen = DISTINCT ( 'Date'[month_number] ) VAR Line = CONCATENATEX ( Points, FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR Part = CONCATENATEX ( FILTER ( Points, 'Date'[month_number] IN Chosen ), FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR LastPoint = TOPN ( 1, FILTER ( Points, 'Date'[month_number] IN Chosen ), 'Date'[month_number], DESC ) RETURN "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 36'><polygon points='4,36 " & Line & " 196,36' fill='%23F1F5F9'/><polyline points='" & Line & "' fill='none' stroke='%23CBD5E1' stroke-width='2' stroke-linejoin='round'/><polyline points='" & Part & "' fill='none' stroke='%230F766E' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/><circle cx='" & FORMAT ( MAXX ( LastPoint, [@x] ), "0.0", "en-US" ) & "' cy='" & FORMAT ( MAXX ( LastPoint, [@y] ), "0.0", "en-US" ) & "' r='4' fill='%230F766E' stroke='white' stroke-width='1.5'/></svg>"` |
| Spark Baskets | `VAR Months = ADDCOLUMNS ( CALCULATETABLE ( DISTINCT ( 'Date'[month_number] ), REMOVEFILTERS ( 'Date' ) ), "@v", VAR m = 'Date'[month_number] RETURN CALCULATE ( [Baskets], REMOVEFILTERS ( 'Date' ), 'Date'[month_number] = m ) ) VAR Lo = MINX ( Months, [@v] ) VAR Hi = MAXX ( Months, [@v] ) VAR Points = ADDCOLUMNS ( Months, "@x", 4 + ( 'Date'[month_number] - 1 ) * 192 / 11, "@y", 32 - 26 * DIVIDE ( [@v] - Lo, Hi - Lo, 0.5 ) ) VAR Chosen = DISTINCT ( 'Date'[month_number] ) VAR Line = CONCATENATEX ( Points, FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR Part = CONCATENATEX ( FILTER ( Points, 'Date'[month_number] IN Chosen ), FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR LastPoint = TOPN ( 1, FILTER ( Points, 'Date'[month_number] IN Chosen ), 'Date'[month_number], DESC ) RETURN "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 36'><polygon points='4,36 " & Line & " 196,36' fill='%23F1F5F9'/><polyline points='" & Line & "' fill='none' stroke='%23CBD5E1' stroke-width='2' stroke-linejoin='round'/><polyline points='" & Part & "' fill='none' stroke='%230F766E' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/><circle cx='" & FORMAT ( MAXX ( LastPoint, [@x] ), "0.0", "en-US" ) & "' cy='" & FORMAT ( MAXX ( LastPoint, [@y] ), "0.0", "en-US" ) & "' r='4' fill='%230F766E' stroke='white' stroke-width='1.5'/></svg>"` |
| Spark Discount Rate | `VAR Months = ADDCOLUMNS ( CALCULATETABLE ( DISTINCT ( 'Date'[month_number] ), REMOVEFILTERS ( 'Date' ) ), "@v", VAR m = 'Date'[month_number] RETURN CALCULATE ( [Discount Rate %], REMOVEFILTERS ( 'Date' ), 'Date'[month_number] = m ) ) VAR Lo = MINX ( Months, [@v] ) VAR Hi = MAXX ( Months, [@v] ) VAR Points = ADDCOLUMNS ( Months, "@x", 4 + ( 'Date'[month_number] - 1 ) * 192 / 11, "@y", 32 - 26 * DIVIDE ( [@v] - Lo, Hi - Lo, 0.5 ) ) VAR Chosen = DISTINCT ( 'Date'[month_number] ) VAR Line = CONCATENATEX ( Points, FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR Part = CONCATENATEX ( FILTER ( Points, 'Date'[month_number] IN Chosen ), FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR LastPoint = TOPN ( 1, FILTER ( Points, 'Date'[month_number] IN Chosen ), 'Date'[month_number], DESC ) RETURN "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 36'><polygon points='4,36 " & Line & " 196,36' fill='%23F1F5F9'/><polyline points='" & Line & "' fill='none' stroke='%23CBD5E1' stroke-width='2' stroke-linejoin='round'/><polyline points='" & Part & "' fill='none' stroke='%230F766E' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/><circle cx='" & FORMAT ( MAXX ( LastPoint, [@x] ), "0.0", "en-US" ) & "' cy='" & FORMAT ( MAXX ( LastPoint, [@y] ), "0.0", "en-US" ) & "' r='4' fill='%230F766E' stroke='white' stroke-width='1.5'/></svg>"` |
| Spark Households | `VAR Months = ADDCOLUMNS ( CALCULATETABLE ( DISTINCT ( 'Date'[month_number] ), REMOVEFILTERS ( 'Date' ) ), "@v", VAR m = 'Date'[month_number] RETURN CALCULATE ( [Households], REMOVEFILTERS ( 'Date' ), 'Date'[month_number] = m ) ) VAR Lo = MINX ( Months, [@v] ) VAR Hi = MAXX ( Months, [@v] ) VAR Points = ADDCOLUMNS ( Months, "@x", 4 + ( 'Date'[month_number] - 1 ) * 192 / 11, "@y", 32 - 26 * DIVIDE ( [@v] - Lo, Hi - Lo, 0.5 ) ) VAR Chosen = DISTINCT ( 'Date'[month_number] ) VAR Line = CONCATENATEX ( Points, FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR Part = CONCATENATEX ( FILTER ( Points, 'Date'[month_number] IN Chosen ), FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR LastPoint = TOPN ( 1, FILTER ( Points, 'Date'[month_number] IN Chosen ), 'Date'[month_number], DESC ) RETURN "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 36'><polygon points='4,36 " & Line & " 196,36' fill='%23F1F5F9'/><polyline points='" & Line & "' fill='none' stroke='%23CBD5E1' stroke-width='2' stroke-linejoin='round'/><polyline points='" & Part & "' fill='none' stroke='%230F766E' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/><circle cx='" & FORMAT ( MAXX ( LastPoint, [@x] ), "0.0", "en-US" ) & "' cy='" & FORMAT ( MAXX ( LastPoint, [@y] ), "0.0", "en-US" ) & "' r='4' fill='%230F766E' stroke='white' stroke-width='1.5'/></svg>"` |
| Spark Net Sales | `VAR Months = ADDCOLUMNS ( CALCULATETABLE ( DISTINCT ( 'Date'[month_number] ), REMOVEFILTERS ( 'Date' ) ), "@v", VAR m = 'Date'[month_number] RETURN CALCULATE ( [Net Sales], REMOVEFILTERS ( 'Date' ), 'Date'[month_number] = m ) ) VAR Lo = MINX ( Months, [@v] ) VAR Hi = MAXX ( Months, [@v] ) VAR Points = ADDCOLUMNS ( Months, "@x", 4 + ( 'Date'[month_number] - 1 ) * 192 / 11, "@y", 32 - 26 * DIVIDE ( [@v] - Lo, Hi - Lo, 0.5 ) ) VAR Chosen = DISTINCT ( 'Date'[month_number] ) VAR Line = CONCATENATEX ( Points, FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR Part = CONCATENATEX ( FILTER ( Points, 'Date'[month_number] IN Chosen ), FORMAT ( [@x], "0.0", "en-US" ) & "," & FORMAT ( [@y], "0.0", "en-US" ), " ", 'Date'[month_number] ) VAR LastPoint = TOPN ( 1, FILTER ( Points, 'Date'[month_number] IN Chosen ), 'Date'[month_number], DESC ) RETURN "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 36'><polygon points='4,36 " & Line & " 196,36' fill='%23F1F5F9'/><polyline points='" & Line & "' fill='none' stroke='%23CBD5E1' stroke-width='2' stroke-linejoin='round'/><polyline points='" & Part & "' fill='none' stroke='%230F766E' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/><circle cx='" & FORMAT ( MAXX ( LastPoint, [@x] ), "0.0", "en-US" ) & "' cy='" & FORMAT ( MAXX ( LastPoint, [@y] ), "0.0", "en-US" ) & "' r='4' fill='%230F766E' stroke='white' stroke-width='1.5'/></svg>"` |
| Stayed % | `DIVIDE ( CALCULATE ( [Migrating Households], 'RFM Migration'[is_unchanged] = TRUE () ), [Migrating Households] )` |
| Store Sales Share % | `DIVIDE ( [Net Sales], CALCULATE ( [Net Sales], REMOVEFILTERS ( Store ) ) )` |
| Stores | `COUNTROWS ( Store )` |
| Stores with 30+ Households | `COUNTROWS ( FILTER ( VALUES ( Sales[store_id] ), [Households] >= 30 ) )` |
| Stores with Sales | `DISTINCTCOUNT ( Sales[store_id] )` |
| Targeted Households | `COUNTROWS ( 'Campaign Targets' )` |
| Top 10% Household Share | `VAR HH = FILTER ( ADDCOLUMNS ( VALUES ( Sales[household_id] ), "@s", [Net Sales] ), NOT ISBLANK ( [@s] ) ) VAR N = INT ( 0.1 * COUNTROWS ( HH ) ) VAR TopHH = TOPN ( N, HH, [@s], DESC ) RETURN DIVIDE ( SUMX ( TopHH, [@s] ), SUMX ( HH, [@s] ) )` |
| WoW Growth % | `VAR Wk = MAX ( 'Date'[retail_week] ) VAR FullWeeks = CALCULATE ( COUNTROWS ( 'Date' ), REMOVEFILTERS ( 'Date' ), 'Date'[retail_week] IN { Wk - 1, Wk } ) VAR Prior = CALCULATE ( [Net Sales], REMOVEFILTERS ( 'Date' ), 'Date'[retail_week] = Wk - 1 ) RETURN IF ( HASONEVALUE ( 'Date'[retail_week] ) && FullWeeks = 14, DIVIDE ( [Net Sales] - Prior, Prior ) )` |

The model has **86 measures** in total.
