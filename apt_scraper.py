import requests
from bs4 import BeautifulSoup
from datetime import date, timedelta
import pandas as pd
import csv
import time

session = requests.Session()

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/153.0.0.0 Safari/537.36"
}

all_data = []
failed_dates = []

current = date(2026, 9, 17)
end = date(2019, 1, 1)

while current >= end:

    print(f"Scraping {current}...")

    url = "https://www.aptsecurities.com/nse-daily-price.php"
    params = {"date": current.strftime("%Y-%m-%d")}

    response = None
    failure_reason = None

    # -----------------------------
    # RETRY REQUEST
    # -----------------------------

    for attempt in range(1, 4):

        try:
            response = session.get(
                url,
                params=params,
                headers=headers,
                timeout=30
            )

            response.raise_for_status()

            print(f"  Success (attempt {attempt})")
            break

        except requests.exceptions.RequestException as e:

            print(f"  Attempt {attempt} failed: {e}")

            if attempt < 3:
                print("  Retrying in 3 seconds...")
                time.sleep(3)

            else:
                failure_reason = f"Request failed after 3 attempts: {e}"

    # -----------------------------
    # ALL REQUESTS FAILED
    # -----------------------------

    if response is None:
        print("  FAILED — recording date")

        failed_dates.append({
            "Date": current.strftime("%Y-%m-%d"),
            "URL": response.url if response else (
                url + "?" + "&".join(
                    f"{key}={value}"
                    for key, value in params.items()
                )
            ),
            "Reason": failure_reason
        })

        current -= timedelta(days=1)
        continue

    # -----------------------------
    # PARSE HTML
    # -----------------------------

    soup = BeautifulSoup(response.text, "html.parser")

    table = soup.find("table")

    if not table:
        print("  No table found.")

        failed_dates.append({
            "Date": current.strftime("%Y-%m-%d"),
            "URL": response.url,
            "Reason": "No table found"
        })

        current -= timedelta(days=1)
        continue

    rows = table.find_all("tr")

    day_count = 0

    for row in rows:

        cells = row.find_all(["th", "td"])

        values = [
            cell.get_text(" ", strip=True)
            for cell in cells
        ]

        # Skip header row
        if not values or values[0] == "Stock":
            continue

        # We need exactly 9 fields
        if len(values) != 9:
            continue

        all_data.append({
            "Date": current.strftime("%Y-%m-%d"),
            "Stock": values[0],
            "Open": values[1],
            "High": values[2],
            "Low": values[3],
            "Close": values[4],
            "AbsoluteChange": values[5],
            "Transactions": values[6],
            "Volume": values[7],
            "Value": values[8]
        })

        day_count += 1

    print(f"  Stocks collected: {day_count}")

    # -----------------------------
    # TABLE EXISTS BUT NO STOCKS
    # -----------------------------

    if day_count == 0:

        failed_dates.append({
            "Date": current.strftime("%Y-%m-%d"),
            "URL": response.url,
            "Reason": "Table found but no valid stock rows"
        })

    # Small delay between requests
    time.sleep(0.5)

    current -= timedelta(days=1)


# =====================================
# CREATE DATAFRAME
# =====================================

print()
print("=====================================")
print(f"Total records collected: {len(all_data)}")
print("=====================================")

if not all_data:
    print("ERROR: No stock data was collected.")
    exit()

df = pd.DataFrame(all_data)


# =====================================
# CONVERT NUMERIC COLUMNS
# =====================================

numeric_columns = [
    "Open",
    "High",
    "Low",
    "Close",
    "AbsoluteChange",
    "Transactions",
    "Volume",
    "Value"
]

for column in numeric_columns:

    df[column] = (
        df[column]
        .str.replace(",", "", regex=False)
    )

    df[column] = pd.to_numeric(
        df[column],
        errors="coerce"
    )


# =====================================
# SORT
# =====================================

df = df.sort_values(
    ["Date", "Stock"]
).reset_index(drop=True)


# =====================================
# SAVE MAIN CSV
# =====================================

filename = "ngx_daily_prices.csv"

df.to_csv(
    filename,
    index=False
)


# =====================================
# SAVE FAILED DATES
# =====================================

failed_filename = "failed/failed_dates.csv"

with open(
    failed_filename,
    "w",
    newline="",
    encoding="utf-8"
) as f:

    writer = csv.DictWriter(
        f,
        fieldnames=["Date", "URL", "Reason"]
    )

    writer.writeheader()
    writer.writerows(failed_dates)


# =====================================
# SUMMARY
# =====================================

print()
print("=====================================")
print("SCRAPING COMPLETE")
print("=====================================")

print(f"Total records: {len(df)}")
print(f"Unique stocks: {df['Stock'].nunique()}")
print(f"Dates with data: {df['Date'].nunique()}")
print(f"Saved to: {filename}")
print(f"Failed dates: {len(failed_dates)}")
print(f"Failed dates saved to: {failed_filename}")

if failed_dates:
    print()
    print("Failed dates:")

    for failed in failed_dates:
        print(
            f"  {failed['Date']} — "
            f"{failed['Reason']}"
        )
else:
    print()
    print("No completely failed dates.")