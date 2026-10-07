"""
Extract structured data from NGX PDF reports.

Supported NGX PDF formats
-------------------------

1. DAILY OFFICIAL LIST - EQUITIES
   Example:
       Daily Official List - Equities for 30-12-2019.pdf

   PDF header:
       Daily Official List (Equities) For 30/12/2019

   Typical columns:
       Symbol
       Security Name
       Public Quotation Price
       Official Open
       Official Close
       Current Market Price
       Ex-Business Done Date
       Qty
       High
       Low
       Last Ex-Div Date
       Last Ex-Sc Date
       Dividends
       EPS
       P.E.


2. OLD DAILY SUMMARY
   Example:
       Daily Summary for 31-12-2014.pdf

   PDF header:
       Daily Summary (Equities)
       Activity Summary on Board EQTY

   Typical columns:
       Company
       Symbol
       No. of Deals
       Current Price
       Quantity Traded
       Value Traded


3. MODERN DAILY SUMMARY / PRICE LIST
   Example:
       Daily Summary for 31-12-2019.pdf

   PDF header:
       Price List (Equities)
       PRICES FOR MAIN BOARD SECURITIES

   Typical columns:
       S/N
       Company
       Market Cap(Nm)
       Price
       %Change
       Trades
       Volume


Input CSV
---------
The input CSV must contain a column named "url":

    url
    https://.../Daily%20Summary%20for%2031-12-2014.pdf
    https://.../Daily%20Summary%20for%2031-12-2019.pdf
    https://.../Daily%20Official%20List%20-%20Equities%20for%2030-12-2019.pdf


Install
-------
    pip install pdfplumber pandas requests


Usage
-----
    python extract_ngx.py --csv urls.csv --out ngx_all.csv

Optional delay:

    python extract_ngx.py --csv urls.csv --out ngx_all.csv --delay 1
"""

import argparse
import io
import re
import sys
import time

import pandas as pd


# ============================================================================
# GENERAL CONSTANTS
# ============================================================================

NUM = r"[\d,]+(?:\.\d+)?"

DATE_DMY = r"\d{2}/\d{2}/\d{2,4}"


# ============================================================================
# DOCUMENT FAMILY DETECTION
# ============================================================================

def identify_document_family(url):
    """
    Identify the broad NGX document family from the URL.

    Returns:
        OFFICIAL_LIST
        DAILY_SUMMARY
        None
    """

    filename = url.lower()

    if "daily official list - equities" in filename:
        return "OFFICIAL_LIST"

    if "daily summary" in filename:
        return "DAILY_SUMMARY"

    return None


# ============================================================================
# FORMAT 1 — DAILY OFFICIAL LIST
# ============================================================================

OFFICIAL_TITLE = re.compile(
    r"^Daily Official List \(Equities\) For "
    r"(?P<date>\d{2}/\d{2}/\d{4})$"
)

OFFICIAL_BOARD = re.compile(
    r"^(?P<board>.+?)$"
)

OFFICIAL_COLUMN_HEADER = re.compile(
    r"^Symbol\s+Security Name$"
)


# A line that begins with a symbol and is followed eventually by numeric data.
#
# Examples:
#
#   OKOMUOIL OKOMU OIL PALM PLC. 0.50 55.00 55.85 ...
#
#   CAVERTON CAVERTON
#   OFFSHORE
#   SUPPORT GRP PLC
#   0.50 2.67 2.65 ...
#
OFFICIAL_SYMBOL_START = re.compile(
    r"^(?P<symbol>[A-Z0-9][A-Z0-9&.\-]{1,20})\s+(?P<rest>.+)$"
)


OFFICIAL_DATA_START = re.compile(
    rf"^(?P<public_price>{NUM})\s+"
    rf"(?P<official_open>{NUM}|-|\+|N/?A)"
)

OFFICIAL_DATE = re.compile(
    r"\d{2}/\d{2}/\d{2}"
)


# ============================================================================
# FORMAT 2 — OLD DAILY SUMMARY
#
# "Daily Summary (Equities)"
# ============================================================================

