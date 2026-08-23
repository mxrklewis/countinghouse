"""
Rule-based churn risk per customer (0-100)

Customers with no live subscription score 0 and are labelled 'inactive'.
"""

from operator import itemgetter

import numpy as np
import pandas as pd

from app.metrics.helpers import CUSTOMER_ID, DAYS_PER_MONTH, label_by_threshold


# component name -> the output column that holds its score
RISK_COMPONENT_COLUMNS = {
    'payment_failure': 'payment_failure_risk_score',
    'card_expiry': 'card_expiry_risk_score',
    'cancellation': 'cancellation_risk_score',
    'subscription_status': 'subscription_status_risk_score',
    'dunning': 'dunning_risk_score',
    'silent': 'silent_churn_score',
}


# component name -> the label shown as the customer's main risk driver
RISK_DRIVER_LABELS = {
    'payment_failure': 'payment_failures',
    'card_expiry': 'card_expiry',
    'cancellation': 'cancellation_pending',
    'subscription_status': 'subscription_status',
    'dunning': 'overdue_invoices',
    'silent': 'silent_churn',
}



PAYMENT_HEALTH_COLUMNS_COPIED = [
    'consecutive_payment_failures', 
    'days_since_last_failed_payment', 
    'days_since_last_success', 
    'days_until_card_expiry',
    'card_expired', 
    'overdue_invoice_count', 
    'overdue_amount_usd', 
    'max_overdue_days', 
    'dunning_attempt_count'
]

SUBSCRIPTION_COLUMNS_COPIED = [
    'subscription_past_due', 
    'subscription_paused', 
    'has_cancellation_pending', 
    'days_since_cancel_clicked',
    'days_until_cancellation', 
    'is_in_trial', 
    'days_until_trial_end', 
    'trial_without_payment_method'
]





def churn_risk_per_customer(
    config: dict, 
    customer_ids: pd.Index, 
    mrr_usd: pd.Series, 
    subscription_facts: pd.DataFrame, 
    payment_health: pd.DataFrame,
    lifetime_revenue_usd: pd.Series, 
    lifetime_transaction_count: pd.Series

) -> pd.DataFrame:
    
    """
    One row of :
    risk scores, a risk label and the main risk driver for each customer.
    """
    
    risk_config = config['risk']
    
    risk = pd.DataFrame(index=customer_ids)
    risk.index.name = CUSTOMER_ID
    
    is_live = subscription_facts['has_active_subscription'].astype(bool)
    
    
    risk['payment_failure_risk_score'] = _payment_failure_risk(payment_health, risk_config)
    risk['card_expiry_risk_score'] = _card_expiry_risk(payment_health['days_until_card_expiry'], config['cards']['expiry_bands'])
    risk['cancellation_risk_score'] = _cancellation_risk(subscription_facts, risk_config, customer_ids)
   
    risk['subscription_status_risk_score'] = subscription_facts['worst_status'].map(risk_config['status_scores']).fillna(0.0).astype(float)
    
    risk['dunning_risk_score'] = _dunning_risk(payment_health, risk_config['dunning'])
    
    is_silent = _is_silent_churn(subscription_facts, payment_health, mrr_usd, lifetime_transaction_count, is_live, risk_config['silent_churn'])
    risk['is_silent_churn'] = is_silent
    risk['silent_churn_score'] = np.where(is_silent, risk_config['silent_churn']['score'], 0.0)
    
    
    _add_overall_risk(risk, risk_config, is_live)
    _copy_fields_for_reports(
        risk, 
        mrr_usd, 
        lifetime_revenue_usd, 
        payment_health, 
        subscription_facts, 
        customer_ids
    )
    _flag_high_value_customers(risk, config['high_value'])
    
    
    return risk






def _payment_failure_risk(
    payment_health: pd.DataFrame, 
    risk_config: dict

) -> pd.Series:
    
    """
    Points per consecutive failure and per failure in the last 30 days
        Bonus if the latest failure is recent
    """
    
    points = (payment_health['consecutive_payment_failures'] * risk_config['per_consecutive_failure']
              + 
              payment_health['failed_30d'] * risk_config['per_failed_30d'])
    
    failed_recently = payment_health['days_since_last_failed_payment'].between(0, risk_config['recent_failure_days'])
   
    bonus = np.where(failed_recently & 
                     (payment_health['consecutive_payment_failures'] > 0), risk_config['recent_failure_bonus'], 0)
    
    return (points + bonus).clip(0, 100)




def _card_expiry_risk(
    days_until_expiry: pd.Series, 
    bands: list[dict]

) -> pd.Series:
    
    """
    The score of the tightest band (smallest `max_days`) the card falls into
    """
    scores = pd.Series(0.0, index=days_until_expiry.index)
    
    already_scored = pd.Series(False, index=days_until_expiry.index)
    
    for band in sorted(bands, key=itemgetter('max_days')):
        in_band = days_until_expiry.notna() & ~already_scored & (days_until_expiry <= band['max_days'])
       
        scores[in_band] = band['score']
        already_scored |= in_band
    
    return scores



