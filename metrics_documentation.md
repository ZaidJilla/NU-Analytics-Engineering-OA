# Metrics Documentation

## Data cleaning decisions

**Source.** The "Year 2010-2011" sheet of the Kaggle workbook: 541,910 invoice lines from 1 December 2010 to 9 December 2011, with columns renamed to InvoiceNo, StockCode, Description, Quantity, InvoiceDate, UnitPrice, CustomerID and Country.

**Validation.** Before any cleaning, `validate()` runs hard checks that stop the pipeline if they fail: all columns present, no nulls in the required fields, correct types, invoice numbers in the expected format and dates inside the expected window. It also runs soft checks that only report counts, which are the issues the cleaning then handles. On the raw data these were: 5,268 exact duplicate rows (0.97%), 135,080 rows with no CustomerID (24.93%), 1,454 with no description, 2,517 with a price of 0 or less, 1,336 negative quantities on non-cancel invoices, 9,288 cancellation lines, 3 adjustment invoices and 2,913 non-product stock codes.

**Rules, in the order they are applied.** Only the first and fourth rule remove rows; everything else is kept and labelled with a `row_type`.

| # | Rule | Rows | Revenue | Why |
|---|---|---|---|---|
| 1 | Drop exact duplicates (every column identical), keeping the first copy | 5,268 dropped | £21,740.98 (0.22% of revenue) | Repeat items on an invoice are normally one line with a higher quantity, so identical lines look like double entry. Repeat purchases cannot be ruled out, but the effect on any metric is under a quarter of a percent. |
| 2 | Normalise text: trim and collapse spaces, uppercase descriptions and stock codes, standardise country names | none | none | Merges variants of the same value (stock codes 4,070 to 3,958, such as `85123a` and `85123A`). USA becomes United States, RSA South Africa, EIRE Ireland and Unspecified Unknown. `European Community` and `Channel Islands` are kept as given because the real country is unknown. |
| 3 | Label every row with a `row_type`: `cancellation` (invoice starts with `C`), `stock_adjustment` (negative quantity without a `C`) or `sale` | 9,251 cancellations, 1,336 stock adjustments | see below | The label is applied before the price filter, because stock adjustments have a price of 0 and would otherwise be dropped as free items. |
| 4 | Drop sales priced from 0 up to under £0.01 | 1,178 dropped | £0 | They add no revenue, and most have no customer or description and read like stock-count notes. Negative prices are not free items; see rule 5. |
| 5 | Move non-product sale lines to `other_charge`. A product is a 5-digit stock code (optional letter) or a `DCGS*` item. | 2,340 rows | £372,785.36 | Postage, fees, manual entries, adjustments, samples and gift vouchers are not product revenue, but the money stays traceable. The two negative bad-debt lines go here, so the adjustment is kept whole and nets to -£11,062.06. |
| 6 | Label every row as `identified` or `no_id` by whether it has a CustomerID | 133,903 rows with no ID kept | in sales: £1,509,991.68 (14.7%) | Dropping them would remove about 15% of sales revenue. The ID stays a true null so no fake customer is created; customer metrics use `identified` rows only. |

**What is left.** 541,910 rows less 5,268 duplicates and 1,178 free sales leaves 535,464 rows, and every one is in exactly one table:

| Table | Rows | Revenue |
|---|---|---|
| `fact_sales` (`sale`) | 522,537 | £10,247,219.32 |
| `cancelled_orders` (`cancellation`) | 9,251 | -£893,979.73 |
| `other_charges` (`other_charge`) | 2,340 | £372,785.36 |
| `stock_adjustments` (`stock_adjustment`) | 1,336 | £0 |

**Reasons attached to non-sale rows.** The data has no reason field, so these are derived and should be read as labels, not facts.
- Cancellations (9,251): `not_recorded` for ordinary product returns (8,668); the special stock codes give `manual_adjustment` (244), `postage_refund` (126), `discount` (77), `fee_or_charge` (76) and `samples` (60).
- Stock adjustments (1,336): keyword matches on the free-text description, first match wins: `not_recorded` (862, no note), `unclear` (179), `damaged` (161), `sold_other_channel` (46), `other` (31), `discarded` (23), `stock_count_correction` (18) and `lost_or_missing` (16).
- Other charges (2,340): `shipping` (1,974, £291,419.65), `manual_entry` (317, £77,752.82), `fee` (13, £13,926.09), `gift_voucher` (31, £685.81), `samples` (2, £63.05) and `bad_debt_adjustment` (3, -£11,062.06).