OLD_ASSET_HEADER = re.compile(
    r"^Daily Summary \((?P<asset>[A-Za-z]+)\)$"
)

OLD_SUBSECTOR_HEADER = re.compile(
    r"^(?P<subsector>.+?)\s+"
    r"Symbol\s+"
    r"No\. of Deals\s+"
    r"Current Price\s+"
    r"Quantity Traded\s+"
    r"Value Traded$"
)

OLD_DATA_ROW = re.compile(
    rf"^(?P<company>.+?)\s+"
    rf"(?P<symbol>[A-Z0-9][A-Z0-9\-]{{1,20}})\s+"
    rf"(?P<deals>\d[\d,]*)\s+"
    rf"(?P<price>{NUM})\s+"
    rf"(?P<qty>{NUM})\s+"
    rf"(?P<value>{NUM})\s*$"
)


# ============================================================================
# FORMAT 3 — MODERN DAILY SUMMARY
#
# "Price List (Equities)"
# "Price List (ETP)"
# "Price List (BONDS)"
# ============================================================================

MODERN_ASSET_HEADER = re.compile(
    r"^Price List \((?P<asset>[A-Za-z]+)\)$"
)

MODERN_SUBSECTOR_HEADER = re.compile(
    r"^S/N\s+"
    r"(?P<subsector>.+?)\s+"
    r"MARKET CAP\(Nm\)\s+"
    r"PRICE\s+"
    r"%CHANGE\s+"
    r"TRADES\s+"
    r"VOLUME$"
)

MODERN_DATA_ROW = re.compile(
    rf"^(?P<sn>\d+)\s+"
    rf"(?P<company>.+?)\s+"
    rf"(?P<mktcap>{NUM})\s+"
    rf"(?P<price>{NUM})\s+"
    rf"(?P<pctchange>-|-?{NUM})\s+"
    rf"(?P<trades>{NUM})\s+"
    rf"(?P<volume>{NUM})\s*$"
)


# ============================================================================
# COMMON HEADERS
# ============================================================================

BOARD_HEADER = re.compile(
    r"^PRICES FOR (?P<board>.+?) SECURITIES$"
)

DATE_LINE = re.compile(
    r"(?:"
    r"Daily Summary as of|"
    r"Prices for Securities Traded as of|"
    r"Daily Official List \(Equities\) For"
    r")\s+"
    r"(?P<date>\d{2}[/-]\d{2}[/-]\d{2,4})"
)

PRINTED_LINE = re.compile(
    r"^Printed\s+"
)

PUBLISHED_LINE = re.compile(
    r"^Published by"
)

PAGE_LINE = re.compile(
    r"Page\s+\d+\s+of"
)

COPYRIGHT_LINE = re.compile(
    r"^Copyright"
)


# ============================================================================
# GENERIC SECTOR DETECTION
# ============================================================================

def looks_like_sector(line):
    """
    Detect sector headings such as:

        AGRICULTURE
        CONGLOMERATES
        CONSTRUCTION/REAL ESTATE
        CONSUMER GOODS
        FINANCIAL SERVICES
        INDUSTRIAL GOODS
        NATURAL RESOURCES
        OIL AND GAS
        SERVICES

    We deliberately require uppercase text.
    """

    line = line.strip()

    if not line:
        return False

    if len(line) > 80:
        return False

    # Sector names are generally uppercase.
    if line != line.upper():
        return False

    # Exclude obvious headers.
    excluded = {
        "SYMBOL",
        "SECURITY NAME",
        "COMPANY",
        "MARKET CAP(NM)",
        "PRICE",
        "TRADES",
        "VOLUME",
        "EQTY",
        "EQTY - MAIN BOARD",
        "MAIN BOARD",
        "DAILY SUMMARY",
        "DAILY SUMMARY (EQUITIES)",
        "DAILY SUMMARY (BONDS)",
        "DAILY SUMMARY (ETP)",
    }

    if line in excluded:
        return False

    # Avoid lines that are almost certainly data.
    if re.search(r"\d", line):
        return False

    # Must contain at least one letter.
    if not re.search(r"[A-Z]", line):
        return False

    # Reasonable sector-like characters.
    return bool(re.match(r"^[A-Z][A-Z &/\-'.]+$", line))


