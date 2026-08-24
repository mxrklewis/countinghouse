"""
Subscription facts per customer

How much they pay (MRR), what state their subscriptions are in,
when they renew, whether they are cancelling or on a trial.

`live` = a subscription in any of LIVE_STATUSES
`paying` = MRR above zero
"""

import numpy as np
import pandas as pd

from app.metrics.helpers import (
    CUSTOMER_ID, 
    DAYS_PER_MONTH, 
    billing_cadence_days, 
    blank_means_false, 
    days_since, 
    days_until
)
from app.metrics.history import LIVE_STATUSES, DayView


# when a customer has several live subscriptions, the one in the worst state describes them.
STATUS_SEVERITY = {
    'unpaid': 5, 
    'past_due': 4, 
    'paused': 3, 
    'trialing': 2, 
    'active': 1
}


# bands for 'how long is one billing cycle', in days. Upper edges are inclusive.
BILLING_CYCLE_BANDS = [0, 10, 45, 100, 200, 400, 10_000]
BILLING_CYCLE_NAMES = [
    'weekly', 'monthly', 'quarterly', 'semiannual', 'annual', 'multiyear'
]


# defaults for a customer with no live subscription.
NO_SUBSCRIPTION_FACTS = [
    ('has_active_subscription', False), 
    ('has_multiple_subscriptions', False),
    ('subscription_past_due', False), 
    ('subscription_paused', False), 
    ('worst_status', None),
    ('primary_subscription_status', None), 
    ('primary_billing_period', None), 
    ('billing_period_days', np.nan),
    ('subscription_tenure_days', np.nan), 
    ('next_billing_date', pd.NaT), 
    ('days_until_next_billing', np.nan),
    ('next_billing_amount_usd', np.nan), 
    ('has_cancellation_pending', False),
    ('days_until_cancellation', np.nan), 
    ('days_since_cancel_clicked', np.nan), 
    ('is_in_trial', False),
    ('days_until_trial_end', np.nan), 
    ('trial_without_payment_method', False),
    ('primary_collection_method', None),
]




def mrr_per_customer(
    day_view: DayView, 
    config: dict

) -> pd.DataFrame:
    
    """
    MRR for every customer who has a subscription.
    """
    
    counted = day_view.subscriptions[day_view.subscriptions['status'].isin(config['mrr']['statuses'])]
    
    if counted.empty:
        return pd.DataFrame({
                'mrr_usd': pd.Series(dtype='float64'), 
                'active_subscription_count': pd.Series(dtype='int64'),
                'fx_missing_items': pd.Series(dtype='int64')
            },
            
            index=pd.Index([], name=CUSTOMER_ID),
        )
    
    
    items = day_view.items.merge(
        counted[['stripe_id', CUSTOMER_ID]], 
        left_on='subscription_stripe_id', 
        right_on='stripe_id', 
        suffixes=('', '_sub')
    )
    
    items['monthly_usd'] = items['monthly_usd'].fillna(0.0)
    
    
    money = items.groupby(CUSTOMER_ID).agg(
        mrr_usd=('monthly_usd', 'sum'), 
        fx_missing_items=('fx_missing', 'sum')
    )
    
    counts = counted.groupby(CUSTOMER_ID).size().rename('active_subscription_count')
    
    result = money.join(counts, how='outer').fillna(0)
    
    result['active_subscription_count'] = result['active_subscription_count'].astype('int64')
    result['fx_missing_items'] = result['fx_missing_items'].astype('int64')
    
    result.index.name = CUSTOMER_ID
    
    
    return result[
        ['mrr_usd', 'active_subscription_count', 'fx_missing_items']
    ]





def first_subscription_start(day_view: DayView):
    """
    The first time each customer ever had a subscription.
    """
    return day_view.subscriptions.groupby(CUSTOMER_ID)['start_date'].min()



def subscription_facts_per_customer(
    day_view: DayView, 
    customer_ids: pd.Index

) -> pd.DataFrame:
    
    """
    One row of subscription facts for each customer.
    """
    
    live = day_view.subscriptions[day_view.subscriptions['status'].isin(LIVE_STATUSES)].copy()
    
    facts = pd.DataFrame(index=customer_ids)
    facts.index.name = CUSTOMER_ID
    
    
    if live.empty:
        for column, blank in NO_SUBSCRIPTION_FACTS:
            facts[column] = blank
        
        return facts
    
    
    live = _add_subscription_mrr_and_cycle(live, day_view.items)
    worst = _one_per_customer(live, 'severity')
    primary = _one_per_customer(live, 'sub_mrr')
    
    
    _add_status_facts(facts, live, worst, primary, day_view.calculation_date)
    _add_billing_facts(facts, live, primary, day_view.calculation_date)
    
    _add_cancellation_facts(facts, live, day_view.calculation_date)
    _add_trial_facts(facts, live, day_view.customers, day_view.calculation_date)
    
    return facts






