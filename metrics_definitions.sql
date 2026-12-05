-- Metric definitions
-- One query per metric; reference each in metrics_documentation.md
-- These views are created by write_db() in pipeline.py after the tables load,
-- so they are dropped and rebuilt on every pipeline run.


-- ---------------------------------------------------------------------------
-- Monthly revenue
-- One row per calendar month, from product sales and from returns/cancellations.
--   gross_sales    product revenue from fact_sales (all customers, identified and no_id)
--   cancellations  returns and cancellations from cancelled_orders, as a negative number
--   net_revenue    gross_sales + cancellations
--   orders         distinct sales invoices in the month
--   trading_days   distinct days with at least one sale (flags partial months)
-- Shipping, fees and adjustments (other_charges) and stock write-offs are excluded.
-- A cancellation counts in the month of the cancellation invoice, not the purchase.
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS monthly_revenue;
CREATE VIEW monthly_revenue AS
WITH sales AS (
    SELECT strftime('%Y-%m', invoice_date)  AS month,
           SUM(line_revenue)                AS gross_sales,
           COUNT(DISTINCT invoice_no)       AS orders,
           COUNT(DISTINCT date(invoice_date)) AS trading_days
    FROM fact_sales
    GROUP BY 1
),
cancels AS (
    SELECT strftime('%Y-%m', invoice_date)  AS month,
           SUM(line_revenue)                AS cancellations
    FROM cancelled_orders
    GROUP BY 1
),
months AS (
    SELECT month FROM sales
    UNION
    SELECT month FROM cancels
)
SELECT m.month,
       ROUND(COALESCE(s.gross_sales, 0), 2)                              AS gross_sales,
       ROUND(COALESCE(c.cancellations, 0), 2)                            AS cancellations,
       ROUND(COALESCE(s.gross_sales, 0) + COALESCE(c.cancellations, 0), 2) AS net_revenue,
       ROUND(-100.0 * COALESCE(c.cancellations, 0) / s.gross_sales, 1)   AS cancellation_rate_pct,
       COALESCE(s.orders, 0)                                             AS orders,
       COALESCE(s.trading_days, 0)                                       AS trading_days
FROM months m
LEFT JOIN sales   s ON s.month = m.month
LEFT JOIN cancels c ON c.month = m.month
ORDER BY m.month;