# ============================================================================
# NOISE
# ============================================================================

def is_noise(line):
    """
    Return True for page headers/footers that should not be parsed as data.
    """

    line = line.strip()

    if not line:
        return True

    if PRINTED_LINE.match(line):
        return True

    if PUBLISHED_LINE.match(line):
        return True

    if PAGE_LINE.search(line):
        return True

    if COPYRIGHT_LINE.match(line):
        return True

    return False


# ============================================================================
# LOAD PDF
# ============================================================================

def load_pdf_lines(url=None, path=None):
    """
    Download a PDF from a URL or load a local PDF.

    Returns:
        list[str]
    """

    import pdfplumber

    if url:
        import requests

        print(f"Downloading: {url}")

        response = requests.get(
            url,
            timeout=60,
            headers={
                "User-Agent": "Mozilla/5.0"
            }
        )

        response.raise_for_status()

        fh = io.BytesIO(response.content)

    elif path:
        fh = path

    else:
        raise ValueError(
            "Either url or path must be supplied."
        )

    lines = []

    with pdfplumber.open(fh) as pdf:

        for page in pdf.pages:

            text = page.extract_text() or ""

            page_lines = text.splitlines()

            lines.extend(page_lines)

    return lines


# ============================================================================
# DATE NORMALIZATION
# ============================================================================

def normalize_date(value):
    """
    Convert:

        31/12/2019
        31-12-2019
        31/12/19

    to:

        2019-12-31

    If conversion fails, return the original value.
    """

    if not value:
        return None

    value = value.replace("-", "/")

    parts = value.split("/")

    if len(parts) != 3:
        return value

    day, month, year = parts

    if len(year) == 2:

        year_int = int(year)

        if year_int >= 70:
            year = "19" + year
        else:
            year = "20" + year

    return f"{year}-{month.zfill(2)}-{day.zfill(2)}"


# ============================================================================
# DETECT EXACT FORMAT
# ============================================================================

def detect_format(lines, url=None):
    """
    Detect the exact NGX PDF format.

    URL is used first to identify the broad family.

    For Daily Summary PDFs, the actual PDF header determines
    whether it is the old or modern format.

    Returns:

        OFFICIAL_LIST
        SUMMARY_OLD
        SUMMARY_MODERN
    """

    family = identify_document_family(url) if url else None

    # ------------------------------------------------------------------
    # Official List
    # ------------------------------------------------------------------

    if family == "OFFICIAL_LIST":

        for raw in lines:

            line = raw.strip()

            if OFFICIAL_TITLE.match(line):
                return "OFFICIAL_LIST"

        # If the URL strongly identifies the document but the
        # extracted title is slightly different, still treat it
        # as Official List.
        return "OFFICIAL_LIST"

    # ------------------------------------------------------------------
    # Daily Summary
    # ------------------------------------------------------------------

    if family == "DAILY_SUMMARY":

        for raw in lines:

            line = raw.strip()

            if OLD_ASSET_HEADER.match(line):
                return "SUMMARY_OLD"

            if MODERN_ASSET_HEADER.match(line):
                return "SUMMARY_MODERN"

        return None

    # ------------------------------------------------------------------
    # Fallback if URL wasn't available
    # ------------------------------------------------------------------

    for raw in lines:

        line = raw.strip()

        if OFFICIAL_TITLE.match(line):
            return "OFFICIAL_LIST"

        if OLD_ASSET_HEADER.match(line):
            return "SUMMARY_OLD"

        if MODERN_ASSET_HEADER.match(line):
            return "SUMMARY_MODERN"

    return None


# ============================================================================
# PARSE DATE
# ============================================================================

def extract_report_date(lines):
    """
    Extract the report date from the PDF.
    """

    for raw in lines:

        line = raw.strip()

        match = DATE_LINE.search(line)

        if match:

            return normalize_date(
                match.group("date")
            )

    return None


