"""
Stripe Table Columns
"""

CUSTOMER_COLUMNS = [
    'stripe_id', 
    'account_id', 
    'created_at', 
    'delinquent', 
    'has_default_payment_method'
]

CHARGE_COLUMNS = [
    'stripe_id', 
    'customer_stripe_id', 
    'amount_usd', 
    'amount_refunded_usd', 
    'fee_usd', 
    'status', 
    'disputed',
    'failure_code', 
    'decline_reason', 
    'card_exp_month', 
    'card_exp_year', 
    'created_at'
]

INVOICE_COLUMNS = [
    'stripe_id', 
    'customer_stripe_id', 
    'subscription_stripe_id', 
    'status', 
    'amount_due_usd', 
    'amount_paid_usd',
    'amount_remaining_usd', 
    'collection_method', 
    'attempt_count', 
    'due_date', 
    'finalized_at', 
    'paid_at', 
    'created_at'
]

SUBSCRIPTION_COLUMNS = [
    'stripe_id', 
    'customer_stripe_id', 
    'status', 
    'collection_method', 
    'start_date', 
    'current_period_start',
    'current_period_end', 
    'cancel_at_period_end', 
    'cancel_at', 
    'canceled_at', 
    'ended_at', 
    'cancel_reason',
    'trial_start', 
    'trial_end', 
    'has_payment_method', 
    'created_at'
]


SUBSCRIPTION_ITEM_COLUMNS = [
    'stripe_id', 
    'subscription_stripe_id', 
    'monthly_usd', 
    'fx_missing', 
    'billing_interval', 
    'interval_count'
]
