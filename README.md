# ITR Helper

## ITR Schedule FA A3 Generator

Generates the Indian tax **Schedule FA (Table A3)** report for Amazon RSU
holdings, converting USD values to INR using SBI TT buying rates.

### Overview

This tool processes Amazon RSU vest data and creates a Schedule FA A3 report showing, per vest lot:
- Initial investment value at acquisition (USD cost × SBI rate on the vest date)
- Peak value during the reporting calendar year
- Closing balance at the year-end (last trading day)
- All amounts converted to INR using SBI TT buying rates

It produces **two files**:
1. An **ITR-ready CSV** matching the official Schedule FA template exactly, for direct import.
2. A **debug CSV** (`<output>_debug.csv`) with additional verification columns so you can check the numbers before filing.

### Prerequisites

#### 1. Clone the SBI rate repository
```bash
git clone https://github.com/sahilgupta/sbi-fx-ratekeeper.git
```

#### 2. Install dependencies

Option A — pipenv (per the included `Pipfile`, expects Python 3.13):
```bash
pipenv install
```

Option B — plain venv + pip (works on any recent Python 3):
```bash
python3 -m venv .venv
./.venv/bin/pip install yfinance pypdf2
```

### Data input requirements

#### RSU details CSV (`data/rsu_details.csv`)
Required columns:
- `Date Acquired`: RSU vest date in format `Mon-DD-YYYY` (e.g. `Jan-15-2024`)
- `Cost`: Total USD cost of the shares you **kept**, i.e. after "sell for taxes" (float)
- `Quantity`: Number of shares **kept** (net of sell-to-cover) (float)

Rows sharing the same `Date Acquired` are aggregated automatically.

Example:
```csv
Date Acquired,Cost,Quantity
Jan-15-2024,15000.50,25.5
Mar-20-2024,12500.00,20.0
```

Include **every lot you held at any point during the reporting calendar year** —
including lots vested in earlier years. Lots vested *after* the reporting year
are skipped automatically (you could not have held them during the period).

### Usage

```bash
python3 src/generate_schedule_fa_a3.py --help

python3 src/generate_schedule_fa_a3.py \
  --input data/rsu_details.csv \
  --output data/schedule_fa_a3_output.csv \
  --sbi-pdf-dir ~/sbi-fx-ratekeeper/pdf_files \
  --reporting-year 2024
```

(Prefix with `pipenv run` or use `./.venv/bin/python3` depending on how you
installed dependencies.)

#### Arguments
| Argument | Required | Description |
|---|---|---|
| `--input` / `-i` | yes | Input RSU details CSV |
| `--output` / `-o` | yes | ITR-ready output CSV path (debug file is derived from this) |
| `--sbi-pdf-dir` / `-s` | yes | Path to `sbi-fx-ratekeeper/pdf_files` |
| `--reporting-year` / `-y` | yes | Reporting **calendar year** (Jan–Dec), e.g. `2024` for AY 2025‑26 |
| `--ticker` / `-t` | no | Stock ticker (default `AMZN`) |

#### The reporting year (important)
Schedule FA's reporting period is the **calendar year (Jan–Dec) that ends
during the relevant financial year** — e.g. for **AY 2025‑26** the period is
**1 Jan–31 Dec 2024**, so use `--reporting-year 2024`. Peak value and closing
balance for **every** lot are computed over this single year. Only the initial
value uses each lot's own vest-date exchange rate.

### Output

Two files are written:
- `data/schedule_fa_a3_output.csv` — **import this into the ITR utility**. It has exactly the 12 Schedule FA columns, unquoted, comma-separated, matching the official template (country code for the USA is `2`).
- `data/schedule_fa_a3_output_debug.csv` — the same 12 columns **plus** `Peak date`, `Peak price (USD)`, `Closing date`, `Closing price (USD)` for verification. Do **not** import this one.

The console also prints the reporting year's peak and closing stock prices for a quick sanity check.

### How values are computed
- **Initial value** = USD cost × SBI TT buying rate on the vest date.
- **Peak value** = shares × the **highest USD closing price** of the reporting year × SBI rate on that peak date. Note: the peak date is chosen by the highest *USD price*, then converted — it is **not** the date that maximizes the INR value (price × rate). In a year with large rupee movement the true INR peak could fall on a different date.
- **Closing balance** = shares × the reporting year's **last trading day** close × SBI rate on that date. (The last trading day is detected automatically — e.g. 30 Dec when 31 Dec is a weekend.)
- **Total gross amount paid/credited** = `0`, because Amazon pays no dividend. If a holding did pay dividends, that income would belong here.
- **Total gross proceeds from sale/redemption** = `0` (no sales assumed).

### Assumptions
- All RSUs are Amazon (AMZN) stock.
- No sales/redemptions during the reporting period.
- No dividends (true for AMZN).
- Yahoo Finance API is accessible for stock prices.
- SBI TT buying rate is appropriate for tax compliance.

### Verify before filing
This tool is a helper, not tax advice. Before filing:
- Spot-check at least one lot in the debug file against a manual calculation.
- Confirm the SBI rate values for the peak/closing dates look right.
- Confirm the treatment of initial value, dividends, and any sales with a qualified tax professional (CA).
