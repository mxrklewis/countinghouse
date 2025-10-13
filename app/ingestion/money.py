"""
Money + fx.

stripe amounts are integers in the currency's minor unit (cents). conversions here are explicit:
  minor_to_major   -> 1999 USD -> 19.99 ; 1999 JPY -> 1999
  FxConverter      -> major units -> usd, using fx_rates rows, then a static fallback table
"""

from bisect import bisect_right
from datetime import date
from decimal import Decimal
from typing import Optional

# stripe docs: zero / three decimal currencies
ZERO_DECIMAL = {
    "BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
}
THREE_DECIMAL = {"BHD", "JOD", "KWD", "OMR", "TND"}

REPORTING_CURRENCY = "USD"


def decimals(currency: str) -> int:
    c = (currency or "").upper()
    if c in ZERO_DECIMAL:
        return 0
    if c in THREE_DECIMAL:
        return 3
    return 2


def minor_to_major(amount_minor: Optional[int], currency: str) -> Decimal:
    if amount_minor is None:
        return Decimal(0)
    return Decimal(int(amount_minor)).scaleb(-decimals(currency))


def monthly_factor(interval: Optional[str], interval_count: Optional[int]) -> Decimal:
    """multiply a per-interval amount by this to get a per-month amount."""
    n = Decimal(interval_count or 1)
    interval = (interval or "month").lower()
    if interval == "month":
        return Decimal(1) / n
    if interval == "year":
        return Decimal(1) / (Decimal(12) * n)
    if interval == "week":
        return (Decimal(52) / Decimal(12)) / n
    if interval == "day":
        return (Decimal("365.25") / Decimal(12)) / n
    return Decimal(1) / n


class FxConverter:
    """
    usd conversion. lookup order for a (currency, day):
      1. latest fx_rates row on or before the day
      2. nearest later row (history starts after the day)
      3. static fallback table (config) if allowed
      4. None  -> caller flags the row as fx_missing instead of guessing
    """

    def __init__(
        self,
        rates: Optional[dict[str, list[tuple[date, Decimal]]]] = None,
        static: Optional[dict[str, float]] = None,
        allow_static: bool = True,
    ):
        self._rates = {k.upper(): sorted(v) for k, v in (rates or {}).items()}
        self._dates = {k: [d for d, _ in v] for k, v in self._rates.items()}
        self._static = {k.upper(): Decimal(str(v)) for k, v in (static or {}).items()}
        self._allow_static = allow_static

    def usd_per_unit(self, currency: str, on: date) -> Optional[Decimal]:
        c = (currency or "").upper()
        if c == REPORTING_CURRENCY:
            return Decimal(1)

        series = self._rates.get(c)
        if series:
            idx = bisect_right(self._dates[c], on) - 1
            return series[idx if idx >= 0 else 0][1]

        if self._allow_static and c in self._static:
            return self._static[c]

        return None

    def to_usd(self, amount_major: Decimal, currency: str, on: date) -> Optional[Decimal]:
        rate = self.usd_per_unit(currency, on)
        if rate is None:
            return None
        return (Decimal(amount_major) * rate).quantize(Decimal("0.0001"))
