"""
Money + FX

Stripe amounts are integers in the currency's minor units (eg.cents NOT dollars)

Conversions here are explicit:
  minor_to_major   -> USD = 1999 -> 19.99 ; JPY = 1999 -> 1999
  FxConverter      -> major units -> usd, using fx_rates rows.
"""

from bisect import bisect_right
from datetime import date
from decimal import Decimal
from typing import Optional


# stripe docs: zero / three decimal currencies
ZERO_DECIMAL = {
    'BIF', 'CLP', 'DJF', 'GNF', 'JPY', 'KMF', 'KRW', 'MGA', 'PYG', 'RWF', 'UGX', 'VND', 'VUV', 'XAF', 'XOF', 'XPF',
}

THREE_DECIMAL = {'BHD', 'JOD', 'KWD', 'OMR', 'TND'}

REPORTING_CURRENCY = 'USD'



def decimals(currency: str) -> int:
    c = (currency or '').upper()
   
    if c in ZERO_DECIMAL:
        return 0
   
    if c in THREE_DECIMAL:
        return 3
    
    return 2    # natural



# minor units to major units (eg. cents -> dollars)

def minor_to_major(
    amount_minor: Optional[int], 
    currency: str

) -> Decimal:
    
    if amount_minor is None:
        return Decimal(0)
    
    return Decimal(int(amount_minor)).scaleb(-decimals(currency))




def monthly_factor(
    interval: Optional[str], 
    interval_count: Optional[int]

) -> Decimal:
    
    """
    Multiply a per-billing-period amount by this, to get a per-MONTH amount.
    - yearly plan    : x 1/12
    - every 3 months : x 1/3
    - weekly         : x 52/12  (about 4.33 weeks in a month, not 4)
    """
    
    n = Decimal(interval_count or 1)
    
    
    interval = (interval or 'month').lower()    # defaults to monthly if missing
    
    if interval == 'month':
        return Decimal(1) / n
    
    if interval == 'year':
        return Decimal(1) / (Decimal(12) * n)
    
    if interval == 'week':
        return (Decimal(52) / Decimal(12)) / n
   
    if interval == 'day':
        return (Decimal('365.25') / Decimal(12)) / n
    
    
    return Decimal(1) / n





class FxConverter:
    """
    USD conversion: 
    
    - Uses the rates in the `fx_rates` table
    - We use the latest rate (on or before that day)
    - A currency with no rates at all gives None,
    and the caller marks the row `fx_missing` instead of guessing
    """

    def __init__(
        self, 
        rates: Optional[dict[str, list[tuple[date, Decimal]]]] = None

    ):

        # rate = {"EUR": [(date(2026, 1, 1), Decimal("1.08")), ...]}
        self._rates = {
            k.upper(): sorted(v) 
            for k, v in (rates or {}).items()
        }
        
        self._dates = {
            k: [d for d, _ in v] 
            for k, v in self._rates.items()
        }


    # how many "USDs" are there for 1 unit of the given currency | on this specific day 
    def usd_per_unit(
        self, 
        currency: str, 
        on: date

    ) -> Optional[Decimal]:
        
        c = (currency or '').upper()
        
        if c == REPORTING_CURRENCY:
            return Decimal(1)
        
        
        series = self._rates.get(c)
        
        if not series:
            return None
        
        i = bisect_right(self._dates[c], on) - 1      # newest rate dated on or before `on`
        
        return series[max(i, 0)][1]



    # convert a currency amount (in major units) to USD (rounded to 4 decimals)
    # uses the fx_rates table
    def to_usd(
        self, 
        amount_major: Decimal, 
        currency: str, 
        on: date

    ):
        
        rate = self.usd_per_unit(currency, on)
        
        if rate is None:
            return None
        
        return (
            Decimal(amount_major) * rate
            ).quantize(Decimal('0.0001')
        )
