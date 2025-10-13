"""
Pure transforms: stripe api object (dict) -> table row(s). no io, fully unit tested.

security rules applied here:
  * name / email / phone are encrypted, and keyed hashes are kept for grouping
  * raw payloads are reduced to a whitelist (no pii) before they are stored
  * stripe ids are kept as-is (text) so rows can be traced back in the dashboard

version tolerance: stripe moved a few fields between api versions (invoice.subscription,
subscription.current_period_*). both locations are read.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from app.core.crypto import Crypto
from app.ingestion.money import (
    REPORTING_CURRENCY,
    FxConverter,
    minor_to_major,
    monthly_factor,
)


@dataclass
class TransformContext:
    tenant_id: UUID
    crypto: Crypto
    fx: FxConverter
    metadata_keys: list[str] = field(default_factory=list)
    today: date = field(default_factory=lambda: datetime.now(timezone.utc).date())


# ---------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------

def ts(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    return datetime.fromtimestamp(int(value), tz=timezone.utc)


def obj_id(value: Any) -> Optional[str]:
    """stripe fields are either an id string or an expanded object."""
    if value is None:
        return None
    if isinstance(value, dict):
        return value.get("id")
    return str(value)


def normalize_email(email: Optional[str]) -> Optional[str]:
    return email.strip().lower() if email and email.strip() else None


def normalize_name(name: Optional[str]) -> Optional[str]:
    return " ".join(name.lower().split()) if name and name.strip() else None


def email_domain(email: Optional[str]) -> Optional[str]:
    email = normalize_email(email)
    return email.split("@", 1)[1] if email and "@" in email else None


def _pick(d: Optional[dict], keys: tuple[str, ...]) -> dict:
    d = d or {}
    return {k: d[k] for k in keys if k in d}


def _usd(amount_minor: int, currency: str, on: date, fx: FxConverter) -> Optional[Decimal]:
    return fx.to_usd(minor_to_major(amount_minor, currency), currency, on)


# ---------------------------------------------------------------------------------
# customers
# ---------------------------------------------------------------------------------

def customer_row(c: dict, ctx: TransformContext) -> dict:
    email = normalize_email(c.get("email"))
    name = (c.get("name") or "").strip() or None
    address = c.get("address") or {}
    invoice_settings = c.get("invoice_settings") or {}

    metadata = {k: v for k, v in (c.get("metadata") or {}).items() if k in ctx.metadata_keys}

    return {
        "tenant_id": ctx.tenant_id,
        "stripe_id": c["id"],
        "name_enc": ctx.crypto.encrypt(name),
        "name_hash": ctx.crypto.hash_text(normalize_name(name), "name"),
        "email_enc": ctx.crypto.encrypt(email),
        "email_hash": ctx.crypto.hash_text(email, "email"),
        "email_domain": email_domain(email),
        "phone_enc": ctx.crypto.encrypt((c.get("phone") or "").strip() or None),
        "country": address.get("country"),
        "city": address.get("city"),
        "currency": (c.get("currency") or "").upper() or None,
        "delinquent": bool(c.get("delinquent")),
        "has_default_payment_method": bool(
            invoice_settings.get("default_payment_method") or c.get("default_source")
        ),
        "metadata": metadata,
        "created_at": ts(c.get("created")),
        "updated_at": datetime.now(timezone.utc),
    }


# ---------------------------------------------------------------------------------
# charges
# ---------------------------------------------------------------------------------

def charge_row(ch: dict, ctx: TransformContext) -> dict:
    currency = (ch.get("currency") or "usd").upper()
    created = ts(ch.get("created"))
    day = created.date() if created else ctx.today

    amount_minor = int(ch.get("amount") or 0)
    refunded_minor = int(ch.get("amount_refunded") or 0)

    amount = minor_to_major(amount_minor, currency)
    refunded = minor_to_major(refunded_minor, currency)

    # best source of truth: the settled balance transaction, when it settled in usd
    bt = ch.get("balance_transaction")
    bt = bt if isinstance(bt, dict) else None

    amount_usd: Optional[Decimal]
    if bt and (bt.get("currency") or "").upper() == REPORTING_CURRENCY and bt.get("amount") is not None:
        amount_usd = minor_to_major(bt["amount"], REPORTING_CURRENCY)
    else:
        amount_usd = ctx.fx.to_usd(amount, currency, day)

    refunded_usd: Optional[Decimal] = None
    if amount_usd is not None:
        refunded_usd = (amount_usd * refunded / amount).quantize(Decimal("0.0001")) if amount > 0 else Decimal(0)

    fee_usd: Optional[Decimal] = None
    if bt and bt.get("fee") is not None:
        fee_usd = _usd(bt["fee"], (bt.get("currency") or currency).upper(), day, ctx.fx)

    pmd = ch.get("payment_method_details") or {}
    card = pmd.get("card") or {}
    outcome = ch.get("outcome") or {}

    return {
        "tenant_id": ctx.tenant_id,
        "stripe_id": ch["id"],
        "customer_stripe_id": obj_id(ch.get("customer")),
        "invoice_stripe_id": obj_id(ch.get("invoice")),
        "payment_intent_id": obj_id(ch.get("payment_intent")),
        "amount_minor": amount_minor,
        "amount_refunded_minor": refunded_minor,
        "currency": currency,
        "amount": amount,
        "amount_refunded": refunded,
        "amount_usd": amount_usd,
        "amount_refunded_usd": refunded_usd,
        "fee_usd": fee_usd,
        "fx_missing": amount_usd is None,
        "status": ch.get("status") or ("succeeded" if ch.get("paid") else "failed"),
        "paid": bool(ch.get("paid")),
        "refunded": bool(ch.get("refunded")),
        "disputed": bool(ch.get("disputed")),
        "failure_code": ch.get("failure_code"),
        "decline_reason": outcome.get("reason"),
        "risk_level": outcome.get("risk_level"),
        "payment_method_type": pmd.get("type"),
        "card_brand": card.get("brand"),
        "card_funding": card.get("funding"),
        "card_country": card.get("country"),
        "card_last4": card.get("last4"),
        "card_exp_month": card.get("exp_month"),
        "card_exp_year": card.get("exp_year"),
        "livemode": bool(ch.get("livemode", True)),
        "created_at": created,
        "updated_at": datetime.now(timezone.utc),
    }


# ---------------------------------------------------------------------------------
# invoices
# ---------------------------------------------------------------------------------

def _invoice_subscription_id(inv: dict) -> Optional[str]:
    direct = obj_id(inv.get("subscription"))
    if direct:
        return direct
    parent = inv.get("parent") or {}
    return obj_id((parent.get("subscription_details") or {}).get("subscription"))


def invoice_row(inv: dict, ctx: TransformContext) -> dict:
    currency = (inv.get("currency") or "usd").upper()
    created = ts(inv.get("created"))
    day = created.date() if created else ctx.today
    transitions = inv.get("status_transitions") or {}

    total = int(inv.get("total") or 0)
    due = int(inv.get("amount_due") or 0)
    paid = int(inv.get("amount_paid") or 0)
    remaining = int(inv.get("amount_remaining") or 0)

    usd = {
        "total_usd": _usd(total, currency, day, ctx.fx),
        "amount_due_usd": _usd(due, currency, day, ctx.fx),
        "amount_paid_usd": _usd(paid, currency, day, ctx.fx),
        "amount_remaining_usd": _usd(remaining, currency, day, ctx.fx),
    }

    return {
        "tenant_id": ctx.tenant_id,
        "stripe_id": inv["id"],
        "customer_stripe_id": obj_id(inv.get("customer")),
        "subscription_stripe_id": _invoice_subscription_id(inv),
        "status": inv.get("status") or "draft",
        "currency": currency,
        "total_minor": total,
        "amount_due_minor": due,
        "amount_paid_minor": paid,
        "amount_remaining_minor": remaining,
        **usd,
        "fx_missing": any(v is None for v in usd.values()),
        "collection_method": inv.get("collection_method"),
        "billing_reason": inv.get("billing_reason"),
        "attempt_count": int(inv.get("attempt_count") or 0),
        "auto_advance": inv.get("auto_advance"),
        "next_payment_attempt": ts(inv.get("next_payment_attempt")),
        "due_date": ts(inv.get("due_date")),
        "period_start": ts(inv.get("period_start")),
        "period_end": ts(inv.get("period_end")),
        "finalized_at": ts(transitions.get("finalized_at")),
        "paid_at": ts(transitions.get("paid_at")),
        "created_at": created,
        "updated_at": datetime.now(timezone.utc),
    }


# ---------------------------------------------------------------------------------
# subscriptions (+ items)
# ---------------------------------------------------------------------------------

def subscription_rows(sub: dict, ctx: TransformContext) -> tuple[dict, list[dict]]:
    currency = (sub.get("currency") or "usd").upper()
    items = ((sub.get("items") or {}).get("data")) or []
    first = items[0] if items else {}

    # api versions: period lives on the item (new) or on the subscription (old)
    period_start = first.get("current_period_start") or sub.get("current_period_start")
    period_end = first.get("current_period_end") or sub.get("current_period_end")

    cancel = sub.get("cancellation_details") or {}
    created = ts(sub.get("created"))

    sub_row = {
        "tenant_id": ctx.tenant_id,
        "stripe_id": sub["id"],
        "customer_stripe_id": obj_id(sub.get("customer")),
        "status": sub.get("status"),
        "collection_method": sub.get("collection_method"),
        "currency": currency,
        "start_date": ts(sub.get("start_date")) or created,
        "current_period_start": ts(period_start),
        "current_period_end": ts(period_end),
        "cancel_at_period_end": bool(sub.get("cancel_at_period_end")),
        "cancel_at": ts(sub.get("cancel_at")),
        "canceled_at": ts(sub.get("canceled_at")),
        "ended_at": ts(sub.get("ended_at")),
        "cancel_reason": cancel.get("reason"),
        "cancel_feedback": cancel.get("feedback"),
        "trial_start": ts(sub.get("trial_start")),
        "trial_end": ts(sub.get("trial_end")),
        "days_until_due": sub.get("days_until_due"),
        "has_schedule": sub.get("schedule") is not None,
        "has_payment_method": bool(sub.get("default_payment_method") or sub.get("default_source")),
        "created_at": created,
        "updated_at": datetime.now(timezone.utc),
    }

    item_rows = [_subscription_item_row(it, sub, currency, ctx) for it in items]
    return sub_row, item_rows


def _subscription_item_row(item: dict, sub: dict, sub_currency: str, ctx: TransformContext) -> dict:
    price = item.get("price") or item.get("plan") or {}
    recurring = price.get("recurring") or {}

    currency = (price.get("currency") or sub_currency or "usd").upper()
    interval = recurring.get("interval") or price.get("interval") or "month"
    interval_count = int(recurring.get("interval_count") or price.get("interval_count") or 1)

    unit_amount = price.get("unit_amount")
    if unit_amount is None:
        unit_amount = price.get("amount")          # legacy plan objects

    quantity = item.get("quantity")
    metered = (recurring.get("usage_type") or price.get("usage_type")) == "metered"
    tiered = price.get("billing_scheme") == "tiered"
    usage_based = bool(metered or tiered or unit_amount is None)

    qty = int(quantity) if quantity is not None else 1

    if usage_based:
        monthly = Decimal(0)
    else:
        monthly = minor_to_major(unit_amount, currency) * qty * monthly_factor(interval, interval_count)
        monthly = monthly.quantize(Decimal("0.0001"))

    monthly_usd = ctx.fx.to_usd(monthly, currency, ctx.today) if not usage_based else Decimal(0)

    return {
        "tenant_id": ctx.tenant_id,
        "stripe_id": item["id"],
        "subscription_stripe_id": sub["id"],
        "price_id": price.get("id"),
        "product_id": obj_id(price.get("product")),
        "nickname": price.get("nickname"),
        "currency": currency,
        "unit_amount_minor": unit_amount,
        "quantity": qty,
        "billing_interval": interval,
        "interval_count": interval_count,
        "usage_based": usage_based,
        "monthly_amount": monthly,
        "monthly_usd": monthly_usd,
        "fx_missing": monthly_usd is None,
    }


# ---------------------------------------------------------------------------------
# raw payload redaction (whitelist, never blacklist)
# ---------------------------------------------------------------------------------

_RAW_KEEP: dict[str, tuple[str, ...]] = {
    "customers": ("id", "object", "created", "currency", "delinquent", "livemode"),
    "charges": (
        "id", "object", "amount", "amount_refunded", "currency", "status", "paid", "refunded", "disputed",
        "created", "customer", "invoice", "payment_intent", "failure_code", "outcome", "livemode",
    ),
    "invoices": (
        "id", "object", "customer", "subscription", "parent", "status", "currency", "total", "amount_due",
        "amount_paid", "amount_remaining", "collection_method", "billing_reason", "attempt_count",
        "auto_advance", "next_payment_attempt", "due_date", "period_start", "period_end",
        "status_transitions", "created", "livemode",
    ),
    "subscriptions": (
        "id", "object", "customer", "status", "collection_method", "currency", "start_date",
        "current_period_start", "current_period_end", "cancel_at_period_end", "cancel_at", "canceled_at",
        "ended_at", "cancellation_details", "trial_start", "trial_end", "days_until_due", "created",
        "livemode",
    ),
}


def redact_for_raw(object_type: str, payload: dict) -> dict:
    out = _pick(payload, _RAW_KEEP.get(object_type, ("id", "object", "created")))

    if object_type == "customers":
        address = payload.get("address") or {}
        out["address"] = _pick(address, ("country",))

    if object_type == "charges":
        pmd = payload.get("payment_method_details") or {}
        card = _pick(pmd.get("card"), ("brand", "funding", "country", "exp_month", "exp_year", "last4"))
        out["payment_method_details"] = {"type": pmd.get("type"), "card": card}
        bt = payload.get("balance_transaction")
        out["balance_transaction"] = (
            _pick(bt, ("id", "amount", "currency", "fee", "net", "exchange_rate")) if isinstance(bt, dict) else bt
        )

    if object_type == "subscriptions":
        items = ((payload.get("items") or {}).get("data")) or []
        out["items"] = {
            "data": [
                {
                    "id": it.get("id"),
                    "quantity": it.get("quantity"),
                    "current_period_start": it.get("current_period_start"),
                    "current_period_end": it.get("current_period_end"),
                    "price": _pick(
                        it.get("price") or it.get("plan"),
                        ("id", "product", "currency", "unit_amount", "amount", "recurring", "billing_scheme",
                         "interval", "interval_count", "usage_type", "nickname"),
                    ),
                }
                for it in items
            ]
        }

    return out