# ============================================================================
# PARSE OLD DAILY SUMMARY
# ============================================================================

def parse_summary_old(lines, source_url=None):
    """
    Parse the older NGX Daily Summary format.

    Example:

        Daily Summary (Equities)
        Activity Summary on Board EQTY

        AGRICULTURE

        Crop Production
        Symbol No. of Deals Current Price Quantity Traded Value Traded

        OKOMU OIL PALM PLC. OKOMUOIL 7 25.35 22,593 548,192.33
    """

    rows = []

    report_date = extract_report_date(lines)

    asset_class = None
    board = None
    sector = None
    subsector = None

    for index, raw in enumerate(lines):

        line = raw.strip()

        if is_noise(line):
            continue

        # ------------------------------------------------------------
        # Asset class
        # ------------------------------------------------------------

        match = OLD_ASSET_HEADER.match(line)

        if match:

            asset_class = match.group("asset")

            sector = None
            subsector = None

            continue

        # ------------------------------------------------------------
        # Board
        # ------------------------------------------------------------

        if line.startswith("Activity Summary on Board"):

            parts = line.split()

            if parts:

                board = parts[-1]

            continue

        # ------------------------------------------------------------
        # Subsector
        # ------------------------------------------------------------

        match = OLD_SUBSECTOR_HEADER.match(line)

        if match:

            subsector = match.group(
                "subsector"
            ).strip()

            continue

        # ------------------------------------------------------------
        # Data row
        # ------------------------------------------------------------

        match = OLD_DATA_ROW.match(line)

        if match:

            rows.append({

                "source_url": source_url,

                "format": "SUMMARY_OLD",

                "date": report_date,

                "board": board,

                "asset_class": asset_class,

                "sector": sector,

                "subsector": subsector,

                "company": (
                    match.group("company")
                    .strip()
                ),

                "symbol": match.group("symbol"),

                "deals": (
                    match.group("deals")
                    .replace(",", "")
                ),

                "price": (
                    match.group("price")
                    .replace(",", "")
                ),

                "quantity": (
                    match.group("qty")
                    .replace(",", "")
                ),

                "value_traded": (
                    match.group("value")
                    .replace(",", "")
                ),
            })

            continue

        # ------------------------------------------------------------
        # Sector
        # ------------------------------------------------------------

        if looks_like_sector(line):

            sector = line

    return pd.DataFrame(rows)


# ============================================================================
# PARSE MODERN DAILY SUMMARY
# ============================================================================

def parse_summary_modern(lines, source_url=None):
    """
    Parse the modern NGX Daily Summary / Price List format.

    Example:

        Price List (Equities)
        PRICES FOR MAIN BOARD SECURITIES

        FINANCIAL SERVICES

        S/N BANKING MARKET CAP(Nm) PRICE %CHANGE TRADES VOLUME

        51 STERLING BANK PLC. 57,292.93 1.99 - 10 27,348
    """

    rows = []

    report_date = extract_report_date(lines)

    asset_class = None
    board = None
    sector = None
    subsector = None

    for raw in lines:

        line = raw.strip()

        if is_noise(line):
            continue

        # ------------------------------------------------------------
        # Asset class
        # ------------------------------------------------------------

        match = MODERN_ASSET_HEADER.match(line)

        if match:

            asset_class = match.group(
                "asset"
            )

            sector = None
            subsector = None

            continue

        # ------------------------------------------------------------
        # Board
        # ------------------------------------------------------------

        match = BOARD_HEADER.match(line)

        if match:

            board = match.group("board")

            continue

        # ------------------------------------------------------------
        # Subsector
        # ------------------------------------------------------------

        match = MODERN_SUBSECTOR_HEADER.match(line)

        if match:

            subsector = (
                match.group("subsector")
                .strip()
            )

            # Generic company header means
            # there isn't a subsector.
            if subsector.upper() == "COMPANY":
                subsector = None

            continue

        # ------------------------------------------------------------
        # Data row
        # ------------------------------------------------------------

        match = MODERN_DATA_ROW.match(line)

        if match:

            pct_change = match.group(
                "pctchange"
            )

            if pct_change == "-":
                pct_change = None

            rows.append({

                "source_url": source_url,

                "format": "SUMMARY_MODERN",

                "date": report_date,

                "board": board,

                "asset_class": asset_class,

                "sector": sector,

                "subsector": subsector,

                "company": (
                    match.group("company")
                    .strip()
                ),

                "sn": match.group("sn"),

                "market_cap_nm": (
                    match.group("mktcap")
                    .replace(",", "")
                ),

                "price": (
                    match.group("price")
                    .replace(",", "")
                ),

                "pct_change": pct_change,

                "trades": (
                    match.group("trades")
                    .replace(",", "")
                ),

                "volume": (
                    match.group("volume")
                    .replace(",", "")
                ),
            })

            continue

        # ------------------------------------------------------------
        # Sector
        # ------------------------------------------------------------

        if looks_like_sector(line):

            sector = line

    return pd.DataFrame(rows)


