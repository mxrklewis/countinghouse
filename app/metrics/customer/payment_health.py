"""
Payment health per customer (point in time)

How reliably they pay, and what is going wrong when they don't.

'charge attempt' = a card charge whose status is in config['payments']['attempt_statuses'].
'invoice attempt' = Stripe's own count of collection tries on an invoice (`attempt_count`).
"""

import numpy as np
import pandas as pd

from app.metrics.helpers import (
    CUSTOMER_ID, 
    LONG_WINDOW_DAYS, 
    SECONDS_PER_DAY, 
    SHORT_WINDOW_DAYS, 
    count_per_customer, 
    days_since, 
    label_by_threshold, 
    rows_in_last_days, 
    sum_per_customer
)
from app.metrics.history import DayView



def payment_health_per_customer(
    day_view: DayView, 
    config: dict, 
    customer_ids: pd.Index
    
) -> pd.DataFrame:
    
    """
    One row of payment facts and a health score for each customer.
    """
    
    payments_config, health_config = config['payments'], config['payment_health']
    
    cutoff = day_view.cutoff
    health = pd.DataFrame(index=customer_ids)
    health.index.name = CUSTOMER_ID
    
    charges = day_view.charges
    
    succeeded = charges[charges['status'] == 'succeeded']
    charge_attempts = charges[charges['status'].isin(payments_config['attempt_statuses'])]
    
    attempts_30d = rows_in_last_days(charge_attempts, 'created_at', cutoff, SHORT_WINDOW_DAYS)
    attempts_90d = rows_in_last_days(charge_attempts, 'created_at', cutoff, LONG_WINDOW_DAYS)
    
    
    health['success_rate_30d'] = _success_rate_per_customer(attempts_30d).reindex(customer_ids)
    health['success_rate_90d'] = _success_rate_per_customer(attempts_90d).reindex(customer_ids)
    health['success_rate_lifetime'] = _success_rate_per_customer(charge_attempts).reindex(customer_ids)
    health['attempts_30d'] = count_per_customer(attempts_30d, customer_ids)
    
    
    _add_failure_facts(health, attempts_30d, payments_config)
    _add_consecutive_failures(health, charge_attempts)
    _add_recency_facts(health, charge_attempts, succeeded, day_view.calculation_date)
    
    health['days_until_card_expiry'] = days_until_card_expires(day_view, customer_ids)
    health['card_expired'] = health['days_until_card_expiry'] < 0
   
    _add_refund_dispute_fee_facts(health, succeeded, cutoff)
    _add_invoice_facts(health, day_view.invoices, cutoff)
    
    _add_health_score(health, health_config)
    
    return health




def days_until_card_expires(
    day_view: DayView, 
    customer_ids: pd.Index

):
    
    charges = day_view.charges
    
    with_card = charges[
        (charges['status'] == 'succeeded') 
        & charges['card_exp_year'].notna() 
        & charges['card_exp_month'].notna()
    ]
    
    
    if with_card.empty:
        return pd.Series(np.nan, index=customer_ids)
    
    
    latest = with_card.sort_values('created_at'
                        ).drop_duplicates(CUSTOMER_ID, keep='last'
                        ).set_index(CUSTOMER_ID)
    
    first_of_month = pd.to_datetime({
            'year': latest['card_exp_year'].astype(int), 
            'month': latest['card_exp_month'].astype(int), 
            'day': 1
        },
        
        errors='coerce',
    )
    
    expires_on = (first_of_month + pd.offsets.MonthEnd(0)).dt.tz_localize('UTC')
    days = (expires_on - pd.Timestamp(day_view.calculation_date, tz='UTC')).dt.days
    
    return pd.Series(customer_ids.map(days), index=customer_ids)






def _success_rate_per_customer(attempts: pd.DataFrame) -> pd.Series:
    """
    Share of each customer's attempts that succeeded (0 to 1)
    """
    
    if attempts.empty:
        return pd.Series(dtype='float64')
    
    total = attempts.groupby(CUSTOMER_ID).size()
    
    succeeded = attempts[attempts['status'] == 'succeeded'
                        ].groupby(CUSTOMER_ID).size().reindex(total.index).fillna(0)
    
    
    return succeeded / total




