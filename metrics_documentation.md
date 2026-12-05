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