# ============================================================================
# OFFICIAL LIST HELPERS
# ============================================================================

def is_probable_official_data_start(line):
    """
    Determine whether a line begins the numeric portion of
    an Official List row.

    Example:

        0.50 55.00 55.85 30/12/19 179 ...

    """

    return bool(
        re.match(
            rf"^{NUM}\s+",
            line
        )
    )


def collect_official_rows(lines):
    """
    Convert the PDF's line-oriented extraction into logical
    Official List rows.

    The Official List frequently wraps company names:

        CAVERTON CAVERTON
        OFFSHORE
        SUPPORT GRP PLC
        0.50 2.67 2.65 ...

    This function joins those pieces together.
    """

    logical_rows = []

    current = None

    for raw in lines:

        line = raw.strip()

        if is_noise(line):
            continue

        # ------------------------------------------------------------
        # Header lines should terminate a pending row.
        # ------------------------------------------------------------

        if line == "Symbol Security Name":

            if current:
                logical_rows.append(
                    " ".join(current)
                )
                current = None

            continue

        if line.startswith(
            "Public Quotation Price"
        ):

            continue

        if line.startswith(
            "Daily Official List"
        ):

            if current:
                logical_rows.append(
                    " ".join(current)
                )
                current = None

            continue

        if line.startswith(
            "Published by"
        ):

            if current:
                logical_rows.append(
                    " ".join(current)
                )
                current = None

            continue

        if line.startswith(
            "EQTY -"
        ):

            if current:
                logical_rows.append(
                    " ".join(current)
                )
                current = None

            continue

        # ------------------------------------------------------------
        # Detect a new potential symbol row.
        # ------------------------------------------------------------

        symbol_match = OFFICIAL_SYMBOL_START.match(
            line
        )

        if symbol_match:

            symbol = symbol_match.group(
                "symbol"
            )

            rest = symbol_match.group(
                "rest"
            )

            # We only consider it a row if either:
            #
            # 1. The same line already contains numeric data, OR
            # 2. It looks like a symbol + company name and can
            #    subsequently be followed by numeric data.

            if current:

                logical_rows.append(
                    " ".join(current)
                )

            current = [
                symbol,
                rest
            ]

            continue

        # ------------------------------------------------------------
        # Continuation of current company name / data.
        # ------------------------------------------------------------

        if current is not None:

            current.append(line)

            # Once a numeric line is encountered, we keep
            # accumulating until the next symbol/header.
            continue

    if current:

        logical_rows.append(
            " ".join(current)
        )

    return logical_rows


