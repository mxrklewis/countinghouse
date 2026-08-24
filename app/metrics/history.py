"""
In-memory Business History (BusinessHistory): 
pull from postgres ONCE, calculate many dates from memory.

Answers:
What did the business look like on day X?


Stripe only stores the LATEST state of each record, so the past is reconstructed with these rules (point in time):
  * rows created after the day are invisible
  * a subscription that ended after the day was still running that day
  * cancellation requests made after the day are unknown that day
  * past_due / unpaid / paused are only trusted for the most recent day
  * invoices paid after the day were still open that day

These are approximations: good enough for trends and backfills, exact for 'today'.
"""

from dataclasses import dataclass
from datetime import date
from typing import Optional
from uuid import UUID

import pandas as pd
from sqlalchemy import Connection

# the cutoff for a day is defined by the app's date rules, not here
from app.core.dates import cutoff as cutoff_for_day
from app.db.helpers import fetch_df
from app.metrics.stripe_columns import (
    CHARGE_COLUMNS, 
    CUSTOMER_COLUMNS, 
    INVOICE_COLUMNS, 
    SUBSCRIPTION_COLUMNS, 
    SUBSCRIPTION_ITEM_COLUMNS
)

# subscription statuses that mean 'the customer still has this subscription in some form'.
LIVE_STATUSES = (
    'active', 'trialing', 'past_due', 'unpaid', 'paused'
)




@dataclass
class BusinessHistory:
    """
    Everything we know about one tenant, as of `latest_data_date`. 
    """
    customers: pd.DataFrame
    charges: pd.DataFrame
    invoices: pd.DataFrame
    subscriptions: pd.DataFrame
    items: pd.DataFrame          # subscription line items: one price per row, several per subscription
    latest_data_date: date       # the newest day the data covers; that day (and later) is treated as 'today'


    def on_day(
        self, 
        calculation_date: date

    ) -> 'DayView':
        
        """
        Rebuild what the business looked like on `calculation_date`.
        Never changes the actual history.
        """
        
        cutoff = cutoff_for_day(calculation_date)
        
        is_latest_day = calculation_date >= self.latest_data_date
        subscriptions = _rebuild_subscriptions(self.subscriptions, cutoff, is_latest_day)
        
        return DayView(
            calculation_date=calculation_date,
            cutoff=cutoff,
            is_latest_day=is_latest_day,
            customers=_created_before(self.customers, cutoff),
            charges=_created_before(self.charges, cutoff),
            invoices=_rebuild_invoices(_created_before(self.invoices, cutoff), cutoff),
            subscriptions=subscriptions,
            items=self.items[self.items['subscription_stripe_id'].isin(subscriptions['stripe_id'])],
        )


@dataclass
class DayView:
    """
    The business on one day. 
    Every calculation in this package starts from one of these.
    """
    calculation_date: date
    cutoff: pd.Timestamp         # the first instant AFTER the day: anything created before it was visible that day
    is_latest_day: bool          # True when this day is as recent as the data, so live statuses can be trusted
    customers: pd.DataFrame
    charges: pd.DataFrame
    invoices: pd.DataFrame
    subscriptions: pd.DataFrame  # adds columns: cancel_known, scheduled_end, next_billing (see _rebuild_subscriptions)
    items: pd.DataFrame





# loading from the database

def load_business_history(
    conn: Connection, 
    tenant_id: UUID, 
    latest_data_date: Optional[date] = None

) -> BusinessHistory:
    
    """
    Read one tenant's five tables and tidy their types.
    """
    
    customers = _read_table(conn, 'customers', CUSTOMER_COLUMNS, tenant_id)
    
    charges = _read_table(conn, 'charges', CHARGE_COLUMNS, tenant_id)
    invoices = _read_table(conn, 'invoices', INVOICE_COLUMNS, tenant_id)
    
    subscriptions = _read_table(conn, 'subscriptions', SUBSCRIPTION_COLUMNS, tenant_id)
    items = _read_table(conn, 'subscription_items', SUBSCRIPTION_ITEM_COLUMNS, tenant_id)
    
    
    _tidy_customers(customers)
   
    _tidy_charges(charges)
    _tidy_invoices(invoices)
    
    _tidy_subscriptions(subscriptions)
    _tidy_items(items)
    
    
    if latest_data_date is None:
        latest_data_date = pd.Timestamp.now(tz='UTC').date()
    
    return BusinessHistory(
        customers, 
        charges, 
        invoices, 
        subscriptions, 
        items, 
        latest_data_date
    )






def _read_table(
    conn: Connection, 
    table: str, 
    columns: list[str], 
    tenant_id: UUID

):
    
    return fetch_df(
        conn, 
        f"""
            SELECT 
                {', '.join(columns)} 
            
            FROM {table} 
            WHERE tenant_id = :t
        """, 
        {'t': tenant_id}
    )




def _tidy_customers(customers: pd.DataFrame):
    _parse_timestamps(customers, ['created_at'])
    _blank_means_false(customers, ['has_default_payment_method', 'delinquent'])


def _tidy_charges(charges: pd.DataFrame) -> None:
    _parse_timestamps(charges, ['created_at'])
    _parse_numbers(charges, ['amount_usd', 'amount_refunded_usd', 'fee_usd', 'card_exp_month', 'card_exp_year'])
    _blank_means_false(charges, ['disputed'])


def _tidy_invoices(invoices: pd.DataFrame) -> None:
    _parse_timestamps(invoices, ['due_date', 'finalized_at', 'paid_at', 'created_at'])
    _parse_numbers(invoices, ['amount_due_usd', 'amount_paid_usd', 'amount_remaining_usd', 'attempt_count'])


