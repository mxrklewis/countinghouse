"""
Alert rules for the Tenant (the whole organization)
"""

from typing import Optional

from app.reporting.alerts.alert import Alert
from app.reporting.alerts.helpers.row import Row
from app.reporting.alerts.helpers.run import _run_rules



# thresholds

NRR_FLOOR = 1.0                        # net revenue retention, 30 day
GRR_FLOOR = 0.95                       # gross revenue retention, 30 day

INVOLUNTARY_CHURN_SHARE_LIMIT = 0.4
EXPIRING_CARD_SHARE_LIMIT = 0.05      # share of MRR on cards expiring within 30 days
TOP10_SHARE_LIMIT = 0.5

PORTFOLIO_PAYMENT_SUCCESS_RATE_FLOOR = 0.9
DISPUTE_RATE_LIMIT = 0.01
MRR_GROWTH_GOOD = 0.05




# portfolio rules

def nrr_below_100(portfolio: Row) -> Optional[Alert]:
    """
    Net revenue retention under 100%.
    """
    nrr = portfolio.nrr_30d
    
    if nrr < NRR_FLOOR:
        return Alert(
            severity='high', category='retention', impact='revenue_loss',
            
            message=f'Net revenue retention is {nrr * 100:.1f}% (30 day). '
                    'Existing customers are shrinking revenue faster than they expand it.',
           
            recommendation='Split churn from contraction in the MRR movements chart and fix the larger side first.'
        )



def grr_low(portfolio: Row) -> Optional[Alert]:
    """
    Gross revenue retention under 95%.
    """
    grr = portfolio.grr_30d
    if grr < GRR_FLOOR:
        return Alert(
            severity='high', category='retention', impact='revenue_loss',
            
            message=f'Gross revenue retention is {grr * 100:.1f}% (30 day), below the 95% line most subscription businesses aim for.',
            
            recommendation='Review the churn and contraction drivers listed in the churn risk report.'
        )



def involuntary_churn_dominant(portfolio: Row) -> Optional[Alert]:
    """
    40% or more of churned customers left because their payments failed.
    """
    share = portfolio.involuntary_churn_share_30d
    
    if share >= INVOLUNTARY_CHURN_SHARE_LIMIT:
        return Alert(
            severity='high', category='payment_risk', impact='revenue_loss',
            
            message=f'{share * 100:.0f}% of churned customers left because of failed payments, not by choice.',
            
            insight='This is the most recoverable kind of churn.',
            recommendation='Tune retries, card-updater and dunning emails before spending on retention offers.'
        )



def expiring_cards_exposure(portfolio: Row) -> Optional[Alert]:
    """
    5% or more of MRR sits on cards that expire within 30 days.
    """
    expiring, mrr = portfolio.expiring_card_mrr_30d_usd, portfolio.mrr_usd
    
    if mrr > 0 and expiring >= EXPIRING_CARD_SHARE_LIMIT * mrr:
        return Alert(
            severity='medium', category='payment_risk', impact='revenue_retention',
            
            message=f'${expiring:,.0f}/mo of MRR is on cards expiring in the next 30 days ({expiring / mrr * 100:.1f}% of MRR).',
            recommendation='Run a card-update campaign now. Expiry is predictable churn.'
        )



def revenue_concentration(portfolio: Row) -> Optional[Alert]:
    """
    The 10 biggest customers are half of MRR or more.
    """
    share = portfolio.top10_mrr_share
    
    if share >= TOP10_SHARE_LIMIT:
        return Alert(
            severity='medium', category='concentration', impact='revenue_loss',
            
            message=f'The top 10 customers make up {share * 100:.0f}% of MRR.',
            insight='Losing one or two of them would move the whole business.',
            recommendation='Add account-level monitoring for these customers and diversify new business.'
        )



def payment_success_low(portfolio: Row) -> Optional[Alert]:
    """
    Under 90% of payments succeeded in the last 30 days.
    """
    rate = portfolio.payment_success_rate_30d
    
    if rate < PORTFOLIO_PAYMENT_SUCCESS_RATE_FLOOR:
        return Alert(
            severity='high', category='payment_risk', impact='revenue_loss',
            
            message=f'Payment success rate is {rate * 100:.1f}% over 30 days.',
            recommendation='Break failures down by decline reason and card country in the payment health report.'
        )
    


def dispute_rate_high(portfolio: Row) -> Optional[Alert]:
    """
    1% or more of payments were disputed in the last 90 days.
    """
    rate = portfolio.dispute_rate_90d
    
    if rate >= DISPUTE_RATE_LIMIT:
        return Alert(
            severity='high', category='disputes', impact='revenue_loss',
            
            message=f'Dispute rate is {rate * 100:.2f}% of payments (90 day). Card networks start to warn near 0.75-1%.',
            recommendation='Review the disputed customers and tighten your evidence process.'
        )



def mrr_growth_positive(portfolio: Row) -> Optional[Alert]:
    """
    Good news: MRR grew 5% or more in 30 days.
    """
    growth = portfolio.mrr_change_30d_pct
    
    if growth >= MRR_GROWTH_GOOD:
        return Alert(
            severity='info', category='growth', impact='revenue_expansion',
            
            message=f'MRR grew {growth * 100:.1f}% over the last 30 days.',
            recommendation='Check which cohort and plan drove it and double down.'
        )



PORTFOLIO_RULES = [
    nrr_below_100,
    grr_low,
    involuntary_churn_dominant,
    expiring_cards_exposure,
    revenue_concentration,
    payment_success_low,
    dispute_rate_high,
    mrr_growth_positive,
]



def portfolio_alerts(snapshot: dict) -> list[dict]:
    return _run_rules(
        PORTFOLIO_RULES, 
        snapshot, 
        'portfolio', 
        'portfolio'
    )
