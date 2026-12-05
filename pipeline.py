import os
import kagglehub
import numpy as np
import pandas as pd

CACHE = "data/online_retail.csv"
DB_PATH = "data/retail.db"
# Sales priced below this (in GBP) are treated as free and dropped
MIN_PRICE = 0.01
# Product StockCodes: 5 digits (optional letter suffix) or a DCGS* item
PRODUCT_CODE = r"^(\d{5}|DCGS)"


def load():
    # Use the cached CSV if it exists (fast reruns)
    if os.path.exists(CACHE):
        return pd.read_csv(
            CACHE,
            dtype={"InvoiceNo": str, "StockCode": str},
            parse_dates=["InvoiceDate"],
        )

    path = kagglehub.dataset_download("lakshmi25npathi/online-retail-dataset")
    file = os.path.join(path, "online_retail_II.xlsx")

    df = pd.read_excel(
        file,
        sheet_name="Year 2010-2011",
        dtype={"Invoice": str, "StockCode": str},
    )
    df = df.rename(
        columns={
            "Invoice": "InvoiceNo",
            "Price": "UnitPrice",
            "Customer ID": "CustomerID",
        }
    )

    os.makedirs("data", exist_ok=True)
    df.to_csv(CACHE, index=False)
    return df


EXPECTED_COLUMNS = [
    "InvoiceNo",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "UnitPrice",
    "CustomerID",
    "Country",
]
# Columns that must never be null; Description and CustomerID are allowed gaps
REQUIRED_NON_NULL = [
    "InvoiceNo",
    "StockCode",
    "Quantity",
    "InvoiceDate",
    "UnitPrice",
    "Country",
]
# Expected window for the "Year 2010-2011" sheet
DATE_MIN, DATE_MAX = pd.Timestamp("2010-12-01"), pd.Timestamp("2011-12-31")
# Stock codes that are fees/adjustments, not products
NON_PRODUCT_CODES = r"^(POST|DOT|M|D|S|C2|BANK CHARGES|AMAZONFEE|CRUK|B|ADJUST)$"


def validate(df):
    """Check the raw data. Hard checks raise; soft checks print and move on."""
    # ---- HARD: if these fail the file is wrong and nothing downstream is safe
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    assert not missing, f"Missing columns: {missing}"
    assert len(df) > 0, "Dataset is empty"

    nulls = df[REQUIRED_NON_NULL].isna().sum()
    assert nulls.sum() == 0, f"Nulls in required columns:\n{nulls[nulls > 0]}"

    assert pd.api.types.is_datetime64_any_dtype(df["InvoiceDate"]), (
        "InvoiceDate not parsed as datetime"
    )
    for col in ["Quantity", "UnitPrice"]:
        assert pd.api.types.is_numeric_dtype(df[col]), f"{col} is not numeric"

    bad_inv = ~df["InvoiceNo"].str.match(r"^[CA]?\d{6}$")
    assert not bad_inv.any(), (
        f"Unexpected InvoiceNo format: {df.loc[bad_inv, 'InvoiceNo'].unique()[:5]}"
    )

    out_of_range = ~df["InvoiceDate"].between(DATE_MIN, DATE_MAX)
    assert not out_of_range.any(), (
        f"{out_of_range.sum()} rows outside {DATE_MIN.date()}..{DATE_MAX.date()}"
    )

    # ---- SOFT: known issues that clean() handles; report size so we can document it
    is_cancel = df["InvoiceNo"].str.startswith("C")
    soft = {
        "exact duplicate rows": df.duplicated().sum(),
        "missing CustomerID": df["CustomerID"].isna().sum(),
        "missing Description": df["Description"].isna().sum(),
        "UnitPrice <= 0": (df["UnitPrice"] <= 0).sum(),
        "Quantity <= 0 on non-cancel invoice": (
            (df["Quantity"] <= 0) & ~is_cancel
        ).sum(),
        "Quantity > 0 on cancel invoice": ((df["Quantity"] > 0) & is_cancel).sum(),
        "cancellation invoices (C...)": is_cancel.sum(),
        "adjustment invoices (A...)": df["InvoiceNo"].str.startswith("A").sum(),
        "non-product StockCodes": df["StockCode"]
        .str.upper()
        .str.match(NON_PRODUCT_CODES)
        .sum(),
    }
    print(f"validate: {len(df):,} rows, hard checks passed")
    for name, n in soft.items():
        flag = "WARN" if n else "ok  "
        print(f"  [{flag}] {name}: {n:,} ({n / len(df):.2%})")
    return soft


