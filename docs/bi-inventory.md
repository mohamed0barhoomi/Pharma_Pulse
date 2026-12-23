# Inventory: Power BI dashboard -> PharmaPulse

Generated from the running platform (`backend/app/bi/pages.py`). *Power BI ref* is the name of the visual in the report file `BI_Pharma_Dashboard` (page folder + visual number). *Extra* = a view added on the web that does not exist in Power BI.

Total: 7 pages, 44 KPI cards, 36 visuals (2 of them extra views).

## Executive overview  ·  Power BI page `p0_alerts · Alerts & Follow-up`

| Kind | Name on the web | Type | Power BI ref |
|---|---|---|---|
| Summary figure | Revenue this month (excl. VAT) | money | extra |
| Summary figure | Net cash this month | money | extra |
| Summary figure | Urgent alerts (P1 + P2) | int | extra |
| Summary figure | Best sellers out of stock | int | extra |
| KPI | Customers · P1 Critical | int | p0_alerts_004 |
| KPI | Customers · P2 High | int | p0_alerts_005 |
| KPI | Overdue · P1–P2 | money | p0_alerts_006 |
| KPI | Suppliers · P1 Critical | int | p0_alerts_007 |
| KPI | Suppliers · P2 High | int | p0_alerts_008 |
| KPI | Products < 3 units | int | p0_alerts_009 |
| KPI | Revenue · selected week | money | p0_alerts_018 |
| KPI | vs previous week | pct_signed | p0_alerts_015 |
| Visual | Customers · who to call first | table | p0_alerts_010 |
| Visual | Suppliers · highest risk first | table | p0_alerts_011 |
| Visual | Low stock · actual stock of the 10 most critical products | cartesian | p0_alerts_012 |
| Visual | Weekly revenue · last 12 weeks | cartesian | p0_alerts_014 |

Slicers (filters): .

## Sales  ·  Power BI page `p1_sales · Sales Overview`

| Kind | Name on the web | Type | Power BI ref |
|---|---|---|---|
| KPI | Revenue (excl. VAT) | money | p1_sales_008 |
| KPI | Revenue · vs last month | pct_signed | p1_sales_009 |
| KPI | Number of sales | int | p1_sales_010 |
| KPI | Units sold | int | p1_sales_011 |
| KPI | Average sale (incl. VAT) | money2 | p1_sales_012 |
| KPI | Average sale · vs last month | pct_signed | p1_sales_013 |
| Visual | How revenue and sales volume evolve each month | cartesian | p1_sales_014 |
| Visual | Where the revenue comes from | donut | p1_sales_015 |
| Visual | Top 10 best-selling products | cartesian | p1_sales_016 |
| Visual | Revenue by product family | treemap | p1_sales_017 |
| Visual | Busiest days of the week | cartesian | p1_sales_018 |
| Visual | Daily revenue calendar | calendar | extra |

Slicers (filters): Product family, Customer type, Sales channel, Salesperson + date range.

## Payments  ·  Power BI page `p2_payments · Payment Overview`

| Kind | Name on the web | Type | Power BI ref |
|---|---|---|---|
| KPI | Received · vs last month | pct_signed | p2_payments_008 |
| KPI | Payments received | money | p2_payments_009 |
| KPI | Payments made | money | p2_payments_010 |
| KPI | Transactions paid | int | p2_payments_011 |
| KPI | Average payment | money2 | p2_payments_012 |
| KPI | Paid out · vs last month | pct_signed | p2_payments_013 |
| Visual | Money in vs money out, month by month | cartesian | p2_payments_014 |
| Visual | How payments are made | donut | p2_payments_015 |
| Visual | Payment methods used, in and out | cartesian | p2_payments_016 |
| Visual | Payment activity by day of the week | cartesian | p2_payments_017 |
| Visual | Main payment partners | table | p2_payments_018 |
| Visual | Where the money flows | sankey | extra |

Slicers (filters): Payment method, Direction (in / out), Partner type, Customer / supplier + date range.

## Supplier management  ·  Power BI page `p3_suppliers · Supplier Management`

