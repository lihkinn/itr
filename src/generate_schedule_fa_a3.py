#!/usr/bin/env python3
"""
Generate Schedule FA A3 tax report from RSU details.
"""

import csv
import os
import re
from datetime import datetime
from collections import defaultdict
import yfinance as yf
import PyPDF2


def parse_date(date_str):
    """Parse date string in format 'Mon-DD-YYYY'"""
    return datetime.strptime(date_str, "%b-%d-%Y")


def _debug_output_path(output_file):
    """Derive the debug file path by inserting '_debug' before the extension."""
    base, ext = os.path.splitext(output_file)
    return f"{base}_debug{ext or '.csv'}"


def get_stock_prices(year, ticker="AMZN"):
    """Fetch stock prices for the given calendar year from Yahoo Finance.

    yfinance's `end` parameter is EXCLUSIVE, so to include 31 Dec we pass
    1 Jan of the following year as the end bound.
    """
    start_date = f"{year}-01-01"
    end_date = f"{year + 1}-01-01"
    stock = yf.Ticker(ticker)
    hist = stock.history(start=start_date, end=end_date)
    return hist


def get_sbi_tt_rate(date, pdf_dir="../sbi-fx-ratekeeper/pdf_files", max_days_search=7):
    """Extract SBI TT Buying Rate for USD from PDF file for given date or nearest available date"""
    from datetime import timedelta
    
    original_date_str = date.strftime("%Y-%m-%d")
    
    # Try the exact date first
    for days_offset in range(max_days_search + 1):
        # Try going backwards first (prefer earlier dates)
        for direction in [-1, 1]:
            if days_offset == 0 and direction == 1:
                continue  # Skip duplicate check for day 0
            
            check_date = date + timedelta(days=days_offset * direction)
            year = check_date.year
            month = check_date.month
            date_str = check_date.strftime("%Y-%m-%d")
            pdf_path = os.path.join(pdf_dir, str(year), str(month), f"{date_str}.pdf")

            if os.path.exists(pdf_path):
                try:
                    with open(pdf_path, "rb") as f:
                        reader = PyPDF2.PdfReader(f)
                        text = ""
                        for page in reader.pages:
                            text += page.extract_text()

                        # Look for USD TT Buying Rate
                        # Pattern: USD followed by rate
                        match = re.search(r"USD.*?(\d+\.\d+)", text)
                        if match:
                            rate = float(match.group(1))
                            if date_str != original_date_str:
                                print(f"SBI TT Rate for {original_date_str}: Using nearest date {date_str} = {rate}")
                            else:
                                print(f"SBI TT Rate for {date_str}: {rate}")
                            return rate
                except Exception as e:
                    print(f"Error reading PDF for {date_str}: {e}")
                    continue

    print(f"Warning: No PDF found within {max_days_search} days of {original_date_str}")
    return None


def calculate_peak_and_closing(quantity, year, stock_prices, sbi_rates_cache, pdf_dir):
    """Calculate peak value and closing balance for given quantity of shares"""
    # Find peak stock price date in the given year
    peak_date = stock_prices["Close"].idxmax()
    peak_price = stock_prices.loc[peak_date, "Close"]

    # Get closing price (last trading day of the year)
    closing_date = stock_prices.index[-1]
    closing_price = stock_prices.loc[closing_date, "Close"]

    # Get SBI TT rates
    peak_date_dt = peak_date.to_pydatetime().date()
    closing_date_dt = closing_date.to_pydatetime().date()

    if peak_date_dt not in sbi_rates_cache:
        sbi_rates_cache[peak_date_dt] = get_sbi_tt_rate(
            datetime.combine(peak_date_dt, datetime.min.time()), pdf_dir
        )

    if closing_date_dt not in sbi_rates_cache:
        sbi_rates_cache[closing_date_dt] = get_sbi_tt_rate(
            datetime.combine(closing_date_dt, datetime.min.time()), pdf_dir
        )

    peak_sbi_rate = sbi_rates_cache[peak_date_dt]
    closing_sbi_rate = sbi_rates_cache[closing_date_dt]

    # Calculate values in INR
    peak_value = (
        quantity * peak_price * peak_sbi_rate if peak_sbi_rate else None
    )
    closing_balance = (
        quantity * closing_price * closing_sbi_rate
        if closing_sbi_rate
        else None
    )

    return (
        peak_value,
        closing_balance,
        peak_date_dt,
        float(peak_price),
        closing_date_dt,
        float(closing_price),
    )


