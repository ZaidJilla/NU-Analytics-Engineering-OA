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
python pipeline.py              # downloads data, caches to data/online_retail.csv
streamlit run dashboard.py      # dashboard
```

## Layout

| File | Purpose |
|---|---|
| `pipeline.py` | Data load, cleaning, transformation |
| `metrics_definitions.sql` | SQL definitions of each metric |
| `metrics_documentation.md` | Plain-language metric definitions and assumptions |
| `dashboard.py` | Streamlit dashboard |
| `dashboard_link.txt` | Deployed dashboard URL |
| `ai_log.md` | Log of AI usage |
| `time_log.md` | Time spent per task |
| `data/` | Local data cache (gitignored) |

## Approach

_TODO_

## Assumptions and data-quality decisions

_TODO_
