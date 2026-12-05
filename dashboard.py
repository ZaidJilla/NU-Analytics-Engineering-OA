"""Streamlit dashboard: SKELETON ONLY.

The page layout and filters are in place, but the KPI values, charts and country
table are placeholders (see the TODOs). The KPIs and charts are built out in the
Jupyter notebook instead; see the README.

Run with: streamlit run dashboard.py   (needs data/retail.db from `python pipeline.py`)
"""

import os
import sqlite3

import pandas as pd
import streamlit as st

DB_PATH = "data/retail.db"

st.set_page_config(page_title="Online Retail KPIs", layout="wide")


@st.cache_data
def filter_options():
    """Months, countries and customer types available to filter on."""
    with sqlite3.connect(DB_PATH) as con:
        months = pd.read_sql_query(
            "SELECT DISTINCT strftime('%Y-%m', invoice_date) AS month FROM fact_sales ORDER BY 1", con
        )["month"].tolist()
        countries = pd.read_sql_query(
            "SELECT DISTINCT country FROM fact_sales ORDER BY 1", con
        )["country"].tolist()
    return months, countries


# Header
st.title("Online Retail: Revenue and Customer KPIs")
st.warning(
    "Work in progress: this page is a skeleton. The KPIs and charts are built in the "
    "Jupyter notebook; the dashboard itself was not finished."
)

if not os.path.exists(DB_PATH):
    st.error("data/retail.db not found. Run `python pipeline.py` first.")
    st.stop()

months, countries = filter_options()

# Filters (sidebar). Every KPI and chart below should respond to these.
with st.sidebar:
    st.header("Filters")
    start, end = st.select_slider("Date range (months)", options=months, value=(months[0], months[-1]))
    chosen_countries = st.multiselect("Country", countries, default=countries)
    chosen_types = st.multiselect(
        "Customer type", ["identified", "no_id"], default=["identified", "no_id"]
    )
    # TODO: pass these three selections into the queries below

# KPI row: the five metrics from metrics_definitions.sql
st.subheader("Key metrics")
kpis = [
    "Net revenue",             # monthly_revenue
    "Customer retention",      # customer_retention_overall
    "Average order value",     # aov_overall
    "Revenue per customer",    # revenue_per_customer_overall
    "Top product",             # product_revenue
]
for col, label in zip(st.columns(len(kpis)), kpis):
    col.metric(label, "—")  # TODO: filtered value

# Time series
left, right = st.columns(2)
with left:
    st.subheader("Monthly revenue")
    st.info("TODO: line chart of gross sales, cancellations and net revenue by month")
with right:
    st.subheader("Monthly customer retention")
    st.info("TODO: line chart of retention rate by month, flagging partial months")

# Products and geography
left, right = st.columns(2)
with left:
    st.subheader("Top 10 products by revenue")
    st.info("TODO: horizontal bar chart from product_revenue")
with right:
    st.subheader("Revenue by country")
    st.info("TODO: sortable table with revenue, share, orders, customers and AOV per country")

# Notes
st.caption(
    "Notes: December 2011 is a partial month (data ends 9 December). Two large same-day "
    "reversals are left in and affect gross sales, AOV and the product ranking. Orders with "
    "no customer ID are excluded from customer metrics. See metrics_documentation.md."
)