def _add_failure_facts(
    health: pd.DataFrame, 
    attempts_30d: pd.DataFrame, 
    payments_config: dict

):
    
    """
    Failed charges in the last 30 days

    split into soft / hard declines, and each customer's most common reason.
    """
    customer_ids = health.index
    
    failures = attempts_30d[attempts_30d['status'] == 'failed'].copy()
    health['failed_30d'] = count_per_customer(failures, customer_ids)
    
    failures['reason'] = failures['decline_reason'].fillna(failures['failure_code']).fillna('unknown')
    
    soft_reasons = set(payments_config['soft_decline_reasons'])
    hard_reasons = set(payments_config['hard_decline_reasons'])
    
    health['soft_declines_30d'] = count_per_customer(failures[failures['reason'].isin(soft_reasons)], customer_ids)
    health['hard_declines_30d'] = count_per_customer(failures[failures['reason'].isin(hard_reasons)], customer_ids)
    
    if failures.empty:
        health['top_failure_reason'] = None
        return
    
    
    # Equal counts go to the alphabetically first reason (groupby sorts by reason, and the sort below is stable).
    most_common = (failures.groupby([CUSTOMER_ID, 'reason']).size().reset_index(name='n')
                   .sort_values([CUSTOMER_ID, 'n'], ascending=[True, False]).drop_duplicates(CUSTOMER_ID)
                   .set_index(CUSTOMER_ID)['reason'])
    
    health['top_failure_reason'] = customer_ids.map(most_common)




def _add_consecutive_failures(
    health: pd.DataFrame, 
    charge_attempts: pd.DataFrame

):
    
    """
    How many attempts in a row have not succeeded
    """
    if charge_attempts.empty:
        health['consecutive_payment_failures'] = 0
        return
    
    attempts = charge_attempts.sort_values([CUSTOMER_ID, 'created_at']).copy()
    attempts['attempts_after'] = attempts.groupby(CUSTOMER_ID).cumcount(ascending=False)   # 0 = the customer's latest attempt 
    attempts_since_last_success = attempts[attempts['status'] == 'succeeded'].groupby(CUSTOMER_ID)['attempts_after'].min()
    
    total = attempts.groupby(CUSTOMER_ID).size()
    consecutive = attempts_since_last_success.reindex(total.index).fillna(total).astype(int)   # never succeeded: all attempts count
    health['consecutive_payment_failures'] = consecutive.reindex(health.index).fillna(0).astype(int)



def _add_recency_facts(
    health: pd.DataFrame, 
    charge_attempts: pd.DataFrame, 
    succeeded: pd.DataFrame, 
    day

):
    
    """
    Days since the last failed attempt and since the last successful charge.
    """
    customer_ids = health.index
    
    last_failure = charge_attempts[charge_attempts['status'] == 'failed'].groupby(CUSTOMER_ID)['created_at'].max()
    last_success = succeeded.groupby(CUSTOMER_ID)['created_at'].max()
    
    health['days_since_last_failed_payment'] = days_since(day, pd.Series(customer_ids.map(last_failure), index=customer_ids))
    health['days_since_last_success'] = days_since(day, pd.Series(customer_ids.map(last_success), index=customer_ids))



def _add_refund_dispute_fee_facts(
    health: pd.DataFrame, 
    succeeded: pd.DataFrame, 
    cutoff: pd.Timestamp

):
    
    """
    Refunds and fees in the last 30 days, disputed charges in the last 90 days.
    """
    customer_ids = health.index
    
    succeeded_30d = rows_in_last_days(succeeded, 'created_at', cutoff, SHORT_WINDOW_DAYS)
    succeeded_90d = rows_in_last_days(succeeded, 'created_at', cutoff, LONG_WINDOW_DAYS)
    
    health['refunded_30d_usd'] = sum_per_customer(succeeded_30d, 'amount_refunded_usd', customer_ids)
    health['fees_30d_usd'] = sum_per_customer(succeeded_30d, 'fee_usd', customer_ids)
    health['disputed_90d_count'] = count_per_customer(succeeded_90d[succeeded_90d['disputed']], customer_ids)



