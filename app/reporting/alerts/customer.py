"""
Alert rules for one customer
"""

from typing import Optional

from app.reporting.alerts.alert import MONTHS_PER_YEAR, Alert
from app.reporting.alerts.helpers.row import Row
from app.reporting.alerts.helpers.run import _run_rules



# thresholds

PAYMENT_CRISIS_FAILURES = 3    # failed payments in a row
CARD_EXPIRY_WARNING_DAYS = 30
OVERDUE_AMOUNT_SEVERE_USD = 500

OVERDUE_DAYS_SEVERE = 30
TRIAL_ENDING_DAYS = 5
CUSTOMER_REVENUE_DROP_MOMENTUM = -0.3  # revenue_momentum at or below this counts as a drop




# customer rules

def payment_crisis(customer: Row) -> Optional[Alert]:
    """
    Three or more failed payments in a row on a paying customer.
    """
    failures, mrr = customer.consecutive_payment_failures, customer.mrr_usd
    
    if failures >= PAYMENT_CRISIS_FAILURES and mrr > 0:
        return Alert(
            severity='critical', category='payment_risk', impact='revenue_loss',
           
            message=f'{customer.customer_stripe_id} PAYMENT CRISIS: {failures:.0f} failed payments in a row. '
                    f'${mrr:,.0f}/mo (${mrr * MONTHS_PER_YEAR:,.0f}/yr) at immediate risk.',
            
            amount_at_risk = mrr * MONTHS_PER_YEAR,
            insight='Repeated failures usually mean a dead card, insufficient funds or a bank block. The customer is likely unaware.',
            recommendation='Contact the customer today with a payment-update link. Pause further automatic retries once they respond.'
        )



def card_expired_active(customer: Row) -> Optional[Alert]:
    """
    The card on file has expired and the customer is still on a paid plan.
    """
    mrr = customer.mrr_usd
    
    if customer.card_expired and mrr > 0:
        return Alert(
            severity='critical', category='payment_risk', impact='revenue_loss',
            
            message=f'{customer.customer_stripe_id} has an EXPIRED card on an active plan (${mrr:,.0f}/mo).',
            
            amount_at_risk = mrr * MONTHS_PER_YEAR,
            insight='The next renewal will fail unless the payment method is replaced.',
            recommendation='Send a card-update request before the next billing date.'
        )



def card_expiring_high_value(customer: Row) -> Optional[Alert]:
    """
    A high-value customer's card expires within 30 days.
    """
    days_until_expiry, mrr = customer.days_until_card_expiry, customer.mrr_usd 
   
    if customer.is_high_value_customer and 0 <= days_until_expiry <= CARD_EXPIRY_WARNING_DAYS:
        return Alert(
            severity='high', category='payment_risk', impact='revenue_retention',
            
            message=f'{customer.customer_stripe_id} (${mrr:,.0f}/mo, top customer) has a card expiring in {days_until_expiry:.0f} days.',
            
            amount_at_risk = mrr * MONTHS_PER_YEAR,
            insight='High value customers lost to expired cards are the cheapest churn to prevent.',
            recommendation='Trigger a proactive card-update email and a personal note from the account owner.'
        )



def overdue_invoices_severe(customer: Row) -> Optional[Alert]:
    """
    At least $500 overdue, or something overdue for 30+ days.
    """
    overdue, oldest_days = customer.overdue_amount_usd, customer.max_overdue_days
    
    if overdue >= OVERDUE_AMOUNT_SEVERE_USD or oldest_days >= OVERDUE_DAYS_SEVERE:
        return Alert(
            severity='high', category='collections', impact='revenue_loss',
            
            message=f'{customer.customer_stripe_id} has ${overdue:,.0f} overdue across {customer.overdue_invoice_count:.0f} '
                    f'invoice(s), oldest {oldest_days:.0f} days.',
            
            amount_at_risk = overdue,
            insight='Invoices overdue for 30+ days convert to bad debt far more often than newer ones.',
            recommendation='Escalate collections: personal outreach, then service limits per your dunning policy.'
        )



def cancellation_pending_high_value(customer: Row) -> Optional[Alert]:
    """
    A high-value customer has scheduled a cancellation.
    """
    mrr = customer.mrr_usd
    
    if customer.has_cancellation_pending and customer.is_high_value_customer:
        return Alert(
            severity='high', category='churn_risk', impact='revenue_loss',
            
            message=f'{customer.customer_stripe_id} (${mrr:,.0f}/mo) has a cancellation pending, '
                    f'ends in {customer.days_until_cancellation:.0f} days.',
            
            amount_at_risk = mrr * MONTHS_PER_YEAR,
            insight='Pending cancellations can still be reversed until the period ends.',
            recommendation='Reach out before the end date with a retention offer or a pause option.'
        )



