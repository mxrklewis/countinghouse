"""
Alert rules for one account
"""

from typing import Optional

from app.reporting.alerts.alert import MONTHS_PER_YEAR, Alert
from app.reporting.alerts.helpers.row import Row
from app.reporting.alerts.helpers.run import _run_rules


# thresholds

AT_RISK_MRR_ALERT_USD = 1000    # at-risk MRR across the account's customers
QUIET_DAYS = 45

ACCOUNT_PAYMENT_SUCCESS_RATE_FLOOR = 0.7
PAYMENT_TROUBLE_FAILURES = 3

ACCOUNT_REVENUE_DROP_MOMENTUM = -0.25   # revenue_momentum <= this, counts as a drop




def _display_name(account: Row):
    return account.get('account_name') or account.account_id



# account rules 

def account_revenue_at_risk(account: Row) -> Optional[Alert]:
    """
    $1,000 a month or more of at-risk MRR across the account's customers.
    """
    
    at_risk = account.at_risk_mrr_usd
    
    if at_risk >= AT_RISK_MRR_ALERT_USD:
        name = _display_name(account)
        return Alert(
            severity='high', category='churn_risk', impact='revenue_loss',
            
            message=f'{name} has ${at_risk:,.0f}/mo MRR at risk across its customers '
                    f'(health: {account.get('health_classification') or 'n/a'}).',
            
            amount_at_risk = at_risk * MONTHS_PER_YEAR,
            insight='Concentrated risk inside one account deserves a single owner and a single plan.',
            recommendation='Assign an owner and review every at-risk customer in this account together.'
        )



def account_gone_quiet(account: Row) -> Optional[Alert]:
    """
    Silent churn at account level: no payment for 45+ days on an account that still has active subscriptions.
    """
    days_since_last_success, mrr = account.days_since_last_success, account.mrr_usd
    
    if days_since_last_success >= QUIET_DAYS and mrr > 0:
        name = _display_name(account)
        return Alert(
            severity='high', category='churn_risk', impact='revenue_loss',
            
            message=f'{name} has not paid for {days_since_last_success:.0f} days despite ${mrr:,.0f}/mo of active subscriptions.',
            
            amount_at_risk = mrr * MONTHS_PER_YEAR,
            insight='No collected payment for this long on an active account means billing is broken or the account has left.',
            recommendation='Verify billing status for each customer in this account.'
        )



def account_payment_trouble(account: Row) -> Optional[Alert]:
    """
    Under 70% of payments succeed, with at least 3 failures in 30 days.
    """
    success_rate, failures = account.payment_success_rate_30d, account.failed_payments_30d
    
    if success_rate < ACCOUNT_PAYMENT_SUCCESS_RATE_FLOOR and failures >= PAYMENT_TROUBLE_FAILURES:
        name = _display_name(account)
        return Alert(
            severity='medium', category='payment_risk', impact='revenue_retention',
            
            message=f'{name} payment success rate is {success_rate * 100:.0f}% ({failures:.0f} failures in 30 days).',
            
            amount_at_risk = account.mrr_usd * MONTHS_PER_YEAR,
            insight='Low success rates across several customers in one account often point to one shared funding source.',
            recommendation="Contact the account's billing owner, not each individual customer."
        )



def account_revenue_declining(account: Row) -> Optional[Alert]:
    """
    Payments are down 25% or more compared with the previous 30 days.
    """
    momentum = account.revenue_momentum
    
    if momentum <= ACCOUNT_REVENUE_DROP_MOMENTUM and account.mrr_usd > 0:
        name = _display_name(account)
        return Alert(
            severity='medium', category='revenue_decline', impact='revenue_loss',
            
            message=f'{name} revenue is down {momentum * 100:.0f}% vs the previous 30 days.',
            
            amount_at_risk = account.prev_revenue_30d_usd - account.revenue_30d_usd,
            insight='Account level decline can hide behind stable individual customers when seats move.',
            recommendation='Review seat and plan changes across the account.'
        )



ACCOUNT_RULES = [
    account_revenue_at_risk,
    account_gone_quiet,
    account_payment_trouble,
    account_revenue_declining,
]



def account_alerts(snapshot: dict) -> list[dict]:
    return _run_rules(
        ACCOUNT_RULES,
        snapshot, 
        'account', 
        str(snapshot['account_id'])
    )
