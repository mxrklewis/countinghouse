"""
Counting House: Date helpers shared by pipelines and metrics.
"""

from datetime import date, datetime, time, timedelta, timezone
from itertools import islice
from typing import Iterable, Iterator

import pandas as pd



def utc_today() -> date:
    return datetime.now(timezone.utc).date()



def date_range(
    start: date, 
    end: date

) -> list[date]:
    
    if end < start:
        raise ValueError('end date must be >= start date')
   
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]



def cutoff(d: date) -> pd.Timestamp:
    """
    Exclusive upper bound for 'everything that happened on or before day d' (utc).
    """
    return pd.Timestamp(datetime.combine(d + timedelta(days=1), time.min, tzinfo=timezone.utc))



def chunked(
    items: Iterable, 
    size: int

) -> Iterator[list]:
    
    items = iter(items)
    while batch := list(islice(items, size)):
        yield batch



def month_start(d: date) -> date:
    return d.replace(day=1)



def add_months(
    d: date, 
    months: int

) -> date:
    
    y, m = divmod(d.month - 1 + months, 12)
    
    year, month = d.year + y, m + 1
    
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    
    raise ValueError('invalid date')



def month_end(d: date) -> date:
    return add_months(month_start(d), 1) - timedelta(days=1)