def _cancellation_risk(
    subscription_facts: pd.DataFrame, 
    risk_config: dict, 
    customer_ids: pd.Index

) -> pd.Series:
    
    """
    A fixed score for a pending cancellation.
    """
    scores = pd.Series(0.0, index=customer_ids)
    
    pending = subscription_facts['has_cancellation_pending'].astype(bool)
    scores[pending] = risk_config['cancellation_pending_score']
    
    imminent = pending & (subscription_facts['days_until_cancellation'] <= risk_config['cancellation_imminent_days'])
    scores[imminent] = risk_config['cancellation_imminent_score']
    
    return scores



def _dunning_risk(
    payment_health: pd.DataFrame, 
    dunning_config: dict

) -> pd.Series:
    
    """
    Points:
    per overdue invoice, per day overdue (capped) and per collection attempt. 
    """
    
    return (
        payment_health['overdue_invoice_count'] * dunning_config['per_overdue_invoice']
        + 
        np.minimum(payment_health['max_overdue_days'].fillna(0), dunning_config['overdue_day_cap']) * dunning_config['per_overdue_day']
        + 
        payment_health['dunning_attempt_count'] * dunning_config['per_attempt']
    ).clip(0, 100)



def _is_silent_churn(
    subscription_facts: pd.DataFrame, 
    payment_health: pd.DataFrame, 
    mrr_usd: pd.Series, 
    lifetime_transaction_count: pd.Series,
    is_live: pd.Series, 
    silent_config: dict

) -> pd.Series:
    
    """
    True for:
    A paying, automatically-charged customer (not on trial) whose last success is older than expected.
    """
    
    allowed_gap_days = np.maximum(
        silent_config['min_days'], silent_config['period_multiplier'] * subscription_facts['billing_period_days'].fillna(DAYS_PER_MONTH))
    
    return (
        is_live & (mrr_usd > 0) & (lifetime_transaction_count > 0)
        & (subscription_facts['primary_collection_method'] == 'charge_automatically')
        & (payment_health['days_since_last_success'] > allowed_gap_days)
        & ~subscription_facts['is_in_trial'].astype(bool)
    )



def _add_overall_risk(
    risk: pd.DataFrame, 
    risk_config: dict, 
    is_live: pd.Series

):
    
    """
    The combined score, its label, and the primary risk driver
    """
    
    weights = risk_config['weights']
   
    components = pd.concat({
                    name: risk[column] 
                    for name, column in RISK_COMPONENT_COLUMNS.items()
                }, axis=1)
    
    weighted = sum(
                    weights[name] * components[name] 
                    for name in RISK_COMPONENT_COLUMNS
                )
    
    worst = components.max(axis=1)
    score = np.maximum(weighted, risk_config['max_floor_factor'] * worst).clip(0, 100)
    
    risk['churn_risk_score'] = np.where(is_live, score, 0.0).round(2)
    risk['churn_risk_classification'] = label_by_threshold(risk['churn_risk_score'], risk_config['classes'])
    
    risk.loc[~is_live, 'churn_risk_classification'] = 'inactive'
    
    strongest = components.idxmax(axis=1).map(RISK_DRIVER_LABELS)
    risk['primary_risk_driver'] = np.where((worst > 0) & is_live, strongest, None)





def _copy_fields_for_reports(
    risk: pd.DataFrame, 
    mrr_usd: pd.Series, 
    lifetime_revenue_usd: pd.Series, 
    payment_health: pd.DataFrame,
    subscription_facts: pd.DataFrame, 
    customer_ids: pd.Index

) -> None:
    
    risk['mrr_usd'] = mrr_usd.reindex(customer_ids).fillna(0.0)
    
    risk['lifetime_value_usd'] = lifetime_revenue_usd.reindex(customer_ids).fillna(0.0)
    
    for column in PAYMENT_HEALTH_COLUMNS_COPIED:
        risk[column] = payment_health[column]
    
    
    risk['total_failed_payments_30d'] = payment_health['failed_30d']
    
    for column in SUBSCRIPTION_COLUMNS_COPIED:
        risk[column] = subscription_facts[column]



def _flag_high_value_customers(
    risk: pd.DataFrame, 
    high_value_config: dict

):
    
    """
    A customer is high value when their MRR reaches the larger of,
        the configured minimum and the configured percentile of paying customers.
    """
    
    paying_mrr = risk.loc[risk['mrr_usd'] > 0, 'mrr_usd']
    
    minimum = high_value_config['min_mrr_usd']
    threshold = max(
        minimum, 
        paying_mrr.quantile(high_value_config['percentile'])
    ) if len(paying_mrr) else minimum
    
    risk['is_high_value_customer'] = risk['mrr_usd'] >= threshold
