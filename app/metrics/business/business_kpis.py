"""
The business's portfolio level KPIs for one calculation date 
"""

from datetime import timedelta
from typing import Optional

import numpy as np
import pandas as pd

from app.metrics.business.mrr_changes import mrr_changes_between_dates, revenue_retention
from app.metrics.customer.customer_scores import CustomerScores
from app.metrics.helpers import (
    LONG_WINDOW_DAYS, 
    MONTHS_PER_YEAR, 
    SHORT_WINDOW_DAYS, 
    rows_in_last_days
)


INVOLUNTARY_CANCEL_REASONS = [  # not the customer's choice
    'payment_failed', 
    'payment_disputed'
]   


def calculate_business_kpis(
    scores: CustomerScores, 
    mrr_before_window: pd.Series, 
    first_subscription_start: pd.Series, 
    config: dict
    
) -> dict:
    
    """
    About 2O KPIs as a dict

    `mrr_before_window` is MRR by customer at the start of the retention window (`nrr_window_days` ago).
    Ratios whose denominator is zero or unknown are None. The `_30d` / `_90d` in key names are fixed labels,
    except the retention keys, which use the configured `nrr_window_days`.
    """
    
    portfolio_config = config['portfolio']
    
    day, day_view = scores.calculation_date, scores.day_view
    window_days = portfolio_config['nrr_window_days']
    
    mrr_now = scores.mrr['mrr_usd']
    paying = mrr_now[mrr_now > 0]
    
    retention = revenue_retention(mrr_before_window, mrr_now)
    changes = mrr_changes_between_dates(mrr_before_window, mrr_now, first_subscription_start, day - timedelta(days=window_days - 1))
    growth = changes['new_mrr_usd'] + changes['expansion_mrr_usd'] + changes['reactivation_mrr_usd']
    shrinkage = changes['contraction_mrr_usd'] + changes['churned_mrr_usd']
    
    
    charges = day_view.charges
    
    last_30_days = rows_in_last_days(charges, 'created_at', day_view.cutoff, SHORT_WINDOW_DAYS)
    last_90_days = rows_in_last_days(charges, 'created_at', day_view.cutoff, LONG_WINDOW_DAYS)
    
    attempts = last_30_days[last_30_days['status'].isin(['succeeded', 'failed'])]
    
    succeeded_30d = last_30_days[last_30_days['status'] == 'succeeded']
    succeeded_90d = last_90_days[last_90_days['status'] == 'succeeded']
    gross_30d = succeeded_30d['amount_usd'].sum()
    
    
    payment, risk = scores.payment_health, scores.churn_risk
    recovered_count = int(payment['recovered_invoices_30d'].sum())
    overdue_count = int(risk['overdue_invoice_count'].sum())
    
    
    return {
        'mrr_usd': float(mrr_now.sum()),
        'arr_usd': float(mrr_now.sum() * MONTHS_PER_YEAR),
        'active_customers': int(len(paying)),
        'arpa_usd': _ratio_or_none(mrr_now.sum(), len(paying)),      # average revenue per paying account
        'nrr_30d': _nan_to_none(retention['nrr']),
        'grr_30d': _nan_to_none(retention['grr']),
        'logo_churn_30d': _nan_to_none(retention['logo_churn']),
        'quick_ratio_30d': _ratio_or_none(growth, shrinkage),
        'involuntary_churn_share_30d': _involuntary_churn_share(day_view, changes['_churn_ids'], window_days),
        'top10_mrr_share': _ratio_or_none(paying.nlargest(portfolio_config['top_n_concentration']).sum(), paying.sum()) if len(paying) else None,
        'payment_success_rate_30d': _ratio_or_none((attempts['status'] == 'succeeded').sum(), len(attempts)),
        'refund_rate_30d': _ratio_or_none(succeeded_30d['amount_refunded_usd'].sum(), gross_30d),
        'dispute_rate_90d': _ratio_or_none(int(succeeded_90d['disputed'].sum()), len(succeeded_90d)),
        'fee_rate_30d': _ratio_or_none(succeeded_30d['fee_usd'].sum(), gross_30d),
        'recovered_amount_30d_usd': float(payment['recovered_amount_30d_usd'].sum()),
        'recovery_rate_30d': _ratio_or_none(recovered_count, recovered_count + overdue_count),
        'at_risk_mrr_usd': float(_at_risk_mrr(risk, portfolio_config['at_risk_classes'])),
        'expiring_card_mrr_30d_usd': float(_expiring_card_mrr(risk, portfolio_config['expiring_card_days'])),
        'overdue_amount_usd': float(risk['overdue_amount_usd'].sum()),
        'trialing_customers': int(risk['is_in_trial'].sum()),
        'fx_missing_items': int(scores.mrr['fx_missing_items'].sum()),
    }




def _ratio_or_none(
    numerator, 
    denominator

):
    
    """None when the denominator is zero or NaN."""
    return float(numerator / denominator) if denominator and not np.isnan(denominator) else None


def _nan_to_none(value: float):
    return None if np.isnan(value) else value



def _involuntary_churn_share(
    day_view, 
    churned_ids: list, 
    window_days: int

) -> Optional[float]:
    
    """
    Of the customers who churned, 
        this is the share whose subscription ended because a payment failed or was disputed.
    """
    
    churned = set(churned_ids)
    
    if not churned:
        return None
    
    
    subscriptions = day_view.subscriptions
    ended = subscriptions[
        subscriptions['customer_stripe_id'].isin(churned)
        & subscriptions['ended_at'].notna()
        & (subscriptions['ended_at'] >= day_view.cutoff - pd.Timedelta(days=window_days))
    ]
    
    involuntary = ended[ended['cancel_reason'].isin(INVOLUNTARY_CANCEL_REASONS)]['customer_stripe_id'].nunique()
    
    return involuntary / len(churned)



def _at_risk_mrr(
    risk: pd.DataFrame, 
    at_risk_classes: list

) -> float:
    
    """ Total MRR of customers whose churn risk is high """
    return risk.loc[risk['churn_risk_classification'].isin(at_risk_classes), 'mrr_usd'].sum()


def _expiring_card_mrr(
    risk: pd.DataFrame, 
    within_days: int

) -> float:
    
    """ Total MRR of paying customers whose card expires within X days (cards already expired are included)."""
    
    expiring = (risk['mrr_usd'] > 0) & risk['days_until_card_expiry'].notna() & (risk['days_until_card_expiry'] <= within_days)
    return risk.loc[expiring, 'mrr_usd'].sum()