def clean(df):
    """Raw rows in, cleaned rows out. Row-level fixes only; no reshaping."""
    validate(df)
    rows_in = len(df)
    drops = {}  # rule name -> (rows dropped, revenue dropped); printed at the end

    # Exact duplicates: drop repeats of a fully identical row, keep the first.
    # Repeat items on an invoice are normally merged into one line, so these
    # look like double entry. Only ~0.2% of revenue either way.
    dup = df.duplicated()
    drops["exact duplicates"] = (
        dup.sum(),
        (df.loc[dup, "Quantity"] * df.loc[dup, "UnitPrice"]).sum(),
    )
    df = df[~dup].copy()

    # Text normalisation: trim, collapse repeated spaces, uppercase codes and
    # descriptions (the dataset's own convention for product names). Uppercasing
    # StockCode merges case variants like '85123a' / '85123A'.
    for col in ["Description", "Country"]:
        df[col] = df[col].str.strip().str.replace(r"\s+", " ", regex=True)
    df["Description"] = df["Description"].str.upper()
    df["StockCode"] = df["StockCode"].str.strip().str.upper()

    # Country: standardise to full names; 'Unspecified' becomes 'Unknown' so those
    # rows still show up in group-bys. 'European Community' and 'Channel Islands'
    # are not countries but are kept as given since we can't tell which country.
    df["Country"] = df["Country"].replace(
        {
            "USA": "United States",
            "RSA": "South Africa",
            "EIRE": "Ireland",
            "Unspecified": "Unknown",
        }
    )

    # Row type: tag each row before any price filtering, since write-offs have
    # UnitPrice 0 and would otherwise be dropped as free items.
    #   cancellation     - InvoiceNo starts with 'C' (customer return)
    #   stock_adjustment - negative Quantity on a non-C invoice (warehouse write-off)
    #   sale             - everything else
    code = df["StockCode"]
    desc = df["Description"].fillna("").str.lower()
    is_cancel = df["InvoiceNo"].str.startswith("C")
    is_adjust = (df["Quantity"] < 0) & ~is_cancel

    df["row_type"] = np.select(
        [is_cancel, is_adjust], ["cancellation", "stock_adjustment"], "sale"
    )

    # Cancellation reason: the data has none, so only special stock codes get one.
    # Ordinary product returns stay 'not_recorded' rather than guessed.
    cancel_reason = np.select(
        [
            code == "M",
            code == "POST",
            code == "D",
            code == "S",
            code.isin(["DOT", "C2", "BANK CHARGES", "AMAZONFEE", "CRUK", "B"]),
        ],
        ["manual_adjustment", "postage_refund", "discount", "samples", "fee_or_charge"],
        "not_recorded",
    )
    # Write-off reason: keyword match on the free-text Description, first match wins.
    adjust_reason = np.select(
        [
            desc == "",
            desc.str.contains(
                "damage|smash|crush|wet|water|rust|smudge|broken|mould|crack|faulty"
            ),
            desc.str.contains("throw|destroy|unsaleable"),
            desc.str.contains("missing|lost"),
            desc.str.contains("dotcom|ebay|amazon|sold as"),
            desc.str.contains("incorrect|counted|reverse|adjust|mistake|error"),
            desc.str.contains(r"check|\?"),
        ],
        [
            "not_recorded",
            "damaged",
            "discarded",
            "lost_or_missing",
            "sold_other_channel",
            "stock_count_correction",
            "unclear",
        ],
        "other",
    )
    # Sales get no reason; the other two row types get theirs from above.
    df["reason"] = np.select(
        [is_cancel, is_adjust], [cancel_reason, adjust_reason], None
    )

    # Free items: drop sale rows priced from 0 up to MIN_PRICE (zero and token
    # prices like 0.001). They add no revenue and most have no customer or
    # description. Negative prices are not free: they are bad-debt adjustments and
    # fall through to other_charge below. Stock adjustments are free by nature, so
    # they are kept in their own table instead.
    free = (df["row_type"] == "sale") & df["UnitPrice"].between(
        0, MIN_PRICE, inclusive="left"
    )
    drops["free sales (price 0 to MIN_PRICE)"] = (
        free.sum(),
        (df.loc[free, "Quantity"] * df.loc[free, "UnitPrice"]).sum(),
    )
    df = df[~free]

    # Non-product lines: a sale is a product if its StockCode is a 5-digit code
    # (optionally with a letter suffix) or a DCGS* item. Anything else is postage,
    # a fee, a manual entry, an adjustment, samples or a gift voucher, so it is
    # moved out of sales into row_type 'other_charge' with a category. This keeps
    # product revenue clean while the money stays traceable. Cancellations are
    # untouched; their reasons already use these codes.
    nonproduct = (df["row_type"] == "sale") & ~df["StockCode"].str.match(PRODUCT_CODE)
    charge_code = df["StockCode"]
    charge_category = np.select(
        [
            charge_code.isin(["POST", "DOT", "C2"]),
            charge_code.isin(["BANK CHARGES", "AMAZONFEE"]),
            charge_code == "M",
            charge_code == "B",
            charge_code == "S",
            charge_code.str.startswith("GIFT_"),
        ],
        [
            "shipping",
            "fee",
            "manual_entry",
            "bad_debt_adjustment",
            "samples",
            "gift_voucher",
        ],
        "other",
    )
    df.loc[nonproduct, "row_type"] = "other_charge"
    df.loc[nonproduct, "reason"] = charge_category[nonproduct.to_numpy()]

    # Customer type: rows with no CustomerID are kept (they are real revenue) but
    # labelled so metrics can be split. 'identified' rows support customer-level
    # metrics; 'no_id' rows count toward totals only. CustomerID stays a true null
    # for no_id rows, never a placeholder, so no fake customer is created.
    df["customer_type"] = np.where(df["CustomerID"].notna(), "identified", "no_id")

    # Report: what each rule removed, then what is left by row type. These are the
    # numbers for metrics_documentation.md. Rows are removed only by the two rules
    # above; everything else is kept and labelled.
    print(f"\nclean: {rows_in:,} rows in, {len(df):,} rows out")
    for rule, (n, rev) in drops.items():
        print(f"  dropped {n:>7,} rows  revenue {rev:>12,.2f}  {rule}")
    kept = df.assign(revenue=df["Quantity"] * df["UnitPrice"])
    by_type = kept.groupby("row_type").agg(
        rows=("revenue", "size"), revenue=("revenue", "sum")
    )
    print("  kept by row type:")
    print(by_type.round(2).to_string())
    assert rows_in - sum(n for n, _ in drops.values()) == len(df), (
        "drop counts don't add up"
    )
    return df


