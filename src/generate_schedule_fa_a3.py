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


def get_stock_prices(year, ticker="AMZN"):
    """Fetch AMZN stock prices for given year from Yahoo Finance"""
    start_date = f"{year}-01-01"
    end_date = f"{year}-12-31"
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

    return peak_value, closing_balance


def generate_schedule_fa_a3(input_file, output_file, pdf_dir, ticker="AMZN"):
    """Generate Schedule FA A3 report from RSU details"""

    # Read RSU details first to determine years
    with open(input_file, "r") as f:
        reader = csv.DictReader(f)
        rsu_data = list(reader)
    
    # Determine unique years from acquisition dates
    years = set()
    for row in rsu_data:
        acquisition_date = parse_date(row["Date Acquired"])
        years.add(acquisition_date.year)
    
    # Fetch stock prices for all relevant years
    stock_prices_by_year = {}
    for year in years:
        print(f"Fetching {ticker} stock prices for {year}...")
        stock_prices_by_year[year] = get_stock_prices(year, ticker)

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

    # Write Schedule FA A3
    with open(output_file, "w", newline="") as f:
        fieldnames = [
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

        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        # Write rows for each acquisition date
        for date_key in sorted(aggregated.keys(), key=parse_date):
            data = aggregated[date_key]

            # Get SBI TT rate for acquisition date
            acquisition_date = parse_date(data["date_acquired"])
            acquisition_date_key = acquisition_date.date()
            acquisition_year = acquisition_date.year
            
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

            # Calculate peak and closing values using the appropriate year's stock prices
            stock_prices = stock_prices_by_year[acquisition_year]
            peak_value, closing_balance = calculate_peak_and_closing(
                data["quantity"], acquisition_year, stock_prices, sbi_rates_cache, pdf_dir
            )

            # Convert date to YYYY-MM-DD format
            formatted_date = parse_date(data["date_acquired"]).strftime("%Y-%m-%d")
            
            writer.writerow(
                {
                    "Country/Region name": "United States of America",
                    "Country Name and Code": "USA",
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
                    "Total gross amount paid/credited with respect to the holding during the period": (
                        str(round(initial_value_inr)) if initial_value_inr else "N/A"
                    ),
                    "Total gross proceeds from sale or redemption of investment during the period": "0",
                }
            )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate Schedule FA A3 tax report from RSU details")
    parser.add_argument("--input", "-i", required=True, help="Input RSU details CSV file")
    parser.add_argument("--output", "-o", required=True, help="Output Schedule FA A3 CSV file")
    parser.add_argument("--sbi-pdf-dir", "-s", required=True, help="SBI exchange rate PDF files directory")
    parser.add_argument("--ticker", "-t", default="AMZN", help="Stock ticker symbol (default: AMZN)")

    args = parser.parse_args()

    generate_schedule_fa_a3(args.input, args.output, args.sbi_pdf_dir, args.ticker)
    print("Schedule FA A3 report generated successfully!")