def parse_official_logical_row(
    logical_row,
    source_url,
    report_date,
    board,
    sector,
    subsector,
):
    """
    Parse one logical Official List row.

    The Official List contains many optional/missing fields,
    so this parser is intentionally more tolerant than the
    Daily Summary parsers.
    """

    logical_row = re.sub(
        r"\s+",
        " ",
        logical_row.strip()
    )

    # ------------------------------------------------------------
    # Symbol
    # ------------------------------------------------------------

    symbol_match = re.match(
        r"^(?P<symbol>[A-Z0-9][A-Z0-9&.\-]{1,20})\s+"
        r"(?P<rest>.+)$",
        logical_row
    )

    if not symbol_match:
        return None

    symbol = symbol_match.group(
        "symbol"
    )

    rest = symbol_match.group(
        "rest"
    )

    # ------------------------------------------------------------
    # Locate the first public quotation price.
    #
    # This marks the beginning of the numeric part.
    # ------------------------------------------------------------

    numeric_match = re.search(
        rf"\s(?P<public_price>{NUM})(?:\s|$)",
        rest
    )

    if not numeric_match:
        return None

    company = rest[
        :numeric_match.start()
    ].strip()

    numeric_part = rest[
        numeric_match.start(): 
    ].strip()

    if not company:
        return None

    # ------------------------------------------------------------
    # Tokenize numeric part.
    #
    # We intentionally preserve tokens because PDF extraction
    # sometimes merges adjacent values.
    # ------------------------------------------------------------

    tokens = numeric_part.split()

    if not tokens:
        return None

    public_price = tokens[0]

    remaining = tokens[1:]

    # ------------------------------------------------------------
    # Helper for consuming a token.
    # ------------------------------------------------------------

    def pop_token(default=None):

        if remaining:
            return remaining.pop(0)

        return default

    # ------------------------------------------------------------
    # Official Open
    # ------------------------------------------------------------

    official_open = pop_token()

    # ------------------------------------------------------------
    # Official Close
    #
    # Some PDFs have an intervening +/- marker:
    #
    #     3.68 + 3.68
    #
    # or:
    #
    #     0.62 + 0.61
    #
    # Skip +/-.
    # ------------------------------------------------------------

    if remaining and remaining[0] in {
        "+",
        "-",
    }:

        change_marker = pop_token()

    else:

        change_marker = None

    official_close = pop_token()

    # ------------------------------------------------------------
    # Ex-business date
    # ------------------------------------------------------------

    ex_business_date = None

    if remaining:

        candidate = remaining[0]

        if OFFICIAL_DATE.fullmatch(candidate):

            ex_business_date = pop_token()

    # ------------------------------------------------------------
    # Quantity
    # ------------------------------------------------------------

    quantity = pop_token()

    # ------------------------------------------------------------
    # High / Low
    # ------------------------------------------------------------

    high = pop_token()

    low = pop_token()

    # ------------------------------------------------------------
    # Remaining dates / dividend / EPS / PE
    #
    # The exact presence of these fields varies.
    # Preserve them rather than making the parser fail.
    # ------------------------------------------------------------

    remaining_dates = []

    remaining_values = []

    for token in remaining:

        if OFFICIAL_DATE.fullmatch(token):

            remaining_dates.append(token)

        else:

            remaining_values.append(token)

    last_ex_div_date = (
        remaining_dates[0]
        if len(remaining_dates) > 0
        else None
    )

    last_ex_sc_date = (
        remaining_dates[1]
        if len(remaining_dates) > 1
        else None
    )

    dividend_date = (
        remaining_dates[2]
        if len(remaining_dates) > 2
        else None
    )

    numeric_tail = remaining_values

    eps = (
        numeric_tail[-2]
        if len(numeric_tail) >= 2
        else None
    )

    pe = (
        numeric_tail[-1]
        if len(numeric_tail) >= 1
        else None
    )

    return {

        "source_url": source_url,

        "format": "OFFICIAL_LIST",

        "date": report_date,

        "board": board,

        "sector": sector,

        "subsector": subsector,

        "symbol": symbol,

        "company": company,

        "public_quotation_price": public_price,

        "official_open": official_open,

        "official_close": official_close,

        "change_marker": change_marker,

        "ex_business_date": ex_business_date,

        "quantity": quantity,

        "high": high,

        "low": low,

        "last_ex_div_date": last_ex_div_date,

        "last_ex_sc_date": last_ex_sc_date,

        "dividend_date": dividend_date,

        "eps": eps,

        "pe": pe,
    }


# ============================================================================
# PARSE OFFICIAL LIST
# ============================================================================