# Explicit type for every column coming out of clean(). CustomerID uses pandas'
# nullable Int64 because no_id rows have no customer (a plain int can't hold null).
# "string" is pandas' nullable text type, so missing text stays a proper null.
DTYPES = {
    "InvoiceNo": "string",
    "StockCode": "string",
    "Description": "string",
    "Quantity": "int64",
    "InvoiceDate": "datetime64[ns]",
    "UnitPrice": "float64",
    "CustomerID": "Int64",
    "Country": "string",
    "row_type": "string",
    "reason": "string",
    "customer_type": "string",
}


# snake_case names for the output tables (clean() works with the raw names)
COLUMN_NAMES = {
    "InvoiceNo": "invoice_no",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_date",
    "UnitPrice": "unit_price",
    "CustomerID": "customer_id",
    "Country": "country",
    "LineRevenue": "line_revenue",
}


def transform(df):
    """Cleaned rows in, dict of typed tables out."""
    # Cast every column to its declared type. Int64 raises if CustomerID ever holds
    # a non-whole number, so this doubles as a check.
    df = df.astype(DTYPES)

    # Line revenue: Quantity * UnitPrice for each row, rounded to pence to remove
    # float noise (e.g. 6 * 2.55). It is signed, so cancellations come out negative
    # (the refund value) and other row types carry their own sign.
    df["LineRevenue"] = (df["Quantity"] * df["UnitPrice"]).round(2)

    # dim_product: one row per StockCode seen in any table, so every fact joins to
    # it. Description is the code's most common one (ties go to the alphabetically
    # first, so reruns are stable). Stock-adjustment rows are skipped because their
    # Description is a free-text note (CHECK, DAMAGED), not a product name; codes
    # that only appear there keep a null description.
    desc_counts = (
        df[df["row_type"] != "stock_adjustment"]
        .dropna(subset=["Description"])
        .groupby(["StockCode", "Description"])
        .size()
        .reset_index(name="n")
        .sort_values(["StockCode", "n", "Description"], ascending=[True, False, True])
        .drop_duplicates("StockCode")
    )
    dim_product = (
        df[["StockCode"]]
        .drop_duplicates()
        .merge(desc_counts[["StockCode", "Description"]], on="StockCode", how="left")
        .sort_values("StockCode")
        .reset_index(drop=True)
    )


    # dim_customer: one row per known CustomerID (no_id rows have no customer).
    # Country is the one with the most distinct invoices; ties go to the most
    # recent order. Only 8 customers appear under more than one country, mostly a
    # main country plus the odd one-off ship-to, and each invoice keeps its own
    # country on the fact tables, so no location history is lost.
    customer_country = (
        df.dropna(subset=["CustomerID"])
        .groupby(["CustomerID", "Country"])
        .agg(invoices=("InvoiceNo", "nunique"), last_order=("InvoiceDate", "max"))
        .reset_index()
        .sort_values(
            ["CustomerID", "invoices", "last_order", "Country"],
            ascending=[True, False, False, True],
        )
    )
    dim_customer = customer_country.drop_duplicates("CustomerID")[
        ["CustomerID", "Country"]
    ].reset_index(drop=True)

    # Route every row to exactly one table by its row_type, so each row is labelled
    # as a sale, cancellation, stock adjustment or other charge. row_type is kept
    # as a column in each table so the label travels with the data. CustomerID
    # stays null for no_id rows, so it is not a required foreign key.
    line_cols = [
        "InvoiceNo", "StockCode", "CustomerID", "customer_type", "Country",
        "InvoiceDate", "Quantity", "UnitPrice", "LineRevenue",
    ]
    by_type = {t: g for t, g in df.groupby("row_type")}
    assert set(by_type) == {"sale", "cancellation", "stock_adjustment", "other_charge"}, (
        f"Unexpected row_type values: {sorted(by_type)}"
    )

    # fact_sales: product sales only, one row per invoice line.
    fact_sales = by_type["sale"][["row_type"] + line_cols]

    # cancelled_orders: 'C' invoices (negative quantity and revenue = refund value)
    # with the reason worked out in clean().
    cancelled_orders = by_type["cancellation"][["row_type"] + line_cols + ["reason"]]

    # other_charges: postage, fees, manual entries, adjustments, vouchers, samples.
    # clean() stored the category in reason; it is renamed here.
    other_charges = by_type["other_charge"][["row_type"] + line_cols + ["reason"]].rename(
        columns={"reason": "category"}
    )

    # stock_adjustments: warehouse write-offs. No price or customer; the free-text
    # Description becomes the note.
    stock_adjustments = by_type["stock_adjustment"][
        ["row_type", "InvoiceNo", "StockCode", "InvoiceDate", "Quantity", "reason", "Description"]
    ].rename(columns={"Description": "note"})

    # fact_orders: one row per sales invoice (product revenue only). Each invoice
    # has one customer and one country, so taking the first is safe (checked below);
    # the order date is the earliest line, since a few orders span several minutes.
    one_each = fact_sales.groupby("InvoiceNo")[["CustomerID", "Country"]].nunique(dropna=True)
    assert (one_each <= 1).all().all(), "An invoice has more than one customer or country"
    fact_orders = (
        fact_sales.groupby("InvoiceNo")
        .agg(
            CustomerID=("CustomerID", "first"),
            customer_type=("customer_type", "first"),
            Country=("Country", "first"),
            InvoiceDate=("InvoiceDate", "min"),
            line_count=("StockCode", "size"),
            units=("Quantity", "sum"),
            order_revenue=("LineRevenue", "sum"),
        )
        .reset_index()
    )
    fact_orders["order_revenue"] = fact_orders["order_revenue"].round(2)
    fact_orders["line_count"] = fact_orders["line_count"].astype("int64")

    tables = {
        "dim_product": dim_product,
        "dim_customer": dim_customer,
        "fact_sales": fact_sales,
        "fact_orders": fact_orders,
        "cancelled_orders": cancelled_orders,
        "other_charges": other_charges,
        "stock_adjustments": stock_adjustments,
    }

    # Nothing lost or duplicated: the four row tables hold every cleaned row, and
    # order revenue ties to line revenue.
    routed = sum(len(tables[n]) for n in
                 ["fact_sales", "cancelled_orders", "other_charges", "stock_adjustments"])
    assert routed == len(df), f"{routed} rows routed, {len(df)} expected"
    assert round(fact_orders["order_revenue"].sum() - fact_sales["LineRevenue"].sum(), 2) == 0

    # Output columns use snake_case, the usual SQL convention.
    return {name: t.rename(columns=COLUMN_NAMES) for name, t in tables.items()}


def write_db(tables, path=DB_PATH):
    """Write each table to SQLite, then sanity-check what landed."""
    # TODO 1. Connect to SQLite at `path`
    # TODO 2. Write each table with explicit column types (replace if exists)
    # TODO 3. Create indexes on join / filter columns
    # TODO 4. Post-load checks: row counts match, no null keys, revenue ties out
    pass


def main():
    df = load()
    df = clean(df)
    tables = transform(df)
    write_db(tables)


if __name__ == "__main__":
    main()
