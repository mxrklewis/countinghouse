"""
StripeInsights Script: Load exchange rates into the fx_rates table from a CSV.

    python scripts/load_fx_rates.py rates.csv

The CSV needs the columns: date, currency, usd_per_unit      (usd_per_unit: 1 EUR = 1.08 -> 1.08)
Running it again with the same dates just overwrites them.
"""

import csv
import sys

from datetime import date

from app.core.logging import configure_logging
from app.db.session import admin_tx
from app.ingestion.fx import upsert_rate



if __name__ == '__main__':
    configure_logging()
    
    count = 0
   
    with admin_tx() as conn, open(sys.argv[1], newline='') as f:
        for row in csv.DictReader(f):
            upsert_rate(
                conn, 
                date.fromisoformat(row['date']), 
                row['currency'], 
                row['usd_per_unit']
            )

            count += 1

    print(f'loaded {count} rates')