def parse_official_list(lines, source_url=None):
    """
    Parse Daily Official List - Equities.

    The PDF has:

        EQTY - Main Board
        SECTOR
        SUBSECTOR
        Symbol Security Name
        ...

    Company names may wrap over multiple lines.
    """

    report_date = extract_report_date(lines)

    rows = []

    board = None
    sector = None
    subsector = None

    logical_rows = collect_official_rows(lines)

    for logical_row in logical_rows:

        line = logical_row.strip()

        if not line:
            continue

        # ------------------------------------------------------------
        # Board
        # ------------------------------------------------------------

        if line.startswith("EQTY -"):

            board = line

            continue

        # ------------------------------------------------------------
        # Header / title
        # ------------------------------------------------------------

        if line.startswith(
            "Daily Official List"
        ):
            continue

        if line.startswith(
            "Symbol Security Name"
        ):
            continue

        # ------------------------------------------------------------
        # Detect subsector from known Official List header
        #
        # A subsector is normally followed by:
        #
        #   Symbol Security Name
        # ------------------------------------------------------------

        # If this isn't a data row, it may be a sector/subsector.
        #
        # We identify data rows by requiring the first token to
        # resemble a symbol and the remainder to eventually contain
        # numeric values.

        symbol_candidate = re.match(
            r"^([A-Z0-9][A-Z0-9&.\-]{1,20})\s+",
            line
        )

        numeric_exists = bool(
            re.search(
                rf"\s{NUM}\s",
                line
            )
        )

        if (
            symbol_candidate
            and numeric_exists
        ):

            parsed = parse_official_logical_row(
                logical_row=line,
                source_url=source_url,
                report_date=report_date,
                board=board,
                sector=sector,
                subsector=subsector,
            )

            if parsed:

                rows.append(parsed)

            continue

        # ------------------------------------------------------------
        # Sector
        # ------------------------------------------------------------

        if looks_like_sector(line):

            sector = line

            subsector = None

            continue

        # ------------------------------------------------------------
        # Otherwise it is probably a subsector.
        #
        # Do not allow obvious headers.
        # ------------------------------------------------------------

        if (
            len(line) <= 100
            and not line.startswith(
                "Public Quotation"
            )
            and line not in {
                "Symbol Security Name",
                "Date",
                "Paid InterimFinal",
            }
        ):

            # Only update subsector if it looks like a
            # conventional title rather than a footer.
            if re.search(
                r"[A-Za-z]",
                line
            ):

                subsector = line

    return pd.DataFrame(rows)


# ============================================================================
# MASTER PARSER
# ============================================================================

def parse(lines, source_url=None):
    """
    Automatically detect and parse one NGX PDF.
    """

    fmt = detect_format(
        lines,
        url=source_url
    )

    if fmt is None:

        raise ValueError(
            "Couldn't identify a known NGX layout."
        )

    if fmt == "OFFICIAL_LIST":

        return parse_official_list(
            lines,
            source_url=source_url
        )

    if fmt == "SUMMARY_OLD":

        return parse_summary_old(
            lines,
            source_url=source_url
        )

    if fmt == "SUMMARY_MODERN":

        return parse_summary_modern(
            lines,
            source_url=source_url
        )

    raise ValueError(
        f"Unknown NGX format: {fmt}"
    )


# ============================================================================
# PROCESS ONE URL
# ============================================================================

def process_url(url):
    """
    Download and parse one NGX PDF.

    Returns:
        DataFrame
    """

    try:

        print(
            f"   URL family: "
            f"{identify_document_family(url)}"
        )

        lines = load_pdf_lines(
            url=url
        )

        fmt = detect_format(
            lines,
            url=url
        )

        print(
            f"   Detected format: {fmt}"
        )

        if fmt is None:

            raise ValueError(
                "Could not detect NGX PDF format."
            )

        df = parse(
            lines,
            source_url=url
        )

        if df.empty:

            print(
                "   WARNING: No rows extracted."
            )

            return pd.DataFrame()

        print(
            f"   SUCCESS: {len(df):,} rows | "
            f"Date: {df['date'].iloc[0]} | "
            f"Format: {fmt}"
        )

        return df

    except Exception as e:

        print(
            f"   ERROR: "
            f"{type(e).__name__}: {e}"
        )

        return pd.DataFrame()