def generate_schedule_fa_a3(input_file, output_file, pdf_dir, reporting_year, ticker="AMZN"):
    """Generate Schedule FA A3 report from RSU details.

    Schedule FA's reporting period is the calendar year (Jan-Dec) that ends
    during the relevant financial year (e.g. calendar year 2024 for AY 2025-26).
    Peak value and closing balance for EVERY lot held during the period are
    measured over this single reporting calendar year -- not the lot's own
    acquisition year. Only the initial value uses the lot's vest-date rate.
    """

    # Read RSU details
    with open(input_file, "r") as f:
        reader = csv.DictReader(f)
        rsu_data = list(reader)

    # Fetch stock prices once, for the reporting calendar year. This same
    # series is used to derive peak and closing values for all lots.
    print(f"Fetching {ticker} stock prices for reporting year {reporting_year}...")
    reporting_year_prices = get_stock_prices(reporting_year, ticker)
    if reporting_year_prices.empty:
        raise ValueError(
            f"No {ticker} stock price data returned for {reporting_year}. "
            "Check the ticker symbol and that the reporting year is not in the future."
        )

    print(
        "NOTE: Peak value is determined by the highest USD closing stock price of "
        "the year; the SBI exchange rate for that date is then applied. The peak "
        "date is NOT chosen by maximizing the INR value (price x rate), so in a "
        "year with large rupee movement the true INR peak could fall on a "
        "different date."
    )

    # Console summary of the stock prices driving peak/closing (same per share
    # for every lot in this reporting year).
    _peak_date = reporting_year_prices["Close"].idxmax().date()
    _peak_price = float(reporting_year_prices["Close"].max())
    _closing_date = reporting_year_prices.index[-1].date()
    _closing_price = float(reporting_year_prices["Close"].iloc[-1])
    print(
        f"{ticker} {reporting_year} peak close    : {_peak_date}  USD {_peak_price:.2f}"
    )
    print(
        f"{ticker} {reporting_year} closing (last trading day): "
        f"{_closing_date}  USD {_closing_price:.2f}"
    )

    # Cache for SBI rates
    sbi_rates_cache = {}

    # Aggregate data by acquisition date
    aggregated = defaultdict(
        lambda: {
            "initial_value_usd": 0,
            "quantity": 0,
            "date_acquired": None,
        }
    )

    for row in rsu_data:
        date_key = row["Date Acquired"] # Date of RSU vest
        cost_usd = float(row["Cost"]) # Total Cost of RSUs vested
        quantity = float(row["Quantity"]) # RSU quantities

        data = aggregated[date_key]

        if data["date_acquired"] is None:
            data["date_acquired"] = date_key

        data["initial_value_usd"] += cost_usd
        data["quantity"] += quantity

    # Column layout. TEMPLATE_FIELDS must match the official ITR Schedule FA
    # CSV template exactly (order + names). DEBUG_FIELDS are extra verification
    # columns we append only to the debug file.
    TEMPLATE_FIELDS = [
        "Country/Region name",
        "Country Name and Code",
        "Name of entity",
        "Address of entity",
        "ZIP Code",
        "Nature of entity",
        "Date of acquiring the interest",
        "Initial value of the investment",
        "Peak value of investment during the Period",
        "Closing balance",
        "Total gross amount paid/credited with respect to the holding during the period",
        "Total gross proceeds from sale or redemption of investment during the period",
    ]
    DEBUG_FIELDS = [
        "Peak date",
        "Peak price (USD)",
        "Closing date",
        "Closing price (USD)",
    ]

    # Build one dict per acquisition-date lot.
    rows = []
    for date_key in sorted(aggregated.keys(), key=parse_date):
        data = aggregated[date_key]

        # Get SBI TT rate for acquisition date
        acquisition_date = parse_date(data["date_acquired"])
        acquisition_date_key = acquisition_date.date()

        # A lot can only be held during the reporting period if it was
        # acquired on or before 31 Dec of the reporting year.
        if acquisition_date.year > reporting_year:
            print(
                f"Skipping lot acquired {data['date_acquired']}: vested after "
                f"reporting year {reporting_year}, so not held during the period."
            )
            continue

        if acquisition_date_key not in sbi_rates_cache:
            sbi_rates_cache[acquisition_date_key] = get_sbi_tt_rate(
                acquisition_date, pdf_dir
            )

        acquisition_sbi_rate = sbi_rates_cache[acquisition_date_key]

        # Calculate initial value in INR
        initial_value_inr = (
            data["initial_value_usd"] * acquisition_sbi_rate
            if acquisition_sbi_rate
            else None
        )

        # Calculate peak and closing values using the REPORTING year's
        # price series -- identical reporting period for every lot.
        (
            peak_value,
            closing_balance,
            peak_date_dt,
            peak_price_usd,
            closing_date_dt,
            closing_price_usd,
        ) = calculate_peak_and_closing(
            data["quantity"], reporting_year, reporting_year_prices, sbi_rates_cache, pdf_dir
        )

        formatted_date = parse_date(data["date_acquired"]).strftime("%Y-%m-%d")

        rows.append(
            {
                "Country/Region name": "United States of America",
                "Country Name and Code": "2",
                "Name of entity": "Amazon.com Inc",
                "Address of entity": "410 Terry Ave N Seattle WA 98109 United States",
                "ZIP Code": "98109",
                "Nature of entity": "Company",
                "Date of acquiring the interest": formatted_date,
                "Initial value of the investment": (
                    str(round(initial_value_inr)) if initial_value_inr else "N/A"
                ),
                "Peak value of investment during the Period": (
                    str(round(peak_value)) if peak_value else "N/A"
                ),
                "Closing balance": (
                    str(round(closing_balance)) if closing_balance else "N/A"
                ),
                "Total gross amount paid/credited with respect to the holding during the period": "0",
                "Total gross proceeds from sale or redemption of investment during the period": "0",
                "Peak date": peak_date_dt.strftime("%Y-%m-%d"),
                "Peak price (USD)": f"{peak_price_usd:.2f}",
                "Closing date": closing_date_dt.strftime("%Y-%m-%d"),
                "Closing price (USD)": f"{closing_price_usd:.2f}",
            }
        )

    # --- Write the ITR-compliant main output ---
    # Exactly 12 columns, plain (unquoted) comma-separated values. The ITR
    # parser does not accept quoted fields, and our values never contain
    # commas (amounts are comma-free integers). Any stray comma is stripped
    # defensively so it can never break the column layout.
    def _fmt_line(values):
        cells = [str(v).replace(",", "") for v in values]
        return ",".join(cells)

    lines = [_fmt_line(TEMPLATE_FIELDS)]
    for row in rows:
        lines.append(_fmt_line([row[field] for field in TEMPLATE_FIELDS]))
    with open(output_file, "w", newline="") as f:
        f.write("\r\n".join(lines))
    print(f"Wrote ITR-ready output ({len(rows)} row(s)) to: {output_file}")

    # --- Write the debug output (template columns + verification columns) ---
    debug_file = _debug_output_path(output_file)
    with open(debug_file, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=TEMPLATE_FIELDS + DEBUG_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    print(f"Wrote debug output (with verification columns) to: {debug_file}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate Schedule FA A3 tax report from RSU details")
    parser.add_argument("--input", "-i", required=True, help="Input RSU details CSV file")
    parser.add_argument("--output", "-o", required=True, help="Output Schedule FA A3 CSV file")
    parser.add_argument("--sbi-pdf-dir", "-s", required=True, help="SBI exchange rate PDF files directory")
    parser.add_argument(
        "--reporting-year", "-y", type=int, required=True,
        help="Schedule FA reporting calendar year (Jan-Dec), e.g. 2024 for AY 2025-26. "
             "Peak and closing values for all lots are computed over this year.",
    )
    parser.add_argument("--ticker", "-t", default="AMZN", help="Stock ticker symbol (default: AMZN)")

    args = parser.parse_args()

    generate_schedule_fa_a3(args.input, args.output, args.sbi_pdf_dir, args.reporting_year, args.ticker)
    print("Schedule FA A3 report generated successfully!")
