# NU Analytics Engineering OA

Take-home assessment: Online Retail dataset (Kaggle `lakshmi25npathi/online-retail-dataset`).

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python pipeline.py                    # load, clean, transform, build data/retail.db
jupyter lab mock_dashboard.ipynb      # mock dashboard with interactive filters
```

The first run downloads the data from Kaggle and caches it as `data/online_retail.csv`; later runs reuse the cache. Every run rebuilds `data/retail.db` from scratch, so reruns give the same database.

**Dashboard status:** the Streamlit dashboard (`dashboard.py`) is an unfinished skeleton: the layout and filters are there, but the KPIs and charts are placeholders. `mock_dashboard.ipynb` is what we have instead: the five KPIs with current values, monthly revenue and retention charts, the top 10 products, a revenue-by-country table and interactive filters (month range, country, customer type). `mock_dashboard.html` is a static snapshot of it that opens in any browser. There is no deployed link.

## Layout

| File | Purpose |
|---|---|
| `pipeline.py` | Data load, validation, cleaning, transformation, SQLite load |
| `metrics_definitions.sql` | SQL definitions of each metric |
| `metrics_documentation.md` | Plain-language metric definitions and assumptions |
| `mock_dashboard.ipynb` | Polished notebook standing in for the dashboard: KPIs, charts, country table, filters |
| `mock_dashboard.html` | Static snapshot of the mock dashboard (no filters) |
| `dashboard.py` | Streamlit dashboard skeleton (unfinished) |
| `dashboard_link.txt` | Dashboard link: none deployed, see note in file |
| `scratch.ipynb` | Notebook for trying ideas against the pipeline and database |
| `ai_log.md` | Log of AI usage |
| `data/` | Local data cache and `retail.db` (gitignored) |

## Approach

The pipeline is four steps in `pipeline.py`, run in order by `main()`:

1. **`load()`** reads the "Year 2010-2011" sheet of the Kaggle workbook (541,910 rows) and caches it as CSV.
2. **`clean()`** runs `validate()` first, then applies row-level fixes. Hard checks (columns present, no nulls in required fields, correct types, invoice format, dates in range) stop the run. Soft checks (duplicates, missing IDs, bad prices and so on) print counts and carry on. Each cleaning rule is described below, and a closing report shows rows and revenue removed per rule.
3. **`transform()`** casts every column to an explicit type and adds `LineRevenue` (quantity times unit price, rounded to pence). It then splits the rows into tables by `row_type` and builds the dimensions and an order table.
4. **`write_db()`** loads the tables into SQLite (`data/retail.db`) with explicit column types, primary keys, foreign keys, and indexes on `invoice_no`, `stock_code`, `customer_id` and `invoice_date`. It then runs post-load checks: row counts match, keys are present, foreign keys and integrity are clean, and revenue ties out.

Every cleaned row gets a `row_type` and lands in exactly one table:

| Table | Rows | Contents |
|---|---|---|
| `fact_sales` | 522,537 | Product sales, one row per invoice line |
| `fact_orders` | 19,773 | One row per sales invoice: line count, units, order revenue |
| `cancelled_orders` | 9,251 | Customer cancellations and returns (invoices starting with `C`), with a reason |
| `other_charges` | 2,340 | Postage, fees, manual entries, adjustments, vouchers, samples, with a category |
| `stock_adjustments` | 1,336 | Warehouse write-offs (negative quantity, no `C` prefix), with a reason and the original note |
| `dim_product` | 3,942 | One row per stock code with its most common description |
| `dim_customer` | 4,371 | One row per known customer with a main country |

`clean()` keeps the source column names; the output tables use snake_case.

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

Metric definitions and the reasoning behind these choices are in `metrics_documentation.md`.