# ============================================================================
# PROCESS CSV
# ============================================================================

def process_csv(
    csv_path,
    output_path,
    delay=1
):
    """
    Read URLs from CSV and process every PDF.
    """

    # ------------------------------------------------------------------
    # Read CSV
    # ------------------------------------------------------------------

    try:

        urls_df = pd.read_csv(
            csv_path
        )

    except Exception as e:

        print(
            f"Could not read CSV: {e}"
        )

        sys.exit(1)

    # ------------------------------------------------------------------
    # Check URL column
    # ------------------------------------------------------------------

    if "url" not in urls_df.columns:

        print(
            "ERROR: Input CSV must contain "
            "a column named 'url'."
        )

        print(
            "Available columns:",
            ", ".join(
                urls_df.columns
            )
        )

        sys.exit(1)

    # ------------------------------------------------------------------
    # Clean URLs
    # ------------------------------------------------------------------

    urls = (
        urls_df["url"]
        .dropna()
        .astype(str)
        .str.strip()
    )

    urls = urls[
        urls != ""
    ]

    print(
        f"Found {len(urls)} URLs "
        f"in {csv_path}"
    )

    print("=" * 80)

    # ------------------------------------------------------------------
    # Process every URL
    # ------------------------------------------------------------------

    all_data = []

    failed_urls = []

    for i, url in enumerate(
        urls,
        start=1
    ):

        print(
            f"\n[{i}/{len(urls)}]"
        )

        print(url)

        df = process_url(
            url
        )

        if not df.empty:

            all_data.append(
                df
            )

        else:

            failed_urls.append(
                url
            )

        # --------------------------------------------------------------
        # Delay between downloads
        # --------------------------------------------------------------

        if (
            delay > 0
            and i < len(urls)
        ):

            time.sleep(
                delay
            )

    # ------------------------------------------------------------------
    # Combine all data
    # ------------------------------------------------------------------

    if all_data:

        final_df = pd.concat(
            all_data,
            ignore_index=True,
            sort=False
        )

    else:

        final_df = pd.DataFrame()

    # ------------------------------------------------------------------
    # Save successful data
    # ------------------------------------------------------------------

    if not final_df.empty:

        final_df.to_csv(
            output_path,
            index=False
        )

        print(
            "\n" + "=" * 80
        )

        print(
            "Finished."
        )

        print(
            f"Extracted rows: "
            f"{len(final_df):,}"
        )

        print(
            f"Successful PDFs: "
            f"{len(urls) - len(failed_urls):,}"
        )

        print(
            f"Failed PDFs: "
            f"{len(failed_urls):,}"
        )

        print(
            f"Output: {output_path}"
        )

    else:

        print(
            "\nNo data was extracted."
        )

    # ------------------------------------------------------------------
    # Save failed URLs
    # ------------------------------------------------------------------

    if failed_urls:

        failed_path = (
            "/failed/failed_urls.csv"
        )

        pd.DataFrame({
            "url": failed_urls
        }).to_csv(
            failed_path,
            index=False
        )

        print(
            f"\nFailed URLs saved to: "
            f"{failed_path}"
        )


# ============================================================================
# MAIN
# ============================================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Extract structured data from "
            "NGX Daily Summary and Daily "
            "Official List PDFs."
        )
    )

    parser.add_argument(
        "--csv",
        required=True,
        help=(
            "CSV containing a column "
            "named 'url'"
        )
    )

    parser.add_argument(
        "--out",
        default="parsed_data.csv",
        help=(
            "Output CSV filename "
            "(default: parsed_data.csv)"
        )
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=1,
        help=(
            "Delay between downloads "
            "in seconds (default: 1)"
        )
    )

    args = parser.parse_args()

    process_csv(
        csv_path=args.csv,
        output_path=args.out,
        delay=args.delay
    )


if __name__ == "__main__":
    main()