"""small date helpers shared by pipelines and metrics."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Iterator

import pandas as pd


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


def date_range(start: date, end: date) -> list[date]:
    if end < start:
        raise ValueError("end date must be >= start date")
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def cutoff(d: date) -> pd.Timestamp:
    """exclusive upper bound for 'everything that happened on or before day d' (utc)."""
    return pd.Timestamp(datetime.combine(d + timedelta(days=1), time.min, tzinfo=timezone.utc))


def chunked(items: list, size: int) -> Iterator[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def month_start(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise ValueError("invalid date")


def month_end(d: date) -> date:
    return add_months(month_start(d), 1) - timedelta(days=1)
