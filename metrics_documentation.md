# Metrics Documentation

## Data cleaning decisions

_TODO_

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
