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


-- ---------------------------------------------------------------------------
-- Customer retention rate
-- Purchases are sales lines in fact_sales; only identified customers count (no_id
-- rows have no customer to follow). Cancellations do not count as a purchase.
--
--   customer_months   helper: one row per customer per month with a purchase
--   customer_activity one row per customer: months with a purchase, first and
--                     last month, and whether any two of them are consecutive
--   customer_retention_overall  one row: customers with purchases in consecutive
--                     months / all customers who purchased
--   monthly_retention month-over-month: of customers who bought in month M, the
--                     share who also bought in month M+1
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS customer_months;
CREATE VIEW customer_months AS
SELECT DISTINCT customer_id,
       date(invoice_date, 'start of month') AS month_start
FROM fact_sales
WHERE customer_id IS NOT NULL;

DROP VIEW IF EXISTS customer_activity;
CREATE VIEW customer_activity AS
WITH ordered AS (
    SELECT customer_id,
           month_start,
           LEAD(month_start) OVER (PARTITION BY customer_id ORDER BY month_start) AS next_active_month
    FROM customer_months
)
SELECT customer_id,
       COUNT(*)                          AS months_active,
       substr(MIN(month_start), 1, 7)    AS first_month,
       substr(MAX(month_start), 1, 7)    AS last_month,
       MAX(CASE WHEN next_active_month = date(month_start, '+1 month') THEN 1 ELSE 0 END)
                                         AS has_consecutive_months
FROM ordered
GROUP BY customer_id;

DROP VIEW IF EXISTS customer_retention_overall;
CREATE VIEW customer_retention_overall AS
SELECT COUNT(*)                                                    AS customers,
       SUM(has_consecutive_months)                                 AS customers_with_consecutive_months,
       ROUND(100.0 * SUM(has_consecutive_months) / COUNT(*), 1)    AS retention_rate_pct,
       ROUND(AVG(months_active), 1)                                AS avg_months_active
FROM customer_activity;

-- Month M is reported only when month M+1 exists in the data. next_month_trading_days
-- (from monthly_revenue) shows when M+1 is a partial month, which understates the rate.
DROP VIEW IF EXISTS monthly_retention;
CREATE VIEW monthly_retention AS
WITH active AS (
    SELECT month_start, COUNT(*) AS active_customers
    FROM customer_months
    GROUP BY month_start
),
kept AS (
    SELECT a.month_start, COUNT(*) AS retained_customers
    FROM customer_months a
    JOIN customer_months b
      ON b.customer_id = a.customer_id
     AND b.month_start = date(a.month_start, '+1 month')
    GROUP BY a.month_start
)
SELECT substr(a.month_start, 1, 7)                                   AS month,
       a.active_customers,
       COALESCE(k.retained_customers, 0)                             AS retained_customers,
       ROUND(100.0 * COALESCE(k.retained_customers, 0) / a.active_customers, 1) AS retention_rate_pct,
       r.trading_days                                                AS next_month_trading_days
FROM active a
LEFT JOIN kept k ON k.month_start = a.month_start
JOIN monthly_revenue r ON r.month = substr(date(a.month_start, '+1 month'), 1, 7)
ORDER BY a.month_start;


-- ---------------------------------------------------------------------------
-- Average order value (AOV)
-- Total product revenue divided by the number of orders. Built on fact_orders,
-- which has one row per sales invoice and its revenue (sum of its line revenue).
-- Gross of cancellations: it describes what orders were worth when placed.
--   aov_overall  one row for all orders, plus one each for identified and no_id
--   monthly_aov  one row per month, by the order's date (its earliest line)
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS aov_overall;
CREATE VIEW aov_overall AS
SELECT 'all'                                         AS customer_type,
       COUNT(*)                                      AS orders,
       ROUND(SUM(order_revenue), 2)                  AS order_revenue,
       ROUND(SUM(order_revenue) / COUNT(*), 2)       AS aov
FROM fact_orders
UNION ALL
SELECT customer_type,
       COUNT(*),
       ROUND(SUM(order_revenue), 2),
       ROUND(SUM(order_revenue) / COUNT(*), 2)
FROM fact_orders
GROUP BY customer_type;

DROP VIEW IF EXISTS monthly_aov;
CREATE VIEW monthly_aov AS
SELECT strftime('%Y-%m', invoice_date)               AS month,
       COUNT(*)                                      AS orders,
       ROUND(SUM(order_revenue), 2)                  AS order_revenue,
       ROUND(SUM(order_revenue) / COUNT(*), 2)       AS aov
FROM fact_orders
GROUP BY 1
ORDER BY 1;


-- ---------------------------------------------------------------------------
-- Revenue per customer
-- Product revenue from identified customers divided by the number of those
-- customers. Orders with no customer ID are left out of both sides: they have no
-- customer to divide by, so including their revenue would overstate the figure.
-- Gross of returns, like monthly gross sales and AOV.
--   revenue_per_customer_overall  customers who purchased and their revenue
--   monthly_revenue_per_customer  per month: customers who purchased that month
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS revenue_per_customer_overall;
CREATE VIEW revenue_per_customer_overall AS
SELECT COUNT(DISTINCT customer_id)                                        AS customers,
       ROUND(SUM(line_revenue), 2)                                        AS revenue,
       ROUND(SUM(line_revenue) / COUNT(DISTINCT customer_id), 2)          AS revenue_per_customer
FROM fact_sales
WHERE customer_id IS NOT NULL;

DROP VIEW IF EXISTS monthly_revenue_per_customer;
CREATE VIEW monthly_revenue_per_customer AS
SELECT strftime('%Y-%m', invoice_date)                                    AS month,
       COUNT(DISTINCT customer_id)                                        AS active_customers,
       ROUND(SUM(line_revenue), 2)                                        AS revenue,
       ROUND(SUM(line_revenue) / COUNT(DISTINCT customer_id), 2)          AS revenue_per_customer
FROM fact_sales
WHERE customer_id IS NOT NULL
GROUP BY 1
ORDER BY 1;


-- ---------------------------------------------------------------------------
-- Top products by revenue
-- One row per product (stock code) with its total product revenue across all
-- orders, ranked from highest. line_revenue is already quantity * unit price for
-- each order line, so SUM(line_revenue) per stock code adds up every order's
-- sales of that product, at the price actually charged. Use LIMIT for a top N,
-- e.g. SELECT * FROM product_revenue LIMIT 10.
--   revenue_rank       1 = highest revenue (ties share a rank)
--   units_sold         total quantity sold
--   orders             distinct orders that contained the product
--   revenue_share_pct  the product's share of all product sales revenue
-- Gross of returns, like the other revenue metrics. Description is the product's
-- most common name from dim_product.
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS product_revenue;
CREATE VIEW product_revenue AS
SELECT RANK() OVER (ORDER BY SUM(s.line_revenue) DESC)                    AS revenue_rank,
       s.stock_code,
       p.description,
       SUM(s.quantity)                                                    AS units_sold,
       COUNT(DISTINCT s.invoice_no)                                       AS orders,
       ROUND(SUM(s.line_revenue), 2)                                      AS revenue,
       ROUND(100.0 * SUM(s.line_revenue) / (SELECT SUM(line_revenue) FROM fact_sales), 2)
                                                                          AS revenue_share_pct
FROM fact_sales s
JOIN dim_product p ON p.stock_code = s.stock_code
GROUP BY s.stock_code
ORDER BY revenue_rank;
