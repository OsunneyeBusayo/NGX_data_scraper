import argparse
import csv
import time
from datetime import date, timedelta
from urllib.parse import quote

import requests

BASE = "https://doclib.ngxgroup.com/DownloadsContent/"

PATTERNS = [
    "Daily Summary for {d}.pdf",
    "DAILY SUMMARY FOR {d}.pdf",
    "Daily Official List - Equities for {d}.pdf"
]


def build_url(d: date, pattern: str) -> str:
    datestr = d.strftime("%d-%m-%Y")
    filename = pattern.format(d=datestr)
    return BASE + quote(filename)


def check_date(d: date, session: requests.Session):
    failed_urls = []

    for pattern in PATTERNS:
        url = build_url(d, pattern)

        try:
            resp = session.head(
                url,
                allow_redirects=True,
                timeout=15
            )

            ctype = resp.headers.get("Content-Type", "").lower()

            if resp.status_code == 200 and "pdf" in ctype:
                return url, failed_urls

            # Some IIS/ASP.NET setups don't answer HEAD properly
            if resp.status_code in (403, 405, 500):
                resp = session.get(
                    url,
                    timeout=15,
                    stream=True
                )

                ctype = resp.headers.get("Content-Type", "").lower()
                ok = resp.status_code == 200 and "pdf" in ctype

                resp.close()

                if ok:
                    return url, failed_urls

            failed_urls.append(url)

        except requests.RequestException:
            failed_urls.append(url)

    return None, failed_urls


def daterange(start: date, end: date):
    d = end

    while d >= start:
        yield d
        d -= timedelta(days=1)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--start",
        required=True,
        help="YYYY-MM-DD, earliest date to check"
    )

    parser.add_argument(
        "--end",
        required=True,
        help="YYYY-MM-DD, latest date to check"
    )

    parser.add_argument(
        "--out",
        default="ngx_availability.csv"
    )

    parser.add_argument(
        "--failed-out",
        default="failed_urls.csv"
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=0.3,
        help="seconds between dates"
    )

    args = parser.parse_args()

    start = date.fromisoformat(args.start)
    end = date.fromisoformat(args.end)

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (research script)"
    })

    with open(args.out, "w", newline="", encoding="utf-8") as results_file, \
         open(args.failed_out, "w", newline="", encoding="utf-8") as failed_file:

        writer = csv.writer(results_file)
        failed_writer = csv.writer(failed_file)

        writer.writerow(["date", "found", "url"])
        failed_writer.writerow(["date", "url"])

        for d in daterange(start, end):

            url, failed_urls = check_date(d, session)

            found = bool(url)

            # Main results file
            writer.writerow([
                d.isoformat(),
                found,
                url or ""
            ])

            # Failed URLs file
            if not found:
                for failed_url in failed_urls:
                    failed_writer.writerow([
                        d.isoformat(),
                        failed_url
                    ])

            print(
                f"{d.isoformat()}  "
                f"{'OK  ' if found else 'MISS'}  "
                f"{url or ''}"
            )

            time.sleep(args.delay)

    print(f"\nDone.")
    print(f"Results: {args.out}")
    print(f"Failed URLs: {args.failed_out}")


if __name__ == "__main__":
    main()