"""
Small shared tools used by other modules
"""

from datetime import date
from operator import itemgetter

import numpy as np
import pandas as pd



CUSTOMER_ID = 'customer_stripe_id'

# the two time spans used for 'recent' figures
SHORT_WINDOW_DAYS = 30
LONG_WINDOW_DAYS = 90

DAYS_PER_MONTH = 30.4375    # 365.25 / 12: the average month, used to turn a billing interval into months
MONTHS_PER_YEAR = 12
SECONDS_PER_DAY = 86_400


# length in days of one billing interval, using Stripe's own interval names.
DAYS_PER_BILLING_INTERVAL = {
    'day': 1.0, 
    'week': 7.0, 
    'month': DAYS_PER_MONTH, 
    'year': 365.25
}




# dates

def days_since(
    day: date, 
    timestamps: pd.Series

):
    
    today = pd.Timestamp(day, tz='UTC')
    timestamps = pd.to_datetime(timestamps, utc=True) # an empty or all-missing series arrives as plain NaN, which has no .dt
    
    return (today - timestamps.dt.normalize()).dt.days


def days_until(
    day: date, 
    timestamps: pd.Series

):
    
    return -days_since(day, timestamps)


def rows_in_last_days(
    rows: pd.DataFrame, 
    column: str, 
    cutoff: pd.Timestamp, 
    days: int

):
    
    return _rows_between(
        rows, 
        column, cutoff - pd.Timedelta(days=days), cutoff
    )


def rows_in_days_before_last(
    rows: pd.DataFrame, 
    column: str, 
    cutoff: pd.Timestamp, 
    days: int, 
    skip_days: int

):
    
    return _rows_between(
        rows, 
        column, cutoff - pd.Timedelta(days=skip_days + days), cutoff - pd.Timedelta(days=skip_days)
    )


def _rows_between(
    rows: pd.DataFrame, 
    column: str, 
    start: pd.Timestamp, 
    end: pd.Timestamp

):
    
    return rows[(rows[column] >= start) & (rows[column] < end)]





# numbers

def divide_or_leave_blank(
    numerator, 
    denominator

):
    
    numerator = _as_float_series(numerator)
    denominator = _as_float_series(denominator)
    
    result = numerator / denominator.replace(0, np.nan)
    
    return result.replace([np.inf, -np.inf], np.nan)


def relative_change(
    current: pd.Series, 
    previous: pd.Series

):
    
    return divide_or_leave_blank(current - previous, previous)


def _as_float_series(values):
    if isinstance(values, pd.Series):
        return values.astype('float64')
    
    return pd.Series(values, dtype='float64')


def blank_means_false(series: pd.Series):
    return series.astype('object').where(series.notna(), False).astype(bool)


def billing_cadence_days(
    interval: pd.Series, 
    count: pd.Series

):
    
    days_per_interval = interval.map(DAYS_PER_BILLING_INTERVAL).fillna(DAYS_PER_MONTH)
    return days_per_interval * count.fillna(1.0)




# labels

def label_by_threshold(
    scores: pd.Series, 
    rules: list[dict], 
    default: str = 'unknown'

):
    
    lowest_first = sorted(reversed(rules), key=itemgetter('min'))
    labels = pd.Series(default, index=scores.index, dtype='object')
    
    for rule in lowest_first:
        labels[scores >= rule['min']] = rule['label']
    
    return labels




# Per-customer counting and summing 
# the same few lines were repeated MULTIPLE times

def count_per_customer(
    rows: pd.DataFrame, 
    customer_ids: pd.Index

):
    
    """How many of `rows` belong to each customer"""
    
    return rows.groupby(CUSTOMER_ID).size().reindex(customer_ids).fillna(0).astype(int)


def sum_per_customer(
    rows: pd.DataFrame, 
    column: str, 
    customer_ids: pd.Index

):
    
    """The total of `column` over each customer's rows."""
    
    return rows.groupby(CUSTOMER_ID)[column].sum().reindex(customer_ids).fillna(0.0)



def customers_with_activity(day_view) -> pd.Index:
    """
    The customers worth a row in the daily tables
    
    Known customers with at least one charge, subscription or invoice.
    """
    
    ids = pd.concat([
        day_view.charges[CUSTOMER_ID], 
        day_view.subscriptions[CUSTOMER_ID], 
        day_view.invoices[CUSTOMER_ID],
    ]).dropna().unique()
    
    known = set(day_view.customers['stripe_id'])
    
    return pd.Index(sorted(i for i in ids if i in known), name=CUSTOMER_ID)
