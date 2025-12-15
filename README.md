# ITR Helper
## ITR Schedule FA A3 Generator

Generates Indian tax Schedule FA A3 report for Amazon RSU holdings, converting USD values to INR using SBI exchange rates.

### Overview

This tool processes Amazon RSU vest data and creates a tax-compliant Schedule FA A3 report showing:
- Initial investment values at acquisition
- Peak values during the tax year
- Closing balances at year-end
- All amounts converted to INR using SBI TT rates

### Prerequisites

#### 1. Clone SBI Rate Repository
```bash
git clone https://github.com/sahilgupta/sbi-fx-ratekeeper.git
```

#### 2. Install Dependencies
```bash
pipenv install
```

### Data Input Requirements

#### RSU Details CSV (`data/rsu_details.csv`)
Required columns:
- `Date Acquired`: RSU vest date in format "Mon-DD-YYYY" (e.g., "Jan-15-2023")
- `Cost`: Total USD cost of vested RSUs (float), after "Sell for taxes"
- `Quantity`: Number of shares vested (float)

Example:
```csv
Date Acquired,Cost,Quantity
Jan-15-2023,15000.50,25.5
Mar-20-2023,12500.00,20.0
```

### Usage

```bash
pipenv run python3 src/generate_schedule_fa_a3.py --help

pipenv run python3 src/generate_schedule_fa_a3.py --input ~/rsu_details.csv --output ~/schedule_fa_a3_output.csv --sbi-pdf-dir ~/sbi-fx-ratekeeper/pdf_files
```

Output: `data/schedule_fa_a3_output.csv`

### Assumptions

- All RSUs are Amazon (AMZN) stock
- No sales/redemptions during reporting period
- Yahoo Finance API accessible for stock prices
- SBI TT Buying Rate appropriate for tax compliance
- Calendar year reporting basis

### Output Format

Schedule FA A3 compliant CSV with fields:
- Entity: Amazon.com Inc (Seattle, WA)
- Investment dates and values in INR
- Peak and closing balances
- Gross amounts for tax reporting
- No comma and decimals as ITR CSV parser has issues
