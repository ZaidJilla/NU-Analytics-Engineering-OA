import os
import kagglehub
import pandas as pd

CACHE = "data/online_retail.csv"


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