| Kind | Name on the web | Type | Power BI ref |
|---|---|---|---|
| KPI | Suppliers paid | int | p3_suppliers_008 |
| KPI | Average paid per supplier | money | p3_suppliers_009 |
| KPI | Top supplier · share | pct | p3_suppliers_010 |
| KPI | Supplier invoices received | int | p3_suppliers_011 |
| KPI | Units received | int | p3_suppliers_012 |
| KPI | Bought vs sold · this month | pct0 | p3_suppliers_013 |
| Visual | Top 10 suppliers by amount paid | cartesian | p3_suppliers_015 |
| Visual | Goods received from suppliers each month | cartesian | p3_suppliers_016 |
| Visual | Units received by product family | cartesian | p3_suppliers_017 |
| Visual | How suppliers are paid | donut | p3_suppliers_018 |
| Visual | Who are our biggest suppliers? | cartesian | p3_suppliers_019 |
| Visual | Are we too dependent on one supplier? | cartesian | p3_suppliers_020 |

Slicers (filters): Supplier, Payment method, Product family, Brand + date range.

## Product pricing  ·  Power BI page `p4_pricing · Product Price Management`

| Kind | Name on the web | Type | Power BI ref |
|---|---|---|---|
| KPI | Revenue sold at a discount | pct | p4_pricing_008 |
| KPI | Avg selling price (excl. VAT) | price | p4_pricing_009 |
| KPI | Discount rate · vs last month | pts | p4_pricing_010 |
| KPI | Discounts given | money | p4_pricing_011 |
| KPI | Discount rate | pct | p4_pricing_012 |
| KPI | Products with price changes | int | p4_pricing_013 |
| Visual | Revenue vs discount by product family | scatter | p4_pricing_014 |
| Visual | Discount rate by sales channel | cartesian | p4_pricing_015 |
| Visual | Selling price and discount trend | cartesian | p4_pricing_016 |
| Visual | Pricing review: most discounted products first | table | p4_pricing_017 |

Slicers (filters): Product family, Brand, Sales channel, Product + date range.

## Cash & collections  ·  Power BI page `p5_cash · Cash & Collections`

| Kind | Name on the web | Type | Power BI ref |
|---|---|---|---|
| KPI | Net cash flow (in − out) | money | p5_cash_008 |
| KPI | Cash kept · this month | pct | p5_cash_009 |
| KPI | Transactions fully paid | pct | p5_cash_010 |
| KPI | Unpaid transactions | int | p5_cash_011 |
| KPI | Delivered but not paid | int | p5_cash_012 |
| KPI | Cash register · vs last month | pct_signed | p5_cash_013 |
| Visual | Monthly cash flow and running cash position | cartesian | p5_cash_014 |
| Visual | How many transactions are settled | donut | p5_cash_015 |
| Visual | Open transactions already partly paid (top 10) | cartesian | p5_cash_016 |
| Visual | Net cash by payment method | table | p5_cash_017 |
| Visual | Cash register operations by month | cartesian | p5_cash_018 |

Slicers (filters): Direction (in / out), Payment method, Settlement status, Company + date range.

## Customer management  ·  Power BI page `p6_customers · Customer Management`

| Kind | Name on the web | Type | Power BI ref |
|---|---|---|---|
| KPI | Retained from last month | pct | p6_customers_008 |
| KPI | Active account customers | int | p6_customers_009 |
| KPI | Account rev. · vs last month | pct_signed | p6_customers_010 |
| KPI | Largest customer share | pct | p6_customers_011 |
| KPI | Avg days since last purchase | days | p6_customers_012 |
| KPI | Customers with open invoices | int | p6_customers_013 |
| Visual | Customer ranking | table | p6_customers_014 |
| Visual | Customers to win back | table | p6_customers_015 |
| Visual | Revenue by customer type | donut | p6_customers_016 |
| Visual | Buying frequency vs average sale | scatter | p6_customers_017 |
| Visual | Active account customers and revenue per customer | cartesian | p6_customers_018 |

Slicers (filters): Customer type, Customer, City, Salesperson + date range.
