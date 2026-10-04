"""
StripeInsights: Data Mapping and Transformation

From stripe api object (dict) -> table row(s)

Security rules applied here:
- name / email / phone are encrypted, and keyed hashes are kept for grouping
- stripe ids are kept as TEXT, so rows can be traced back in the dashboard
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from app.core.crypto import Crypto
from app.ingestion.money import REPORTING_CURRENCY, FxConverter, minor_to_major, monthly_factor



@dataclass

class TransformContext:
    tenant_id: UUID
    crypto: Crypto
    fx: FxConverter
    metadata_keys: list[str] = field(default_factory=list)
    today: date = field(default_factory=lambda: datetime.now(timezone.utc).date())



#---------------------------------------------------------------------------------
#  helpers
#---------------------------------------------------------------------------------

def ts(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    
    return datetime.fromtimestamp(int(value), tz=timezone.utc)



def extract_id(value: Any) -> Optional[str]:
    """
    Stripe Fields are either an ID string or an Expandable object
    """
    
    if value is None:
        return None
    
    if isinstance(value, dict):
        return value.get('id')
    
    return str(value)



def normalize_email(email: Optional[str]) -> Optional[str]:
    return email.strip().lower() if email and email.strip() else None


def normalize_name(name: Optional[str]) -> Optional[str]:
    return ' '.join(name.lower().split()) if name and name.strip() else None



def email_domain(email: Optional[str]) -> Optional[str]:
    email = normalize_email(email)
    return email.split('@', 1)[1] if email and '@' in email else None



def _usd(
    amount_minor: int, 
    currency: str, 
    on: date, 
    fx: FxConverter

) -> Optional[Decimal]:
    
    return fx.to_usd(minor_to_major(amount_minor, currency), currency, on)





# 1. customers

def customer_row(
    c: dict, 
    ctx: TransformContext
    
) -> dict:
    
    name = (c.get('name') or '').strip() or None
    email = normalize_email(c.get('email'))
    
    address = c.get('address') or {}
    invoice_settings = c.get('invoice_settings') or {}
    
    metadata = {
        k: v  for k, v in (c.get('metadata') or {}).items() 
        if k in ctx.metadata_keys
    }
    
    return {
        'tenant_id': ctx.tenant_id,
        'stripe_id': c['id'],
        'name_enc': ctx.crypto.encrypt(name),
        'name_hash': ctx.crypto.hash_text(normalize_name(name), 'name'),
        'email_enc': ctx.crypto.encrypt(email),
        'email_hash': ctx.crypto.hash_text(email, 'email'),
        'email_domain': email_domain(email),
        'phone_enc': ctx.crypto.encrypt((c.get('phone') or '').strip() or None),
        'country': address.get('country'),
        'city': address.get('city'),
        'currency': (c.get('currency') or '').upper() or None,
        'delinquent': bool(c.get('delinquent')),
        'has_default_payment_method': bool(
            invoice_settings.get('default_payment_method') or c.get('default_source')
        ),
        'metadata': metadata,
        'created_at': ts(c.get('created')),
        'updated_at': datetime.now(timezone.utc),
    }





# 2. charges

def charge_row(
    ch: dict, 
    ctx: TransformContext
    
) -> dict:
    
    currency = (ch.get('currency') or 'usd').upper()
    created = ts(ch.get('created'))
    day = created.date() if created else ctx.today
    
    amount_minor = int(ch.get('amount') or 0)
    refunded_minor = int(ch.get('amount_refunded') or 0)
    
    amount = minor_to_major(amount_minor, currency)
    refunded = minor_to_major(refunded_minor, currency)
    
    
    # best source of truth: the settled balance transaction, when it settled in usd
    bt = ch.get('balance_transaction')
    bt = bt if isinstance(bt, dict) else None
    
    amount_usd: Optional[Decimal]
    
    if bt and (bt.get('currency') or '').upper() == REPORTING_CURRENCY and bt.get('amount') is not None:
        amount_usd = minor_to_major(bt['amount'], REPORTING_CURRENCY)
    
    else:
        amount_usd = ctx.fx.to_usd(amount, currency, day)
    
    
    refunded_usd: Optional[Decimal] = None
    
    if amount_usd is not None:
        refunded_usd = (amount_usd * refunded / amount).quantize(Decimal('0.0001')) if amount > 0 else Decimal(0)
    
    
    fee_usd: Optional[Decimal] = None
    
    if bt and bt.get('fee') is not None:
        fee_usd = _usd(bt['fee'], (bt.get('currency') or currency).upper(), day, ctx.fx)
    
    
    pmd = ch.get('payment_method_details') or {}
    card = pmd.get('card') or {}
    outcome = ch.get('outcome') or {}
    
    
    return {
        'tenant_id': ctx.tenant_id,
        'stripe_id': ch['id'],
        'customer_stripe_id': extract_id(ch.get('customer')),
        'invoice_stripe_id': extract_id(ch.get('invoice')),
        'payment_intent_id': extract_id(ch.get('payment_intent')),
        'amount_minor': amount_minor,
        'amount_refunded_minor': refunded_minor,
        'currency': currency,
        'amount': amount,
        'amount_refunded': refunded,
        'amount_usd': amount_usd,
        'amount_refunded_usd': refunded_usd,
        'fee_usd': fee_usd,
        'fx_missing': amount_usd is None,
        'status': ch.get('status') or ('succeeded' if ch.get('paid') else 'failed'),
        'paid': bool(ch.get('paid')),
        'refunded': bool(ch.get('refunded')),
        'disputed': bool(ch.get('disputed')),
        'failure_code': ch.get('failure_code'),
        'decline_reason': outcome.get('reason'),
        'risk_level': outcome.get('risk_level'),
        'payment_method_type': pmd.get('type'),
        'card_brand': card.get('brand'),
        'card_funding': card.get('funding'),
        'card_country': card.get('country'),
        'card_last4': card.get('last4'),
        'card_exp_month': card.get('exp_month'),
        'card_exp_year': card.get('exp_year'),
        'livemode': bool(ch.get('livemode', True)),
        'created_at': created,
        'updated_at': datetime.now(timezone.utc),
    }





# 3. invoices

def _invoice_subscription_id(inv: dict) -> Optional[str]:
    direct = extract_id(inv.get('subscription'))
    
    if direct:
        return direct
    
    parent = inv.get('parent') or {}
    
    return extract_id((
        parent.get('subscription_details') or {}
        ).get('subscription')
    )



def invoice_row(
    inv: dict,
    ctx: TransformContext
    
) -> dict:
    
    currency = (inv.get('currency') or 'usd').upper()
    created = ts(inv.get('created'))
    
    day = created.date() if created else ctx.today
    transitions = inv.get('status_transitions') or {}
    
    total = int(inv.get('total') or 0)
    due = int(inv.get('amount_due') or 0)
    paid = int(inv.get('amount_paid') or 0)
    remaining = int(inv.get('amount_remaining') or 0)
    
    
    usd = {
        'total_usd': _usd(total, currency, day, ctx.fx),
        'amount_due_usd': _usd(due, currency, day, ctx.fx),
        'amount_paid_usd': _usd(paid, currency, day, ctx.fx),
        'amount_remaining_usd': _usd(remaining, currency, day, ctx.fx),
    }
    
    
    return {
        'tenant_id': ctx.tenant_id,
        'stripe_id': inv['id'],
        'customer_stripe_id': extract_id(inv.get('customer')),
        'subscription_stripe_id': _invoice_subscription_id(inv),
        'status': inv.get('status') or 'draft',
        'currency': currency,
        'total_minor': total,
        'amount_due_minor': due,
        'amount_paid_minor': paid,
        'amount_remaining_minor': remaining,
        **usd,
        'fx_missing': any(v is None for v in usd.values()),
        'collection_method': inv.get('collection_method'),
        'billing_reason': inv.get('billing_reason'),
        'attempt_count': int(inv.get('attempt_count') or 0),
        'auto_advance': inv.get('auto_advance'),
        'next_payment_attempt': ts(inv.get('next_payment_attempt')),
        'due_date': ts(inv.get('due_date')),
        'period_start': ts(inv.get('period_start')),
        'period_end': ts(inv.get('period_end')),
        'finalized_at': ts(transitions.get('finalized_at')),
        'paid_at': ts(transitions.get('paid_at')),
        'created_at': created,
        'updated_at': datetime.now(timezone.utc),
    }





# 4. subscriptions (+ items)

def subscription_rows(
    sub: dict, 
    ctx: TransformContext

) -> tuple[dict, list[dict]]:
    
    currency = (sub.get('currency') or 'usd').upper()
    
    items = ((sub.get('items') or {}).get('data')) or []
    first = items[0] if items else {}
    
    # api versions: period lives on the item (new) or on the subscription (old)
    period_start = first.get('current_period_start') or sub.get('current_period_start')
    period_end = first.get('current_period_end') or sub.get('current_period_end')
    
    cancel = sub.get('cancellation_details') or {}
    created = ts(sub.get('created'))
    
    
    sub_row = {
        'tenant_id': ctx.tenant_id,
        'stripe_id': sub['id'],
        'customer_stripe_id': extract_id(sub.get('customer')),
        'status': sub.get('status'),
        'collection_method': sub.get('collection_method'),
        'currency': currency,
        'start_date': ts(sub.get('start_date')) or created,
        'current_period_start': ts(period_start),
        'current_period_end': ts(period_end),
        'cancel_at_period_end': bool(sub.get('cancel_at_period_end')),
        'cancel_at': ts(sub.get('cancel_at')),
        'canceled_at': ts(sub.get('canceled_at')),
        'ended_at': ts(sub.get('ended_at')),
        'cancel_reason': cancel.get('reason'),
        'cancel_feedback': cancel.get('feedback'),
        'trial_start': ts(sub.get('trial_start')),
        'trial_end': ts(sub.get('trial_end')),
        'days_until_due': sub.get('days_until_due'),
        'has_schedule': sub.get('schedule') is not None,
        'has_payment_method': bool(sub.get('default_payment_method') or sub.get('default_source')),
        'created_at': created,
        'updated_at': datetime.now(timezone.utc),
    }
    
    
    item_rows = [_subscription_item_row(it, sub, currency, ctx) for it in items]
    
    return sub_row, item_rows



def _subscription_item_row(
    item: dict, 
    sub: dict, 
    sub_currency: str, 
    ctx: TransformContext

) -> dict:
    
    price = item.get('price') or item.get('plan') or {}
    recurring = price.get('recurring') or {}
    
    currency = (price.get('currency') or sub_currency or 'usd').upper()
    interval = recurring.get('interval') or price.get('interval') or 'month'
    interval_count = int(recurring.get('interval_count') or price.get('interval_count') or 1)
    
    
    unit_amount = price.get('unit_amount')
    
    if unit_amount is None:
        unit_amount = price.get('amount') # legacy plan objects
    
    
    quantity = item.get('quantity')
    metered = (recurring.get('usage_type') or price.get('usage_type')) == 'metered'
    
    tiered = price.get('billing_scheme') == 'tiered'
    usage_based = bool(metered or tiered or unit_amount is None)
    
    
    qty = int(quantity) if quantity is not None else 1
    
    
    if usage_based:
        monthly = Decimal(0)
    
    else:
        monthly = minor_to_major(unit_amount, currency) * qty * monthly_factor(interval, interval_count)
        monthly = monthly.quantize(Decimal('0.0001'))
    
    
    monthly_usd = ctx.fx.to_usd(monthly, currency, ctx.today) if not usage_based else Decimal(0)
    
    
    return {
        'tenant_id': ctx.tenant_id,
        'stripe_id': item['id'],
        'subscription_stripe_id': sub['id'],
        'price_id': price.get('id'),
        'product_id': extract_id(price.get('product')),
        'nickname': price.get('nickname'),
        'currency': currency,
        'unit_amount_minor': unit_amount,
        'quantity': qty,
        'billing_interval': interval,
        'interval_count': interval_count,
        'usage_based': usage_based,
        'monthly_amount': monthly,
        'monthly_usd': monthly_usd,
        'fx_missing': monthly_usd is None,
    }
