# NGX Historical Data Collection & Processing Pipeline

## 1. `apt_scraper`

Scrapes daily price data from the APT Securities website sequentially.

The scraper works reliably back to approximately **2019**, after which the site either does not return usable data or the historical data is unavailable through this endpoint.

**Output:**

* `ngx_daily_prices.csv` — successfully scraped daily price data
* `failed_dates.csv` — dates where the scraper failed or returned no usable data

---

## 2. `check_ngx_dates`

The NGX's older website appears to expose direct URLs to historical daily market reports. These URLs may be unintentionally accessible through the old site. Goes back to around 2014 but the further back you go the less reliably it returns data

The reports follow **three different URL patterns**. This script tests dates against each pattern and records which URLs actually lead to valid report files.

The purpose of this step is to build a reliable list of historical reports before attempting to download and parse them.

**Output:**

* `results.csv` — dates and valid report URLs discovered

---

## 3. `parser`

Downloads the valid NGX report URLs identified by `check_ngx_dates` and extracts the relevant market data from the documents.

Because the NGX reports have changed format over the years, the parser currently has to handle multiple document/table layouts. As a result, some irrelevant or incorrectly interpreted data can still be extracted.

**Output:**

* `ngx_all.csv` — combined parsed data from the downloaded reports
* `failed_urls.csv` — reports that could not be downloaded or parsed successfully

---

## 4. `cleaner` *(WIP)*

Cleans and standardizes the data produced by `parser`.

The NGX reports use different formats across different periods, and some reports contain incomplete fields. This means `ngx_all.csv` currently contains some unnecessary/incorrect records as well as missing values.

The cleaner will eventually:

* Remove irrelevant or incorrectly extracted rows
* Standardize column names and data types to OHCLV(Open, High, Close, Low, Traded Volume)
* Handle differences between historical report formats
* Identify and correct missing or malformed values
* Fill missing market data where it can be reliably inferred
* Flag values that cannot be safely recovered

One important example is **missing closing prices**. Where appropriate, a missing closing price may be reconstructed using the **next trading day's opening price**, depending on why the original report lacks a closing value.

The cleaner may also reveal cases where the parser itself needs to be improved, so cleaning and parser refinement will likely be iterative.

---

# Current Workflow

```text
APT Securities
      │
      ▼
apt_scraper
      │
      ├── ngx_daily_prices.csv
      └── failed_dates.csv


NGX Historical Reports
      │
      ▼
check_ngx_dates
      │
      ▼
results.csv
(valid report URLs)
      │
      ▼
parser
      │
      ├── ngx_all.csv
      └── failed_urls.csv
      │
      ▼
cleaner (WIP)
      │
      ▼
Clean / standardized NGX dataset
```

# TODO

### Priority 1 — Clean and fill missing data

* Remove erroneous/irrelevant records
* Standardize the dataset
* Identify missing values
* Determine which missing values can be reconstructed safely
* Fill recoverable values
* Flag values that cannot be reliably reconstructed

### Priority 2 — Fine-tune the parser

Once the cleaning process reveals recurring extraction errors, modify the parser to handle those report formats more accurately.

The goal is to reduce the amount of cleanup required downstream rather than relying on the cleaner to fix everything.
