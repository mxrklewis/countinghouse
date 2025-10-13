"""
In-memory dataset: pull from postgres ONCE, calculate many dates from memory.

    ds = load_dataset(conn, tenant_id)
    view = ds.at(date(2026, 3, 1))     # point-in-time view

point-in-time rules (stripe only stores the latest state, so history is reconstructed):
  * rows created after the day are invisible
  * a subscription that ended after the day was still running that day
  * cancellation requests made after the day are unknown that day
  * past_due / unpaid / paused are only trusted for the most recent day
  * invoices paid after the day were still open that day
these are approximations, good enough for trends and backfills, exact for "today".
"""

from dataclasses import dataclass
from datetime import date
from typing import Optional
from uuid import UUID

import numpy as np
import pandas as pd
from sqlalchemy import Connection

from app.core.dates import cutoff
from app.db.session import fetch_df

LIVE_STATUSES = ("active", "trialing", "past_due", "unpaid", "paused")


def _ts(df: pd.DataFrame, cols: list[str]) -> None:
    for c in cols:
        df[c] = pd.to_datetime(df[c], utc=True, errors="coerce")


def _num(df: pd.DataFrame, cols: list[str]) -> None:
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")


@dataclass
class Dataset:
    customers: pd.DataFrame
    charges: pd.DataFrame
    invoices: pd.DataFrame
    subscriptions: pd.DataFrame
    items: pd.DataFrame
    data_as_of: date

    def at(self, d: date) -> "View":
        return View.build(self, d)


def empty_dataset(data_as_of: date) -> Dataset:
    """handy for tests and brand new tenants."""
    return Dataset(
        customers=_frame(CUSTOMER_COLS), charges=_frame(CHARGE_COLS), invoices=_frame(INVOICE_COLS),
        subscriptions=_frame(SUB_COLS), items=_frame(ITEM_COLS), data_as_of=data_as_of,
    )


CUSTOMER_COLS = ["stripe_id", "account_id", "created_at", "delinquent", "has_default_payment_method"]
CHARGE_COLS = [
    "stripe_id", "customer_stripe_id", "amount_usd", "amount_refunded_usd", "fee_usd", "status", "disputed",
    "failure_code", "decline_reason", "card_exp_month", "card_exp_year", "created_at",
]
INVOICE_COLS = [
    "stripe_id", "customer_stripe_id", "subscription_stripe_id", "status", "amount_due_usd", "amount_paid_usd",
    "amount_remaining_usd", "collection_method", "attempt_count", "due_date", "finalized_at", "paid_at", "created_at",
]
SUB_COLS = [
    "stripe_id", "customer_stripe_id", "status", "collection_method", "start_date", "current_period_start",
    "current_period_end", "cancel_at_period_end", "cancel_at", "canceled_at", "ended_at", "cancel_reason",
    "trial_start", "trial_end", "has_payment_method", "created_at",
]
ITEM_COLS = ["stripe_id", "subscription_stripe_id", "monthly_usd", "fx_missing", "billing_interval", "interval_count"]


def _frame(cols: list[str]) -> pd.DataFrame:
    df = pd.DataFrame({c: [] for c in cols})
    _ts(df, [c for c in cols if c.endswith("_at") or c.endswith("_date") or c in ("current_period_start", "current_period_end", "trial_start", "trial_end", "due_date")])
    return df