def cancellation_pending(customer: Row) -> Optional[Alert]:
    """
    A customer who is not a high-value customer has scheduled a cancellation.
    """
    mrr = customer.mrr_usd
    
    if customer.has_cancellation_pending and not customer.is_high_value_customer and mrr > 0:
        return Alert(
            severity='medium', category='churn_risk', impact='revenue_loss',
            
            message=f'{customer.customer_stripe_id} scheduled a cancellation (${mrr:,.0f}/mo).',
            
            amount_at_risk = mrr * MONTHS_PER_YEAR,
            insight='Voluntary churn. Exit feedback is the most valuable data you will get.',
            recommendation='Send an automated win-back / feedback flow before the period ends.'
        )



def silent_churn(customer: Row) -> Optional[Alert]:
    """
    Silent churn: the subscription is active but no payment has come in for a long time.
    """
    if customer.is_silent_churn:
        return Alert(
            severity='high', category='churn_risk', impact='revenue_loss',
            
            message=f'{customer.customer_stripe_id} looks like SILENT CHURN: subscription active but no successful '
                    f'payment for {customer.days_since_last_success:.0f} days.',
            
            amount_at_risk = customer.mrr_usd * MONTHS_PER_YEAR,
            insight='Active subscription with no money collected usually means failed collection, 100% credits or an abandoned account.',
            recommendation='Check invoices and payment method for this customer and confirm they are still being billed.'
        )



def trial_ending_no_payment_method(customer: Row) -> Optional[Alert]:
    """
    A trial ends within 5 days and there is no card on file.
    """
    days_left = customer.days_until_trial_end
    
    if customer.trial_without_payment_method and days_left <= TRIAL_ENDING_DAYS:
        return Alert(
            severity='high', category='conversion', impact='revenue_expansion',
            
            message=f'{customer.customer_stripe_id} trial ends in {days_left:.0f} days and there is no payment method on file.',
            
            amount_at_risk = customer.mrr_usd * MONTHS_PER_YEAR,
            insight='Trials without a payment method rarely convert on their own.',
            recommendation='Prompt the customer to add a payment method before the trial ends.'
        )



def dispute_activity(customer: Row) -> Optional[Alert]:
    """
    At least one disputed payment in the last 90 days.
    """
    disputes = customer.disputed_90d_count
    
    if disputes >= 1:
        return Alert(
            severity='high', category='disputes', impact='revenue_loss',
            
            message=f'{customer.customer_stripe_id} had {disputes:.0f} disputed payment(s) in the last 90 days.',
            
            amount_at_risk = customer.mrr_usd * MONTHS_PER_YEAR,
            insight='Disputes cost the payment plus a fee and count against your dispute rate.',
            recommendation='Submit evidence and review the customer relationship before the next charge.'
        )



def past_due_subscription(customer: Row) -> Optional[Alert]:
    """
    Past due, but not yet failing repeatedly (that case is payment_crisis).
    """
    mrr = customer.mrr_usd
    
    if customer.subscription_past_due and customer.consecutive_payment_failures < PAYMENT_CRISIS_FAILURES:
        return Alert(
            severity='medium', category='payment_risk', impact='revenue_retention',
            
            message=f'{customer.customer_stripe_id} subscription is past due (${mrr:,.0f}/mo).',
            
            amount_at_risk = mrr * MONTHS_PER_YEAR,
            insight='Smart retries recover a large share of past due subscriptions within days.',
            recommendation='Make sure dunning emails are on and watch this account for 3+ failures.'
        )



def revenue_declining(customer: Row) -> Optional[Alert]:
    """
    Payments are down 30% or more compared with the previous 30 days.
    """
    
    momentum = customer.revenue_momentum
    
    if momentum <= CUSTOMER_REVENUE_DROP_MOMENTUM and customer.mrr_usd > 0 and customer.sufficient_history:
        return Alert(
            severity='medium', category='revenue_decline', impact='revenue_loss',
            
            message=f'{customer.customer_stripe_id} revenue down {momentum * 100:.0f}% vs the previous 30 days.',
            
            amount_at_risk=customer.prev_revenue_30d_usd - customer.total_revenue_30d_usd,
            insight='A falling payment trend on an active plan often signals reduced usage or partial churn.',
            recommendation='Review usage and plan fit with the customer.'
        )




CUSTOMER_RULES = [
    payment_crisis,
    card_expired_active,
    card_expiring_high_value,
    overdue_invoices_severe,
    cancellation_pending_high_value,
    cancellation_pending,
    silent_churn,
    trial_ending_no_payment_method,
    dispute_activity,
    past_due_subscription,
    revenue_declining,
]



def customer_alerts(snapshot: dict) -> list[dict]:
    return _run_rules(
        CUSTOMER_RULES, 
        snapshot, 
        'customer', 
        str(snapshot['customer_stripe_id'])
    )
