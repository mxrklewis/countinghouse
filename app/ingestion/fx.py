"""
StripeInsights: FX loader

Builds an FxConverter from the fx_rates table.

For our fx_table:
    fill it with `scripts/load_fx_rates.py` (a csv) whenever you want newer rates.

Ex: a rate = {"EUR": [(date(2026, 1, 1), Decimal("1.08")), ...]}

"""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy import Connection, text

from app.core.dates import utc_today
from app.core.logging import get_logger
from app.ingestion.money import FxConverter


log = get_logger('fx')


# maximum age of a rate in our table | today's rate can be used for the next X days
STALE_AFTER_DAYS = 7



def load_fx_converter(conn: Connection) -> FxConverter:   
    
    rows = conn.execute(
                text("""
                    SELECT 
                        rate_date, currency, usd_per_unit 
                    FROM fx_rates
                """)).fetchall()
    
    
    rates = defaultdict(list)      
    
    for rate_date, currency, usd_per_unit in rows:
        rates[currency.upper()].append((rate_date, Decimal(usd_per_unit)))
    
    
    newest = max((r[0] for r in rows), default=None)
    
    if newest is None or (utc_today() - newest).days > STALE_AFTER_DAYS:
        log.warning('fx_rates_stale', 
                    newest_rate=str(newest), 
                    message='run scripts/load_fx_rates.py')
    
    
    return FxConverter(
        rates=dict(rates)
    )




def upsert_rate(
    conn: Connection, 
    rate_date, 
    currency: str, 
    usd_per_unit, 
    source: str = 'manual'

) -> None:
    
    conn.execute(
        text(
            """
            INSERT INTO fx_rates (
                rate_date, currency, usd_per_unit, source
            )
            VALUES (
                :date, :currency, :rate, :source
            )
            ON CONFLICT (rate_date, currency) 
            DO UPDATE 
            SET usd_per_unit = EXCLUDED.usd_per_unit, 
                source = EXCLUDED.source
            """
        ),
        
        {'date': rate_date, 
         'currency': currency.upper(), 
         'rate': usd_per_unit, 
         'source': source},
    )