def load_dataset(conn: Connection, tenant_id: UUID, data_as_of: Optional[date] = None) -> Dataset:
    p = {"t": tenant_id}

    customers = fetch_df(conn, f"SELECT {', '.join(CUSTOMER_COLS)} FROM customers WHERE tenant_id = :t", p)
    charges = fetch_df(conn, f"SELECT {', '.join(CHARGE_COLS)} FROM charges WHERE tenant_id = :t", p)
    invoices = fetch_df(conn, f"SELECT {', '.join(INVOICE_COLS)} FROM invoices WHERE tenant_id = :t", p)
    subs = fetch_df(conn, f"SELECT {', '.join(SUB_COLS)} FROM subscriptions WHERE tenant_id = :t", p)
    items = fetch_df(conn, f"SELECT {', '.join(ITEM_COLS)} FROM subscription_items WHERE tenant_id = :t", p)

    _ts(customers, ["created_at"])
    _ts(charges, ["created_at"])
    _num(charges, ["amount_usd", "amount_refunded_usd", "fee_usd", "card_exp_month", "card_exp_year"])
    _ts(invoices, ["due_date", "finalized_at", "paid_at", "created_at"])
    _num(invoices, ["amount_due_usd", "amount_paid_usd", "amount_remaining_usd", "attempt_count"])
    _ts(subs, ["start_date", "current_period_start", "current_period_end", "cancel_at", "canceled_at", "ended_at",
               "trial_start", "trial_end", "created_at"])
    _num(items, ["monthly_usd"])
    items["interval_count"] = pd.to_numeric(items["interval_count"], errors="coerce").fillna(1).astype("float64")
    for df, cols in ((charges, ["disputed"]), (subs, ["cancel_at_period_end", "has_payment_method"]),
                     (items, ["fx_missing"]), (customers, ["has_default_payment_method", "delinquent"])):
        for c in cols:
            df[c] = df[c].fillna(False).astype(bool)

    if data_as_of is None:
        data_as_of = pd.Timestamp.now(tz="UTC").date()

    return Dataset(customers, charges, invoices, subs, items, data_as_of)


@dataclass
class View:
    d: date
    cutoff: pd.Timestamp
    is_current: bool
    customers: pd.DataFrame
    charges: pd.DataFrame
    invoices: pd.DataFrame
    subs: pd.DataFrame
    items: pd.DataFrame

    @staticmethod
    def build(ds: Dataset, d: date) -> "View":
        c = cutoff(d)
        is_current = d >= ds.data_as_of

        customers = ds.customers[ds.customers["created_at"] < c]
        charges = ds.charges[ds.charges["created_at"] < c]
        invoices = _invoices_as_of(ds.invoices[ds.invoices["created_at"] < c], c)
        subs = _subs_as_of(ds.subscriptions, c, is_current)
        items = ds.items[ds.items["subscription_stripe_id"].isin(subs["stripe_id"])]

        return View(d, c, is_current, customers, charges, invoices, subs, items)


def _invoices_as_of(inv: pd.DataFrame, c: pd.Timestamp) -> pd.DataFrame:
    inv = inv.copy()
    paid_later = (inv["status"] == "paid") & inv["paid_at"].notna() & (inv["paid_at"] >= c)
    inv.loc[paid_later, "status"] = "open"
    inv.loc[paid_later, "amount_remaining_usd"] = inv.loc[paid_later, "amount_due_usd"]
    inv.loc[paid_later, "paid_at"] = pd.NaT
    return inv


def _subs_as_of(subs: pd.DataFrame, c: pd.Timestamp, is_current: bool) -> pd.DataFrame:
    s = subs.copy()
    s["start_date"] = s["start_date"].fillna(s["created_at"])
    s = s[s["start_date"] < c].copy()
    if s.empty:
        s["scheduled_end"] = pd.NaT
        s["next_billing"] = pd.NaT
        s["cancel_known"] = False
        return s

    status = s["status"].astype(object).copy()

    ended = s["ended_at"].notna() & (s["ended_at"] < c)
    status[ended] = "canceled"

    running_then = (status == "canceled") & ~ended           # ended later (or unknown): it was running
    status[running_then] = "active"

    if not is_current:
        status[status.isin(["past_due", "unpaid", "paused"])] = "active"

    in_trial = s["trial_start"].notna() & (s["trial_start"] < c) & (s["trial_end"] > c)
    status[in_trial & status.isin(["active", "trialing", "past_due"])] = "trialing"
    status[(status == "trialing") & ~in_trial] = "active"
    s["status"] = status

    known = s["canceled_at"].notna() & (s["canceled_at"] < c)
    s["cancel_known"] = known
    s["cancel_at_period_end"] = s["cancel_at_period_end"] & known
    s["cancel_at"] = s["cancel_at"].where(known)

    scheduled = s["cancel_at"].copy()
    by_period = s["cancel_at_period_end"] & scheduled.isna()
    scheduled = scheduled.where(~by_period, s["current_period_end"])
    scheduled = scheduled.where(~(known & scheduled.isna()), s["ended_at"])
    s["scheduled_end"] = scheduled

    in_period = (s["current_period_start"] < c) & (s["current_period_end"] >= c)
    s["next_billing"] = s["current_period_end"].where(in_period)
    return s