**Table-level decisions.**
- `line_revenue` is quantity times unit price, rounded to pence. It is signed, so cancellations are negative.
- `dim_product` has one row per stock code across all tables. Its description is the most common one, ties going to the alphabetically first. Stock-adjustment rows are skipped because their description is a free-text note, so the 115 codes that only appear there have no description.
- `dim_customer` has one row per identified customer. Its country is the one with the most invoices, ties going to the most recent order. Only 8 customers appear under more than one country, and every row keeps its own country, so no history is lost.
- `fact_orders` has one row per sales invoice. Each invoice has exactly one customer and one country, and its date is its earliest line, since 42 orders span several minutes.
- Every column has an explicit type. `CustomerID` is a nullable integer because rows with no ID have no customer.

**Decisions that apply across the metrics.**
- **Returns and cancellations are one group.** The data has no field that separates them, and any split would rest on an arbitrary number of days between purchase and cancellation.
- **Returns are not linked to orders.** Matching by customer and item works for about 88% of product returns, but only 32% also match on quantity and price, so a match is a guess. No metric needs the link.
- **Two same-day reversals are kept in.** Customer 12346 ordered 74,215 units (£77,183.60) on 18 January 2011 and cancelled 16 minutes later; customer 16446 ordered 80,995 units (£168,469.60) on 9 December 2011 and cancelled 12 minutes later. Net revenue is unaffected, but gross sales, cancellations, AOV, revenue per customer and the product ranking are, so each metric's caveats give figures without them.
- **December 2011 is a partial month** (data ends on 9 December, 8 trading days), so it is not comparable with full months.
- **Revenue is gross product revenue** in GBP as given; the source does not say whether prices include tax.

## Metric definitions

### Monthly revenue

- **Definition:** The money earned from product sales in each calendar month, the money given back through returns and cancellations, and what is left once the two are combined (net revenue). Each cancellation counts in the month it was processed, not the month of the original purchase.
- **Formula / SQL reference:** View `monthly_revenue` in `metrics_definitions.sql`.
  - `gross_sales` = sum of `line_revenue` in `fact_sales` (quantity times unit price) for the month.
  - `cancellations` = sum of `line_revenue` in `cancelled_orders` for the month. These are negative, so adding them reduces revenue.
  - `net_revenue` = `gross_sales` + `cancellations`.
  - `cancellation_rate_pct` = cancellations as a percentage of gross sales.
  - `orders` and `trading_days` count distinct sales invoices and distinct days with a sale in the month; `trading_days` shows which months are partial.
  - The month comes from `strftime('%Y-%m', invoice_date)`, the same on every table.
- **Grain:** One row per calendar month (13 rows, 2010-12 to 2011-12).
- **Inclusions / exclusions:**
  - Included: all product sales from identified customers and from rows with no customer ID.
  - Excluded: postage, fees, manual entries, adjustments, vouchers and samples (`other_charges`, £372.8k in total) and stock write-offs (`stock_adjustments`, no revenue). Revenue here is product revenue.
  - Returns and cancellations are one table, because the data has no field that tells them apart (only the `C` invoice prefix) and both are negative.
- **Refresh:** The view reads the tables directly, so it has no latency of its own; it is as fresh as the last pipeline run. This dataset is a fixed historical snapshot, so it is refreshed whenever `python pipeline.py` is rerun. With a live feed, a daily run after the end-of-day load would be enough, since the metric is reported by month.
- **Caveats:**
  - December 2011 is a partial month: the data ends on 9 December, so it has 8 trading days, and its figures cannot be compared with full months.
  - Two same-day reversals are left in on purpose, so gross sales and cancellations are both inflated in those months while net revenue is correct. Customer 12346 ordered 74,215 units (£77,183.60) on 18 January 2011 and cancelled 16 minutes later. Customer 16446 ordered 80,995 units (£168,469.60) on 9 December 2011 and cancelled 12 minutes later. Without them, January is £593k gross with £54k cancelled, and December is £446k with £37k cancelled.
  - A cancellation reduces the month it was processed in, not the month of the sale, so a month's cancellation rate can include sales from earlier months. Only 55% of cancellations that can be matched to a purchase fall in the same month as it.
  - Returns and cancellations cannot be separated, so the figure combines both.
  - Currency is GBP as given. The source does not say whether prices include tax.
  - Overall: gross £10,247,219.32, cancellations -£893,979.73 (8.7% of gross), net £9,353,239.59 across 19,773 orders.

### Customer retention rate

