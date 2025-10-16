"""
One calculation date -> the three customer level snapshot frames.

    snaps = build_customer_snapshots(dataset, date(2026, 3, 1), cfg)
    snaps.revenue / snaps.payment / snaps.churn

pure pandas: no database access here (the caller loads the dataset once and loops over dates).
"""

from dataclasses import dataclass
from datetime import date

import pandas as pd

from app.metrics.churn import churn_frame
from app.metrics.common import universe
from app.metrics.dataset import Dataset, View
from app.metrics.mrr import customer_mrr
from app.metrics.payments import payment_frame
from app.metrics.revenue import revenue_frame
from app.metrics.subscriptions import subscription_signals

PAYMENT_TABLE_COLS = [
    "payment_health_score", "payment_health_classification", "success_rate_30d", "success_rate_90d",
    "success_rate_lifetime", "attempts_30d", "failed_30d", "soft_declines_30d", "hard_declines_30d",
    "top_failure_reason", "refunded_30d_usd", "disputed_90d_count", "fees_30d_usd", "avg_days_to_payment",
    "first_attempt_pay_rate_90d", "recovered_invoices_30d", "recovered_amount_30d_usd",
]


@dataclass
class Snapshots:
    calculation_date: date
    view: View
    mrr: pd.DataFrame
    revenue: pd.DataFrame
    payment: pd.DataFrame
    churn: pd.DataFrame


def build_customer_snapshots(ds: Dataset, d: date, cfg: dict, view: View | None = None) -> Snapshots:
    view = view or ds.at(d)
    idx = universe(view)

    mrr = customer_mrr(view, cfg)
    sub = subscription_signals(view, cfg, idx, mrr)
    pay = payment_frame(view, cfg, idx)
    rev = revenue_frame(view, cfg, idx, mrr, sub, pay["payment_health_score"])

    churn = churn_frame(
        cfg, idx,
        mrr=rev["current_mrr_usd"], sub=sub, pay=pay,
        lifetime_value=rev["total_revenue_lifetime_usd"], lifetime_tx=rev["transaction_count_lifetime"],
    )

    account = view.customers.set_index("stripe_id")["account_id"]
    for frame in (rev, pay, churn):
        frame["account_id"] = frame.index.map(account)

    payment_out = pay[PAYMENT_TABLE_COLS + ["account_id"]].copy()

    return Snapshots(d, view, mrr, rev, payment_out, churn)