def _add_subscription_mrr_and_cycle(
    live: pd.DataFrame, 
    items: pd.DataFrame

):
    
    """
    Add each subscription's MRR, its billing cycle length and its severity.
    """
    
    items = items.copy()
    
    items['monthly_usd'] = items['monthly_usd'].fillna(0.0)
    
    interval = items['billing_interval'] if 'billing_interval' in items else pd.Series('month', index=items.index)
    
    items['cycle_days'] = billing_cadence_days(interval, items['interval_count'])
    
    
    most_expensive_item = items.sort_values('monthly_usd', ascending=False).drop_duplicates('subscription_stripe_id')
    sub_mrr = items.groupby('subscription_stripe_id')['monthly_usd'].sum().rename('sub_mrr')
    
    
    live = live.merge(
        sub_mrr, 
        left_on='stripe_id', right_index=True, how='left'
    )
    
    live = live.merge(
        most_expensive_item[['subscription_stripe_id', 'cycle_days']], 
        left_on='stripe_id', right_on='subscription_stripe_id', how='left'
    )
    
    live['sub_mrr'] = live['sub_mrr'].fillna(0.0)
    live['cycle_days'] = live['cycle_days'].fillna(DAYS_PER_MONTH)
    live['severity'] = live['status'].map(STATUS_SEVERITY).fillna(0)
    
    return live



def _one_per_customer(
    live: pd.DataFrame, 
    rank_by: str

):
    
    """
    Each customer's single subscription
    """
    ranked = live.sort_values([CUSTOMER_ID, rank_by], ascending=[True, False]).drop_duplicates(CUSTOMER_ID)
    return ranked.set_index(CUSTOMER_ID)



def _add_status_facts(
    facts: pd.DataFrame, 
    live: pd.DataFrame, 
    worst: pd.DataFrame, 
    primary: pd.DataFrame, 
    day

):
    
    """
    Worst status, primary subscription (the biggest by MRR), billing cycle and tenure.
    """
    
    customer_ids = facts.index
    
    facts['has_active_subscription'] = customer_ids.isin(live[CUSTOMER_ID])
    
    facts['has_multiple_subscriptions'] = blank_means_false(
        pd.Series(
            customer_ids.map(live.groupby(CUSTOMER_ID).size().gt(1)), 
            index=customer_ids
        )
    )
    
    
    facts['worst_status'] = customer_ids.map(worst['status'])
    
    facts['subscription_past_due'] = facts['worst_status'].isin(['past_due', 'unpaid'])
    facts['subscription_paused'] = facts['worst_status'].eq('paused')
    
    facts['primary_subscription_status'] = customer_ids.map(primary['status'])
    facts['primary_collection_method'] = customer_ids.map(primary['collection_method'])
    
    facts['billing_period_days'] = customer_ids.map(primary['cycle_days'])
    facts['primary_billing_period'] = pd.cut(
        facts['billing_period_days'], 
        bins=BILLING_CYCLE_BANDS, 
        labels=BILLING_CYCLE_NAMES
    ).astype(object)
    
    
    # tenure counts from the first LIVE subscription | not first_subscription_start, which includes cancelled ones.
    first_live_start = live.groupby(CUSTOMER_ID)['start_date'].min()
    facts['subscription_tenure_days'] = days_since(
        day, 
        pd.Series(customer_ids.map(first_live_start), index=customer_ids)
    )



def _add_billing_facts(
    facts: pd.DataFrame, 
    live: pd.DataFrame, 
    primary: pd.DataFrame, 
    day

):
    
    customer_ids = facts.index
    
    next_billing = live.groupby(CUSTOMER_ID)['next_billing'].min()
    
    facts['next_billing_date'] = pd.Series(customer_ids.map(next_billing), index=customer_ids)
    facts['days_until_next_billing'] = days_until(day, facts['next_billing_date'])
    
    amount = primary['sub_mrr'] * (primary['cycle_days'] / DAYS_PER_MONTH)
    
    facts['next_billing_amount_usd'] = customer_ids.map(amount)
    facts['next_billing_date'] = facts['next_billing_date'].dt.date



def _add_cancellation_facts(
    facts: pd.DataFrame, 
    live: pd.DataFrame, 
    day

):
    
    customer_ids = facts.index
    
    pending = live[live['cancel_known'] & (live['cancel_at_period_end'] | live['cancel_at'].notna())]  
    facts['has_cancellation_pending'] = customer_ids.isin(pending[CUSTOMER_ID])
    
    ends_on = pending.groupby(CUSTOMER_ID)['scheduled_end'].min() 
    facts['days_until_cancellation'] = days_until(
        day, 
        pd.Series(customer_ids.map(ends_on), index=customer_ids)
    )
    
    asked_on = pending.groupby(CUSTOMER_ID)['canceled_at'].max()  
    facts['days_since_cancel_clicked'] = days_since(
        day, 
        pd.Series(customer_ids.map(asked_on), index=customer_ids)
    )



def _add_trial_facts(
    facts: pd.DataFrame, 
    live: pd.DataFrame, 
    customers: pd.DataFrame, 
    day

):
    
    customer_ids = facts.index
    
    trial = live[live['status'] == 'trialing']
    facts['is_in_trial'] = customer_ids.isin(trial[CUSTOMER_ID])
    
    trial_ends_on = trial.groupby(CUSTOMER_ID)['trial_end'].min()
    facts['days_until_trial_end'] = days_until(
        day, 
        pd.Series(customer_ids.map(trial_ends_on), index=customer_ids)
    )
    
    subscription_has_card = trial.groupby(CUSTOMER_ID)['has_payment_method'].any()
    customer_has_card = customers.set_index('stripe_id')['has_default_payment_method']
    
    on_subscription = blank_means_false(
        pd.Series(customer_ids.map(subscription_has_card), index=customer_ids)
    )
    on_customer = blank_means_false(
        pd.Series(customer_ids.map(customer_has_card), index=customer_ids)
    )
    
    facts['trial_without_payment_method'] = facts['is_in_trial'] & ~on_subscription & ~on_customer