def _tidy_subscriptions(subscriptions: pd.DataFrame) -> None:
    _parse_timestamps(subscriptions, [
        'start_date', 'current_period_start', 'current_period_end', 'cancel_at', 'canceled_at', 'ended_at',
        'trial_start', 'trial_end', 'created_at',
    ])
    _blank_means_false(subscriptions, ['cancel_at_period_end', 'has_payment_method'])


def _tidy_items(items: pd.DataFrame) -> None:
    _parse_numbers(items, ['monthly_usd'])
    items['interval_count'] = pd.to_numeric(items['interval_count'], errors='coerce').fillna(1).astype('float64')   # missing count = 1
    _blank_means_false(items, ['fx_missing'])




def _parse_timestamps(
    table: pd.DataFrame, 
    columns: list[str]

) -> None:
    
    """Turn a column into UTC timestamps"""
    for column in columns:
        table[column] = pd.to_datetime(table[column], utc=True, errors='coerce')


def _parse_numbers(
    table: pd.DataFrame, 
    columns: list[str]

) -> None:
    
    """Turn a column into floats"""
    for column in columns:
        table[column] = pd.to_numeric(table[column], errors='coerce').astype('float64')


def _blank_means_false(
    table: pd.DataFrame, 
    columns: list[str]

) -> None:
    
    """Turn each column into True/False, counting blanks as False."""
    for column in columns:
        table[column] = table[column].fillna(False).astype(bool)





# reconstructing the past

def _created_before(
    table: pd.DataFrame, 
    cutoff: pd.Timestamp

):
    
    return table[table['created_at'] < cutoff]



def _rebuild_invoices(
    invoices: pd.DataFrame, 
    cutoff: pd.Timestamp

):
    
    """
    Invoices that were paid at or after the cutoff go back to being open, 
    with their full amount still owed.
    """
    
    invoices = invoices.copy()
    
    paid_later = (invoices['status'] == 'paid') & invoices['paid_at'].notna() & (invoices['paid_at'] >= cutoff)
    
    invoices.loc[paid_later, 'status'] = 'open'
    invoices.loc[paid_later, 'amount_remaining_usd'] = invoices.loc[paid_later, 'amount_due_usd']
    invoices.loc[paid_later, 'paid_at'] = pd.NaT
    
    return invoices



def _rebuild_subscriptions(
    subscriptions: pd.DataFrame, 
    cutoff: pd.Timestamp, 
    is_latest_day: bool

):
    
    """
    The subscriptions that had started by the cutoff, 
    with their status and cancellation details as of that day.
    """
    
    subscriptions = subscriptions.copy()
    
    subscriptions['start_date'] = subscriptions['start_date'].fillna(subscriptions['created_at'])
    subscriptions = subscriptions[subscriptions['start_date'] < cutoff].copy()
    
    if subscriptions.empty:
        subscriptions['scheduled_end'] = pd.NaT
        subscriptions['next_billing'] = pd.NaT
        subscriptions['cancel_known'] = False
        
        return subscriptions
    
    
    subscriptions['status'] = _status_on_day(subscriptions, cutoff, is_latest_day)
    
    cancel_known = subscriptions['canceled_at'].notna() & (subscriptions['canceled_at'] < cutoff)
    
    subscriptions['cancel_known'] = cancel_known
    subscriptions['cancel_at_period_end'] = subscriptions['cancel_at_period_end'] & cancel_known
    subscriptions['cancel_at'] = subscriptions['cancel_at'].where(cancel_known)
    
    subscriptions['scheduled_end'] = _scheduled_end(subscriptions, cancel_known)
    
    inside_billing_period = (subscriptions['current_period_start'] < cutoff) & (subscriptions['current_period_end'] >= cutoff)
    subscriptions['next_billing'] = subscriptions['current_period_end'].where(inside_billing_period)
    
    return subscriptions




def _status_on_day(
    subscriptions: pd.DataFrame, 
    cutoff: pd.Timestamp, 
    is_latest_day: bool

):
    
    """
    What each subscription's status was on the day
    """
    status = subscriptions['status'].astype(object).copy()
    
    had_ended = subscriptions['ended_at'].notna() & (subscriptions['ended_at'] < cutoff)
    status[had_ended] = 'canceled'
    
    
    # canceled today, but only after this day: it was still running then
    still_running_then = (status == 'canceled') & subscriptions['ended_at'].notna() & ~had_ended
    status[still_running_then] = 'active'
    
    if not is_latest_day:
        status[status.isin(['past_due', 'unpaid', 'paused'])] = 'active'      # these statuses are only trusted for the latest day
    
    
    in_trial_then = subscriptions['trial_start'].notna() & (subscriptions['trial_start'] < cutoff) & (subscriptions['trial_end'] > cutoff)
    
    status[in_trial_then & status.isin(['active', 'trialing', 'past_due'])] = 'trialing'
    status[(status == 'trialing') & ~in_trial_then] = 'active'
    
    return status



def _scheduled_end(
    subscriptions: pd.DataFrame, 
    cancel_known: pd.Series

):
    
    """
    When each subscription was due to end
    """
    
    scheduled_end = subscriptions['cancel_at'].copy()
    ends_at_period_end = subscriptions['cancel_at_period_end'] & scheduled_end.isna()
   
    scheduled_end = scheduled_end.where(~ends_at_period_end, subscriptions['current_period_end'])
    return scheduled_end.where(~(cancel_known & scheduled_end.isna()), subscriptions['ended_at'])
