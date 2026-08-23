"""
Revenue health per customer

What they paid recently, whether it is growing, and a health score.
"""

import pandas as pd

from app.metrics.helpers import (
    CUSTOMER_ID, 
    LONG_WINDOW_DAYS, 
    MONTHS_PER_YEAR, 
    SHORT_WINDOW_DAYS, 
    count_per_customer, 
    days_since, 
    divide_or_leave_blank, 
    label_by_threshold, 
    relative_change, 
    rows_in_days_before_last, 
    rows_in_last_days, 
    sum_per_customer
)
from app.metrics.history import DayView


# used when a customer has no payment health score
NEUTRAL_PAYMENT_SCORE = 70

SUBSCRIPTION_COLUMNS_COPIED = [
    'has_active_subscription', 
    'has_multiple_subscriptions', 
    'primary_subscription_status', 
    'primary_billing_period',
    'subscription_tenure_days', 
    'next_billing_date', 
    'days_until_next_billing',
    'next_billing_amount_usd'
]




def revenue_health_per_customer(
    day_view: DayView, 
    config: dict, 
    customer_ids: pd.Index, 
    mrr_frame: pd.DataFrame, 
    subscription_facts: pd.DataFrame,
    payment_health_score: pd.Series,

) -> pd.DataFrame:
    
    """
    One row of revenue facts and a health score for each customer.
    """
    
    health_config, history_config = config['revenue_health'], config['history']
    
    health = pd.DataFrame(index=customer_ids)
    health.index.name = CUSTOMER_ID
    
    
    _add_revenue_totals(health, day_view, customer_ids)
    _add_mrr_and_subscription_facts(health, mrr_frame, subscription_facts, customer_ids)
    _add_tenure_and_history(health, day_view, customer_ids, history_config)
    _add_health_score(health, health_config, payment_health_score, customer_ids)
    
    return health






def _add_revenue_totals(
    health: pd.DataFrame, 
    day_view: DayView, 
    customer_ids: pd.Index

):
    
    """
    Net revenue and transaction counts,
    over the last 30 days, the 30 before that, 90 days and lifetime.
    """
    
    succeeded = day_view.charges[day_view.charges['status'] == 'succeeded'].copy()
    succeeded['net_usd'] = succeeded['amount_usd'].fillna(0.0) - succeeded['amount_refunded_usd'].fillna(0.0)
    
    last_30_days = rows_in_last_days(succeeded, 'created_at', day_view.cutoff, SHORT_WINDOW_DAYS)
    previous_30_days = rows_in_days_before_last(succeeded, 'created_at', day_view.cutoff, SHORT_WINDOW_DAYS, SHORT_WINDOW_DAYS)
    last_90_days = rows_in_last_days(succeeded, 'created_at', day_view.cutoff, LONG_WINDOW_DAYS)
    
    
    health['total_revenue_30d_usd'] = sum_per_customer(last_30_days, 'net_usd', customer_ids)
    health['prev_revenue_30d_usd'] = sum_per_customer(previous_30_days, 'net_usd', customer_ids)
    
    health['total_revenue_90d_usd'] = sum_per_customer(last_90_days, 'net_usd', customer_ids)
    health['total_revenue_lifetime_usd'] = sum_per_customer(succeeded, 'net_usd', customer_ids)
    
    health['transaction_count_30d'] = count_per_customer(last_30_days, customer_ids)
    health['transaction_count_lifetime'] = count_per_customer(succeeded, customer_ids)
    
    health['avg_transaction_value_usd'] = divide_or_leave_blank(health['total_revenue_lifetime_usd'], health['transaction_count_lifetime'])
    health['revenue_momentum'] = relative_change(health['total_revenue_30d_usd'], health['prev_revenue_30d_usd'])




def _add_mrr_and_subscription_facts(
    health: pd.DataFrame, 
    mrr_frame: pd.DataFrame, 
    subscription_facts: pd.DataFrame, 
    customer_ids: pd.Index

):
    
    """
    Current MRR / ARR (MRR x 12), 
    Subscription count and the subscription facts the revenue report shows.
    """
    
    health['current_mrr_usd'] = mrr_frame['mrr_usd'].reindex(customer_ids).fillna(0.0)
    health['current_arr_usd'] = health['current_mrr_usd'] * MONTHS_PER_YEAR
    health['active_subscription_count'] = mrr_frame['active_subscription_count'].reindex(customer_ids).fillna(0).astype(int)
    
    for column in SUBSCRIPTION_COLUMNS_COPIED:
        health[column] = subscription_facts[column]




def _add_tenure_and_history(
    health: pd.DataFrame, 
    day_view: DayView, 
    customer_ids: pd.Index, 
    history_config: dict

):
    
    created_at = day_view.customers.set_index('stripe_id')['created_at']
    since_created = days_since(day_view.calculation_date, pd.Series(customer_ids.map(created_at), index=customer_ids))
    
    health['subscription_tenure_days'] = health['subscription_tenure_days'].copy().fillna(since_created)
    health['sufficient_history'] = (
        (health['subscription_tenure_days'] >= history_config['min_tenure_days'])
        | 
        (health['transaction_count_lifetime'] >= history_config['min_transactions'])
    )


def _add_health_score(
    health: pd.DataFrame, 
    health_config: dict, 
    payment_health_score: pd.Series, 
    customer_ids: pd.Index

):
    
    weights = health_config['weights']
    status_scores = health_config['subscription_scores']
    
    # a status missing from the config silently scores like 'no subscription'.
    subscription_part = health['primary_subscription_status'].map(status_scores).fillna(status_scores['none']).astype(float)
    
    momentum = health['revenue_momentum'].clip(-1, 1)
    momentum_part = (health_config['momentum_neutral'] + momentum * health_config['momentum_sensitivity']).clip(0, 100)
    momentum_part = momentum_part.fillna(health_config['momentum_neutral'])
    
    
    tenure_part = (health['subscription_tenure_days'].fillna(0) / health_config['tenure_full_days']).clip(0, 1) * 100
    
    score = (
        weights['subscription'] * subscription_part
        + weights['payment'] * payment_health_score.reindex(customer_ids).fillna(NEUTRAL_PAYMENT_SCORE)
        + weights['momentum'] * momentum_part
        + weights['tenure'] * tenure_part
    )
    
    health['revenue_health_score'] = score.clip(0, 100).round(2)
    health['revenue_health_classification'] = label_by_threshold(health['revenue_health_score'], health_config['classes'])