- **Definition:** The share of customers who came back to buy in consecutive months. There are two views of it. The overall rate asks, of every customer who bought at least once, how many bought in at least two months in a row. The monthly rate asks, of the customers who bought in a given month, how many also bought in the next month.
- **Formula / SQL reference:** Views in `metrics_definitions.sql`.
  - `customer_months`: one row per customer per month with at least one sale in `fact_sales`.
  - `customer_activity`: one row per customer, with the number of months they bought in, their first and last month, and `has_consecutive_months` (1 if any two of their months are back to back). This ties each customer ID to their order dates and counts their active months.
  - `customer_retention_overall`: customers with consecutive months divided by all customers who bought. Result: 1,582 of 4,334, or 36.5%, and customers bought in 3.0 months on average.
  - `monthly_retention`: for each month M, retained customers (bought in M and M+1) divided by active customers in M. `next_month_trading_days` shows whether M+1 is a partial month.
- **Grain:** `customer_activity` is one row per customer; `monthly_retention` is one row per month (12 rows, 2010-12 to 2011-11).
- **Inclusions / exclusions:**
  - Only identified customers are counted. Orders with no customer ID (14.7% of sales revenue) cannot be followed over time and are excluded.
  - A purchase means a sales line. A month in which a customer only had a cancellation does not count as a purchase.
  - A customer is a customer ID. In this data an ID can act like a business account, for example with shipments to different countries.
- **Refresh:** Computed from the tables whenever the pipeline runs, with no latency of its own. Because the unit is a month, a run after each month closes is enough; running daily would only change the figure for the open month.
- **Caveats:**
  - **Partial last month:** the data ends on 9 December 2011, so December has only 8 trading days. The November figure (22.3%) compares against that partial month and is understated; the other months range from 30.9% to 45.3%.
  - **Tenure bias in the overall rate:** customers who first bought late in the period have had little time to buy in consecutive months, so the overall rate understates retention. 1,639 customers (37.8%) bought in only one month. Everyone with six or more active months has at least one consecutive pair.
  - **Strictly consecutive:** a customer who buys in January and March but not February counts as not retained for that pair.
  - **Orders with no ID are missing:** the figures describe the 85% of revenue that can be tied to an ID, not all customers.
  - **One year of data:** the period (Dec 2010 to Dec 2011) is too short to tell seasonal effects from true retention changes.

### Average order value (AOV)