def _add_invoice_facts(
    health: pd.DataFrame, 
    invoices: pd.DataFrame, 
    cutoff: pd.Timestamp

):
    
    """
    Overdue invoices, payment speed, and invoices recovered after a retry.
    """
    customer_ids = health.index
    
    overdue = _overdue_invoices(invoices, cutoff)
    
    health['overdue_invoice_count'] = count_per_customer(overdue, customer_ids)
    health['overdue_amount_usd'] = sum_per_customer(overdue, 'amount_remaining_usd', customer_ids)
    
    health['max_overdue_days'] = overdue.groupby(CUSTOMER_ID)['overdue_days'].max().reindex(customer_ids)
    health['dunning_attempt_count'] = overdue.groupby(CUSTOMER_ID)['attempt_count'].sum().reindex(customer_ids).fillna(0).astype(int)
    
    
    paid = invoices[(invoices['status'] == 'paid') & invoices['paid_at'].notna()]
    paid_90d = rows_in_last_days(paid, 'paid_at', cutoff, LONG_WINDOW_DAYS).copy()
    
    opened_at = paid_90d['finalized_at'].fillna(paid_90d['created_at'])
   
    paid_90d['days_to_pay'] = (paid_90d['paid_at'] - opened_at).dt.total_seconds() / SECONDS_PER_DAY
    paid_90d['paid_first_try'] = (paid_90d['attempt_count'].fillna(1) <= 1).astype(float)   # no attempt count = assume first try
    
    health['avg_days_to_payment'] = paid_90d.groupby(CUSTOMER_ID)['days_to_pay'].mean().reindex(customer_ids)
    health['first_attempt_pay_rate_90d'] = paid_90d.groupby(CUSTOMER_ID)['paid_first_try'].mean().reindex(customer_ids)
    
    
    paid_30d = rows_in_last_days(paid, 'paid_at', cutoff, SHORT_WINDOW_DAYS)
    recovered = paid_30d[paid_30d['attempt_count'].fillna(1) > 1]       # needed more than one try, but got paid
    
    health['recovered_invoices_30d'] = count_per_customer(recovered, customer_ids)
    health['recovered_amount_30d_usd'] = sum_per_customer(recovered, 'amount_paid_usd', customer_ids)



def _overdue_invoices(
    invoices: pd.DataFrame, 
    cutoff: pd.Timestamp

) -> pd.DataFrame:
    
    """
    Open invoices with money still owed that are past due
    """
    
    open_invoices = invoices[(invoices['status'] == 'open') & (invoices['amount_remaining_usd'].fillna(0) > 0)].copy()
    
    due_reference = open_invoices['due_date'].fillna(open_invoices['finalized_at']).fillna(open_invoices['created_at'])
    past_due_date = open_invoices['due_date'].notna() & (open_invoices['due_date'] < cutoff)
    
    no_due_date_but_tried = open_invoices['due_date'].isna() & (open_invoices['attempt_count'].fillna(0) >= 1)
    
    overdue = open_invoices[past_due_date | no_due_date_but_tried].copy()
    overdue['overdue_days'] = ((cutoff - due_reference.loc[overdue.index]).dt.days).clip(lower=0)
    
    return overdue



def _add_health_score(
    health: pd.DataFrame, 
    health_config: dict

):
    
    blend = (health_config['success_weight_short'] * health['success_rate_30d']
             + 
            health_config['success_weight_lifetime'] * health['success_rate_lifetime']
    )
    
    
    blend = blend.fillna(health['success_rate_lifetime']).fillna(health['success_rate_30d'])    # missing one of the two: use the other
    
    base = (blend * 100).fillna(health_config['neutral_score_without_attempts'])
    
    
    penalty = (
        np.minimum(health['consecutive_payment_failures'] * health_config['per_consecutive_failure_penalty'], health_config['max_consecutive_penalty'])
        + 
        np.minimum(health['overdue_invoice_count'] * health_config['per_overdue_invoice_penalty'], health_config['max_overdue_penalty'])
        + 
        np.minimum(health['disputed_90d_count'] * health_config['per_dispute_penalty'], health_config['max_dispute_penalty'])
    )
    
    health['payment_health_score'] = (base - penalty).clip(0, 100).round(2)
    health['payment_health_classification'] = label_by_threshold(health['payment_health_score'], health_config['classes'])
