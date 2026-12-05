# NU Analytics Engineering OA

Take-home assessment: Online Retail dataset (Kaggle `lakshmi25npathi/online-retail-dataset`).

The deliverable is a cleaned SQLite warehouse built by one pipeline script, five KPIs defined as SQL views and documented, and a mock dashboard (a notebook plus a static HTML snapshot). The Streamlit dashboard itself is an unfinished skeleton; see [Dashboard status](#dashboard-status).

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python pipeline.py                    # load, clean, transform, build data/retail.db and the metric views
jupyter lab mock_dashboard.ipynb      # mock dashboard with interactive filters (Run All)
```

The first run downloads the data from Kaggle and caches it as `data/online_retail.csv`; later runs reuse the cache. Every run rebuilds `data/retail.db` from scratch, so reruns give the same database.

### Viewing the mock dashboard

There are two ways to see it:

- **Static snapshot, nothing to run:** open `mock_dashboard.html` in a browser (double-click it, or `open mock_dashboard.html` on macOS). It shows all months, countries and customer types, and the charts stay hoverable. The Plotly library loads from a CDN, so it needs an internet connection. The filters need the notebook.
- **Interactive, with filters:** run `jupyter lab mock_dashboard.ipynb` and choose Run All. The filters sit in one row at the top (month range, country, customer type), and every KPI, chart and table below responds to them.

### Dashboard status

The Streamlit dashboard (`dashboard.py`) is an unfinished skeleton: the layout and filters are there, but the KPIs and charts are placeholders, and there is no deployed link. `mock_dashboard.ipynb` stands in for it, with the five KPIs and their current values, monthly revenue and retention charts, the top 10 products, a revenue-by-country table and the filters. A verification cell in the notebook checks that, with no filters, its numbers equal the SQL views.

### Refreshing the data and the dashboard

1. Run `python pipeline.py`. It rebuilds `data/retail.db`, including the metric views from `metrics_definitions.sql`. To pull the source again, delete `data/online_retail.csv` first.
2. In the notebook, choose Restart and Run All so it reloads the database. The last cell rewrites `mock_dashboard.html`.
3. If the new data covers dates outside December 2010 to December 2011, update `DATE_MIN` and `DATE_MAX` in `pipeline.py`; the date check is a hard check and stops the run.

The pipeline also stops on any failed check (missing columns, null required fields, row counts or revenue that do not tie out after loading), so a bad refresh fails loudly instead of loading quietly.

## Layout

| File | Purpose |
|---|---|
| `pipeline.py` | Data load, validation, cleaning, transformation, SQLite load |
| `metrics_definitions.sql` | SQL definitions of each metric (views, created by the pipeline) |
| `metrics_documentation.md` | Cleaning decisions and plain-language metric definitions, caveats and refresh notes |
| `mock_dashboard.ipynb` | Polished notebook standing in for the dashboard: KPIs, charts, country table, filters |
| `mock_dashboard.html` | Static snapshot of the mock dashboard (no filters) |
| `dashboard.py` | Streamlit dashboard skeleton (unfinished) |
| `dashboard_link.txt` | Dashboard link: none deployed, see note in file |
| `scratch.ipynb` | Notebook for trying ideas against the pipeline and database |
| `ai_log.md` | Log of AI usage |
| `data/` | Local data cache and `retail.db` (gitignored) |

## Architecture and data model

```mermaid
flowchart LR
    A["Kaggle workbook<br/>Year 2010-2011 sheet"] --> B["load<br/>cache as CSV"]
    B --> C["validate and clean<br/>hard and soft checks, row types"]
    C --> D["transform<br/>typed tables"]
    D --> E[("SQLite<br/>data/retail.db")]
    E --> F["Metric views<br/>metrics_definitions.sql"]
    F --> G["mock_dashboard.ipynb<br/>and HTML snapshot"]
```

Every cleaned row gets a `row_type` and lands in exactly one table. The dimensions describe products and customers, and the four row tables hold what happened:

```mermaid
erDiagram
    dim_product ||--o{ fact_sales : "stock_code"
    dim_product ||--o{ cancelled_orders : "stock_code"
    dim_product ||--o{ other_charges : "stock_code"
    dim_product ||--o{ stock_adjustments : "stock_code"
    dim_customer |o--o{ fact_sales : "customer_id, null for no_id"
    dim_customer |o--o{ fact_orders : "customer_id, null for no_id"
    dim_customer |o--o{ cancelled_orders : "customer_id, null for no_id"
    dim_customer |o--o{ other_charges : "customer_id, null for no_id"
    fact_orders ||--|{ fact_sales : "invoice_no"
    dim_product {
        text stock_code PK
        text description
    }
    dim_customer {
        integer customer_id PK
        text country
    }
    fact_orders {
        text invoice_no PK
        integer customer_id FK
        text customer_type
        real order_revenue
    }
    fact_sales {
        integer line_id PK
        text invoice_no FK
        text stock_code FK
        integer customer_id FK
        real line_revenue
    }
    cancelled_orders {
        integer line_id PK
        text stock_code FK
        integer customer_id FK
        text reason
    }
    other_charges {
        integer line_id PK
        text stock_code FK
        integer customer_id FK
        text category
    }
    stock_adjustments {
        integer line_id PK
        text stock_code FK
        text reason
        text note
    }
```

| Table | Rows | Contents |
|---|---|---|
| `fact_sales` | 522,537 | Product sales, one row per invoice line |
| `fact_orders` | 19,773 | One row per sales invoice: line count, units, order revenue |
| `cancelled_orders` | 9,251 | Customer cancellations and returns (invoices starting with `C`), with a reason |
| `other_charges` | 2,340 | Postage, fees, manual entries, adjustments, vouchers, samples, with a category |
| `stock_adjustments` | 1,336 | Warehouse write-offs (negative quantity, no `C` prefix), with a reason and the original note |
| `dim_product` | 3,942 | One row per stock code with its most common description |
| `dim_customer` | 4,371 | One row per known customer with a main country |

The metrics are SQL views over these tables: `monthly_revenue`, `customer_activity` and `monthly_retention` with `customer_retention_overall`, `aov_overall` and `monthly_aov`, `revenue_per_customer_overall` and `monthly_revenue_per_customer`, and `product_revenue`. Each is defined and caveated in `metrics_documentation.md`.

## Approach

The pipeline is four steps in `pipeline.py`, run in order by `main()`:

1. **`load()`** reads the "Year 2010-2011" sheet of the Kaggle workbook (541,910 rows) and caches it as CSV.
2. **`clean()`** runs `validate()` first, then applies row-level fixes. Hard checks (columns present, no nulls in required fields, correct types, invoice format, dates in range) stop the run. Soft checks (duplicates, missing IDs, bad prices and so on) print counts and carry on. Each cleaning rule is described below, and a closing report shows rows and revenue removed per rule.
3. **`transform()`** casts every column to an explicit type and adds `LineRevenue` (quantity times unit price, rounded to pence). It then splits the rows into tables by `row_type` and builds the dimensions and an order table.
4. **`write_db()`** loads the tables into SQLite (`data/retail.db`) with explicit column types, primary keys, foreign keys, and indexes on `invoice_no`, `stock_code`, `customer_id` and `invoice_date`. It creates the metric views, then runs post-load checks: row counts match, keys are present, foreign keys and integrity are clean, revenue ties out and the metric views are checked against the tables they are built from.

`clean()` keeps the source column names; the output tables use snake_case.

## Data model decisions and trade-offs

| Decision | Alternative | Trade-off |
|---|---|---|
| **Separate tables by row type** (sales, cancellations, other charges, stock write-offs) | One flat table with a type column | Revenue metrics stay clean and cannot pick up postage or write-offs by accident. The cost is more tables: net or billed totals need several of them. |
| **Returns and cancellations in one table, not linked to orders** | Split them, or link each return to its order | The data has no field for either. A split needs an arbitrary rule for days between purchase and cancellation, and matching by customer and item works for about 88% of lines but only 32% also match on quantity and price. The cost is that there is no net AOV and no return rate by purchase month. |
| **Orders with no customer ID kept and labelled** | Drop them, or fill in an ID | Keeps 14.7% of sales revenue and invents no customer. The cost is that customer metrics (retention, revenue per customer) describe only the other 85%. |
| **Product revenue only; shipping, fees and adjustments in `other_charges`** | One combined revenue figure | AOV and the product ranking measure products, not postage. The cost is that reconciling to total billed needs both tables. |
| **`fact_orders` as its own table** | Repeat the order total on every line, or recompute it each time | Summing order revenue cannot double count. The cost is one more table, rebuilt on every run. |
| **Two large same-day reversals kept in** (£77k and £168k, both cancelled within minutes) | Exclude them | Nothing is filtered silently and net revenue is unaffected. The cost is that gross sales, AOV, revenue per customer and the product ranking are inflated in two months; each metric's caveats give the figures without them. |
| **Exact duplicates dropped** | Keep every row | Removes likely double entry. The cost is that genuine repeat purchases may go too (0.22% of revenue). |
| **Gross revenue for AOV, revenue per customer and products;** monthly revenue also shows net | Net of returns everywhere | Simple to define and explain. The cost is that these metrics describe revenue as placed, not as kept. |
| **SQLite** | A server database or cloud warehouse | One file, no setup, easy for a reviewer to run and inspect. The cost is that it does not suit many concurrent users or much larger data. |
| **Metrics as SQL views** | Materialised tables | They always agree with the tables and need no refresh step. The cost is recalculation on every query, which is fine at this size. |
| **Surrogate `line_id`; dates stored as text** | Composite keys; a date type | An invoice and item can repeat, so no natural key exists, and SQLite has no date type (the text format works with its date functions). |

## Assumptions and data-quality decisions

The cleaning removes 6,446 of the 541,910 rows (1.2%). The other 535,464 are kept and labelled, so nothing is silently lost.

| Decision | Effect |
|---|---|
| **Exact duplicates dropped** (all columns identical, first copy kept). Repeat items on an invoice are normally one line with a higher quantity, so identical lines look like double entry. | 5,268 rows, £21.7k (0.22% of revenue) |
| **Free sales dropped** (unit price from 0 up to under £0.01). They add no revenue and are mostly stock-count notes with no customer. | 1,178 rows, £0 |
| **Text normalised.** Whitespace trimmed and collapsed; descriptions and stock codes uppercased, which merges case variants such as `85123a` and `85123A`. | No rows removed |
| **Countries standardised:** USA to United States, RSA to South Africa, EIRE to Ireland, Unspecified to Unknown. `European Community` and `Channel Islands` are kept as given because the real country is unknown. | 38 countries incl. Unknown |
| **Cancellations kept separately** with a reason. The data has no reason field, so only special codes get one (manual, postage, discount, samples, fees); ordinary product returns are `not_recorded`. | 9,251 rows, -£893,980; 8,668 `not_recorded` |
| **Stock write-offs kept separately.** They have no price or customer, so mixing them with cancellations would distort return metrics. Reasons (damaged, discarded, lost, sold elsewhere, count correction, unclear) are keyword matches on the free-text description. | 1,336 rows; 862 have no note |
| **Non-product lines moved out of sales.** A sale is a product if its code is 5 digits (optional letter) or a `DCGS*` item. Everything else goes to `other_charges`: shipping, fees, manual entries, samples, gift vouchers and bad-debt adjustments (which include two negative lines, so the adjustment nets to -£11,062). | 2,340 rows, £372.8k, of which shipping £291.4k |
| **Missing CustomerID kept**, not dropped or filled in. Rows are labelled `customer_type` `identified` or `no_id`, and the ID stays a true null. Customer-level metrics use `identified` only; revenue and order totals use both. | 1,371 orders, £1.51M (14.7% of sales revenue) |
| **One country per customer:** the one with the most invoices, ties to the most recent order. Only 8 customers appear under more than one country. Each fact row keeps its own country, so revenue by country should use the fact tables. | 4,371 customers |
| **One description per stock code:** the most common one, ties alphabetical. Write-off rows are skipped because their description is a free-text note. | 115 codes (write-off only) have none |
| **Order revenue is product revenue only.** Postage, fees and adjustments are in `other_charges`, so net figures need both tables. | £10,247,219.32 across 19,773 orders |

The full rule-by-rule account, with the reason for each, is in `metrics_documentation.md`.

## Priorities and why

The aim was to ship something inspectable: a working subset with a clear README is more useful than unfinished breadth. In order:

1. **The pipeline first.** Everything else depends on clean, trustworthy tables, so the load, validation, cleaning and database came first, with checks that fail loudly.
2. **A clear README early,** so that there was always something readable and runnable even if later parts slipped.
3. **The metrics layer.** Five KPIs defined as views and documented (definition, SQL logic, refresh, caveats), because a number without a definition is not usable.
4. **The dashboard last.** It is the most visible part but the least necessary to prove the data work, so it went last. When time ran short, it became a skeleton and a notebook-based mock dashboard rather than a half-working app.

Throughout, simple and checkable beat clever: one database file, plain SQL views, no extra frameworks, and each figure checked against an independent calculation before it went into the docs.

## Estimated time by task

Time was not tracked, so these are estimates.

| Task | Time |
|---|---|
| Part 1: pipeline (load, validation, cleaning, transform, SQLite load) | about 1.5 hours |
| Part 2: metrics layer (SQL views and documentation) | about 1 hour |
| Part 3: dashboard skeleton, mock dashboard notebook and charts, README and documentation | the rest of the session |
| **Total** | **about 3 hours** |

## With more time

- **Finish the dashboard and deploy it.** The skeleton already has the layout and filters. The plan was to wire three filters (date range, country, customer type) into the same calculations as the SQL views, show the five KPI cards, the revenue and retention charts, the top 10 products and the country table, and deploy a public link on Streamlit Community Cloud from a small committed data file.
- **Automated tests for the cleaning rules.** Today they are checked by in-pipeline assertions and by hand against independent calculations; unit tests would protect them when the data changes.
- **Separate returns from cancellations properly,** if the source had an order reference on returns. That would also allow net AOV and a return rate by purchase month.
- **Refresh automation,** such as a scheduled run and a data-freshness check on the dashboard.