- **Definition:** The average amount of product revenue per order. It is the total revenue from orders divided by the number of orders, so it says how much an order is worth on average when it is placed.
- **Formula / SQL reference:** Views in `metrics_definitions.sql`, built on `fact_orders` (one row per sales invoice, with `order_revenue` = the sum of its line revenue).
  - `aov_overall`: total `order_revenue` divided by the order count, for all orders and separately for `identified` and `no_id` customers.
  - `monthly_aov`: the same calculation per month, using the order date (the order's earliest line).
  - Result: £10,247,219.32 across 19,773 orders is an AOV of £518.24. Identified customers average £474.80 (18,402 orders) and no-ID orders £1,101.38 (1,371 orders).
- **Grain:** `aov_overall` has three rows (all, identified, no_id); `monthly_aov` has one row per month (13 rows).
- **Inclusions / exclusions:**
  - An order is a sales invoice, so each order is counted once however many items it has.
  - Revenue is product revenue only; postage, fees and adjustments (`other_charges`) are not part of an order's value here.
  - It is gross of cancellations: returns and cancellations are not subtracted from orders.
  - Orders with no customer ID are included, so the total matches monthly revenue. The split shows them separately.
- **Refresh:** Computed from the tables whenever the pipeline runs, with no latency of its own. Monthly reporting only needs a run after each month closes; a daily run would only change the open month.
- **Caveats:**
  - **Two very large orders are left in, as decided for monthly revenue.** Both were cancelled within minutes: £77,183.60 in January 2011 and £168,469.60 in December 2011. Without them the overall AOV is £505.87, January is £549.26 instead of £620.15, and December is £547.27 instead of £753.05.
  - **December 2011 is a partial month** (8 trading days), and its AOV is the most affected by the large order above.
  - **Returns and cancellations are not part of AOV.** It is revenue per order as placed; the data has no field linking a return to its order, so nothing is subtracted.
  - **Currency** is GBP as given; the source does not say whether prices include tax.

### Revenue per customer

- **Definition:** The average amount of product revenue each customer brings in, calculated as revenue divided by the number of customers who bought. Over the whole period it is the average a customer spent in total; for a single month it is the average spent by customers who bought that month.
- **Formula / SQL reference:** Views in `metrics_definitions.sql`, built on `fact_sales`.
  - `revenue_per_customer_overall`: total sales revenue from identified customers divided by the number of those customers. Result: £8,737,227.64 across 4,334 customers is **£2,015.97** per customer.
  - `monthly_revenue_per_customer`: the same calculation per month, dividing the month's revenue by the customers who bought in it (the same customer counts as `monthly_retention`).
- **Grain:** `revenue_per_customer_overall` has one row; `monthly_revenue_per_customer` has one row per month (13 rows).
- **Inclusions / exclusions:**
  - Only identified customers count, on both sides of the division. Orders with no customer ID (£1.51M, 14.7% of sales revenue) have no customer to divide by, so they are left out. Dividing all revenue by identified customers would give £2,364.38, which overstates it.
  - A customer is a customer ID who made at least one purchase. Customers who only appear in cancellations are not counted.
  - Revenue is product revenue and gross of returns and cancellations, consistent with gross sales and AOV. Shipping, fees and adjustments (`other_charges`) are excluded.
- **Refresh:** Computed from the tables whenever the pipeline runs, with no latency of its own. Monthly reporting only needs a run after each month closes; a daily run would only change the open month.
- **Caveats:**
  - **The two large same-day reversals are left in, as decided for monthly revenue.** They belong to customer 12346 (£77,183.60, their only order) and customer 16446 (£168,469.60 of £168,472.50). Without them the overall figure is £1,959.29, January is £656.97 instead of £761.41, and December is £559.87 instead of £834.25 (the customers still count in the denominator).
  - **The overall figure covers about 13 months** of buying, not a year, and is not adjusted for how long each customer has been active.
  - **The monthly figure is per customer who bought that month,** not per customer ever seen, so it is not comparable with the overall figure.
  - **December 2011 is a partial month** (8 trading days), so its figure is not comparable with full months.
  - **A customer ID can behave like a business account,** for example with shipments to several countries, so this is revenue per account.
  - **Currency** is GBP as given; the source does not say whether prices include tax.

### Top products by revenue

- **Definition:** Products ranked by the total product revenue they brought in. For each product, take every order line that sold it, multiply quantity by the price charged, and add all those lines up across all orders.
- **Formula / SQL reference:** View `product_revenue` in `metrics_definitions.sql`.
  - `line_revenue` in `fact_sales` is already quantity times unit price for each order line, so `SUM(line_revenue)` grouped by `stock_code` adds up every order's sales of that product. For example, the pencils (`16045`, POPART WOODEN PENCILS ASST) sold 8,900 units across 68 orders for £380.00.
  - `revenue_rank` ranks products from highest revenue, using the `RANK()` window function (ties share a rank; there are none among the top 100).
  - `units_sold`, `orders` (distinct orders containing the product) and `revenue_share_pct` (share of all product sales revenue) sit alongside.
  - The description comes from `dim_product`. For a top N use `LIMIT`, for example `SELECT * FROM product_revenue LIMIT 10`.
- **Grain:** One row per product (stock code); 3,798 products in total.
- **Inclusions / exclusions:**
  - Product sales only (`fact_sales`), from identified customers and from orders with no customer ID.
  - Gross of returns and cancellations, like the other revenue metrics. Shipping, fees and adjustments (`other_charges`) are not products and are excluded.
  - A product is a stock code, so variants such as colours or sizes are separate products.
- **Refresh:** Computed from the tables whenever the pipeline runs, with no latency of its own. Rankings change slowly, so a run after each month closes is enough.
- **Caveats:**
  - **The two large same-day reversals are left in, as decided for monthly revenue, and they affect the ranking.** Product `23843` (PAPER CRAFT, LITTLE BIRDIE) ranks 2nd with £168,469.60, and all of it is one order of 80,995 units that was cancelled 12 minutes later. Product `23166` (MEDIUM CERAMIC TOP STORAGE JAR) ranks 6th with £81,700.92, of which £77,183.60 is another reversed order; without it the product earned £4,517.32. Without the two orders the top five would be `22423` REGENCY CAKESTAND 3 TIER (£174,156.54), `85123A` WHITE HANGING HEART T-LIGHT HOLDER (£106,415.23), `47566` PARTY BUNTING (£99,445.23), `85099B` JUMBO BAG RED RETROSPOT (£94,159.81) and `23084` RABBIT NIGHT LIGHT (£66,870.03).
  - **Revenue uses the price actually charged on each line,** not a single list price, because a product's price can change over time.
  - **The description is the product's most common name.** Some codes were entered with several wordings, so the name shown is the one used most.
  - **The ranking covers about 13 months,** so seasonal products (for example Christmas items) are ranked on the whole period, and December 2011 is a partial month.
  - **Currency** is GBP as given; the source does not say whether prices include tax.
