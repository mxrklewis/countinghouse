"""
Account level health: Customer snapshots grouped by Account ID.
"""

import numpy as np
import pandas as pd

from app.metrics.customer.customer_scores import CustomerScores
from app.metrics.helpers import (
    MONTHS_PER_YEAR, 
    divide_or_leave_blank, 
    label_by_threshold, 
    relative_change
)


SCORE_SCALE = 100                 # how strongly revenue momentum moves the momentum score
NO_PAYMENT_HISTORY_SCORE = 70     # payment component for an account with no charge attempts
NO_MOMENTUM_SCORE = 60            # momentum component for an account with no usable revenue momentum



def health_per_account(
    scores: CustomerScores, 
    cfg: dict

) -> pd.DataFrame:
    
    """
    One row per account. Customers without an account are left out.
    """
    
    account_cfg = cfg['account_health']
    
    customers = _customers_with_account(scores, cfg['portfolio']['at_risk_classes'])
   
    if customers.empty:
        return pd.DataFrame()
    
    
    customers['risk_times_mrr'] = customers['risk_score'].fillna(0) * customers['mrr']
    customers['at_risk_mrr'] = np.where(customers['is_at_risk'], customers['mrr'], 0.0)
    customers['days_since_last_success_if_paying'] = customers['days_since_last_success'].where(customers['is_paying'])
    
    
    by_account = customers.groupby('account_id')
    
    accounts = pd.DataFrame({
        'customer_count': by_account.size(),
        'active_customer_count': by_account['is_paying'].sum().astype(int),
        'mrr_usd': by_account['mrr'].sum(),
        'revenue_30d_usd': by_account['revenue_30d'].sum(),
        'prev_revenue_30d_usd': by_account['previous_revenue_30d'].sum(),
        'failed_payments_30d': by_account['failed_payments_30d'].sum().astype(int),
        'overdue_amount_usd': by_account['overdue_amount'].sum(),
        'max_customer_churn_score': by_account['risk_score'].max(),
        'at_risk_mrr_usd': by_account['at_risk_mrr'].sum(),
        'days_since_last_success': by_account['days_since_last_success_if_paying'].min(),
    })
    
    accounts['arr_usd'] = accounts['mrr_usd'] * MONTHS_PER_YEAR
    accounts['revenue_momentum'] = relative_change(accounts['revenue_30d_usd'], accounts['prev_revenue_30d_usd'])
    
    attempts = by_account['charge_attempts_30d'].sum()
    
    accounts['payment_success_rate_30d'] = divide_or_leave_blank(attempts - accounts['failed_payments_30d'], attempts)
    accounts['mrr_weighted_churn_score'] = divide_or_leave_blank(
                                by_account['risk_times_mrr'].sum(), accounts['mrr_usd']
                                ).fillna(accounts['max_customer_churn_score']).round(2)
   
    accounts['churn_risk_classification'] = label_by_threshold(accounts['mrr_weighted_churn_score'], cfg['risk']['classes'])
    
    _add_health_score(
        accounts, 
        account_cfg, 
        cfg['revenue_health']['momentum_neutral']
    )
    
    return accounts.reset_index()





def _customers_with_account(
    scores: CustomerScores, 
    at_risk_classes: list

) -> pd.DataFrame:
    
    """
    One row per customer that belongs to an account, with the few figures the account roll-up needs.
    """
    
    revenue, payment, risk = scores.revenue_health, scores.payment_health, scores.churn_risk
    
    return pd.DataFrame({
        'account_id': risk['account_id'],
        'mrr': revenue['current_mrr_usd'],
        'revenue_30d': revenue['total_revenue_30d_usd'],
        'previous_revenue_30d': revenue['prev_revenue_30d_usd'],
        'is_paying': revenue['current_mrr_usd'] > 0,
        'charge_attempts_30d': payment['attempts_30d'],
        'failed_payments_30d': payment['failed_30d'],
        'overdue_amount': risk['overdue_amount_usd'],
        'risk_score': risk['churn_risk_score'],
        'days_since_last_success': risk['days_since_last_success'],
        'is_at_risk': risk['churn_risk_classification'].isin(at_risk_classes),
    }).dropna(subset=['account_id'])




def _add_health_score(
    accounts: pd.DataFrame, 
    account_cfg: dict, 
    momentum_neutral: float

) -> None:
    
    """
    In place: health = weighted payment success, 
    revenue momentum and (100 - churn risk), with its label.
    """
    
    payment_part = (accounts['payment_success_rate_30d'] * SCORE_SCALE).fillna(NO_PAYMENT_HISTORY_SCORE)  
    momentum_part = (momentum_neutral + accounts['revenue_momentum'].clip(-1, 1) * SCORE_SCALE).clip(0, SCORE_SCALE).fillna(NO_MOMENTUM_SCORE)
    risk_part = (SCORE_SCALE - accounts['mrr_weighted_churn_score']).clip(0, SCORE_SCALE)
    
    
    weights = account_cfg['weights']
    
    accounts['health_score'] = (
        weights['payment'] * payment_part + weights['momentum'] * momentum_part + weights['risk'] * risk_part
    ).clip(0, SCORE_SCALE).round(2)
    
    
    accounts['health_classification'] = label_by_threshold(accounts['health_score'], account_cfg['classes'])
