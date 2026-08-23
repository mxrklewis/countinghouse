"""
One calculation date -> the customer-level score tables.

    scores = calculate_customer_scores(history, date(2026, 3, 1), config)
    scores.revenue_health / scores.payment_health / scores.churn_risk

Pure pandas: no database access here (the caller loads the history once and loops over dates).
"""

from dataclasses import dataclass
from datetime import date
from typing import Optional

import pandas as pd

from app.metrics.customer.churn_risk import churn_risk_per_customer
from app.metrics.customer.payment_health import payment_health_per_customer
from app.metrics.customer.revenue_health import revenue_health_per_customer
from app.metrics.customer.subscriptions import mrr_per_customer, subscription_facts_per_customer
from app.metrics.helpers import customers_with_activity
from app.metrics.history import BusinessHistory, DayView



PAYMENT_TABLE_COLUMNS = [
    'payment_health_score', 
    'payment_health_classification', 
    'success_rate_30d', 
    'success_rate_90d',
    'success_rate_lifetime', 
    'attempts_30d', 
    'failed_30d', 
    'soft_declines_30d', 
    'hard_declines_30d',
    'top_failure_reason', 
    'refunded_30d_usd', 
    'disputed_90d_count', 
    'fees_30d_usd', 
    'avg_days_to_payment',
    'first_attempt_pay_rate_90d', 
    'recovered_invoices_30d', 
    'recovered_amount_30d_usd'
]


@dataclass
class CustomerScores:
    """
    The customer tables for one day, each indexed by customer id (revenue_health, payment_health and churn_risk also carry account_id).
    """
    calculation_date: date
    day_view: DayView
    mrr: pd.DataFrame
    revenue_health: pd.DataFrame
    payment_health: pd.DataFrame
    churn_risk: pd.DataFrame



def calculate_customer_scores(
    history: BusinessHistory, 
    calculation_date: date, 
    config: dict, 
    day_view: Optional[DayView] = None

) -> CustomerScores:
    
    """
    Build every customer table for `calculation_date`. 
    Pass `day_view` to reuse one already built for that day.
    """
    
    day_view = day_view or history.on_day(calculation_date)
    customer_ids = customers_with_activity(day_view)
    
    mrr = mrr_per_customer(day_view, config)
    
    subscription_facts = subscription_facts_per_customer(day_view, customer_ids)
    payment_health = payment_health_per_customer(day_view, config, customer_ids)
    revenue_health = revenue_health_per_customer(
        day_view, 
        config, 
        customer_ids, 
        mrr, 
        subscription_facts, 
        payment_health['payment_health_score']
    )
    
    churn_risk = churn_risk_per_customer(
        config, customer_ids,
        mrr_usd=revenue_health['current_mrr_usd'], 
        subscription_facts=subscription_facts, 
        payment_health=payment_health,
        lifetime_revenue_usd=revenue_health['total_revenue_lifetime_usd'],
        lifetime_transaction_count=revenue_health['transaction_count_lifetime']
    )
    
    
    account_of_customer = day_view.customers.set_index('stripe_id')['account_id']
    
    for table in (revenue_health, payment_health, churn_risk):
        table['account_id'] = table.index.map(account_of_customer)
    
    payment_for_storage = payment_health[PAYMENT_TABLE_COLUMNS + ['account_id']].copy()
    
    
    return CustomerScores(
        calculation_date, 
        day_view, 
        mrr, 
        revenue_health, 
        payment_for_storage, 
        churn_risk
    )
