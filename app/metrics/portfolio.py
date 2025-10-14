"""Portfolio level KPIs for one calculation date (the 'saas metrics' page)."""

from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.metrics.movements import mrr_movement, retention
from app.metrics.snapshot import Snapshots


def _ratio(a: float, b: float):
    return float(a / b) if b and not np.isnan(b) and b != 0 else None


def portfolio_metrics(
    snaps: Snapshots, mrr_prev_window: pd.Series, first_start: pd.Series, cfg: dict
) -> dict:
    p_cfg = cfg["portfolio"]
    d = snaps.calculation_date
    view = snaps.view
    c = view.cutoff

    cur = snaps.mrr["mrr_usd"]
    active = cur[cur > 0]
    window_days = p_cfg["nrr_window_days"]

    ret = retention(mrr_prev_window, cur)
    mov = mrr_movement(mrr_prev_window, cur, first_start, d - timedelta(days=window_days - 1))
    growth = mov["new_mrr_usd"] + mov["expansion_mrr_usd"] + mov["reactivation_mrr_usd"]
    shrink = mov["contraction_mrr_usd"] + mov["churned_mrr_usd"]

    # churn that was not a choice: subscription ended because payment failed / was disputed
    churned_ids = set(mov["_churn_ids"])
    involuntary_share = None
    if churned_ids:
        ended = view.subs[
            view.subs["customer_stripe_id"].isin(churned_ids)
            & view.subs["ended_at"].notna()
            & (view.subs["ended_at"] >= c - pd.Timedelta(days=window_days))
        ]
        invol = ended[ended["cancel_reason"].isin(["payment_failed", "payment_disputed"])]["customer_stripe_id"].nunique()
        involuntary_share = invol / len(churned_ids)

    top_n = p_cfg["top_n_concentration"]
    top_share = _ratio(active.nlargest(top_n).sum(), active.sum()) if len(active) else None

    # payments (last 30 days)
    ch = view.charges
    last30 = ch[(ch["created_at"] >= c - pd.Timedelta(days=30)) & (ch["created_at"] < c)]
    last90 = ch[(ch["created_at"] >= c - pd.Timedelta(days=90)) & (ch["created_at"] < c)]
    attempts = last30[last30["status"].isin(["succeeded", "failed"])]
    ok30 = last30[last30["status"] == "succeeded"]
    ok90 = last90[last90["status"] == "succeeded"]

    gross30 = ok30["amount_usd"].sum()
    pay = snaps.payment
    churn = snaps.churn

    recovered_n = int(pay["recovered_invoices_30d"].sum())
    overdue_n = int(churn["overdue_invoice_count"].sum())

    at_risk_classes = p_cfg["at_risk_classes"]
    at_risk = churn.loc[churn["blended_classification"].isin(at_risk_classes), "mrr_usd"].sum()

    exp_days = p_cfg["expiring_card_days"]
    expiring = churn.loc[
        (churn["mrr_usd"] > 0) & churn["days_until_card_expiry"].notna() & (churn["days_until_card_expiry"] <= exp_days),
        "mrr_usd",
    ].sum()

    return {
        "mrr_usd": float(cur.sum()),
        "arr_usd": float(cur.sum() * 12),
        "active_customers": int(len(active)),
        "arpa_usd": _ratio(cur.sum(), len(active)),
        "nrr_30d": None if np.isnan(ret["nrr"]) else ret["nrr"],
        "grr_30d": None if np.isnan(ret["grr"]) else ret["grr"],
        "logo_churn_30d": None if np.isnan(ret["logo_churn"]) else ret["logo_churn"],
        "quick_ratio_30d": _ratio(growth, shrink),
        "involuntary_churn_share_30d": involuntary_share,
        "top10_mrr_share": top_share,
        "payment_success_rate_30d": _ratio((attempts["status"] == "succeeded").sum(), len(attempts)),
        "refund_rate_30d": _ratio(ok30["amount_refunded_usd"].sum(), gross30),
        "dispute_rate_90d": _ratio(int(ok90["disputed"].sum()), len(ok90)),
        "fee_rate_30d": _ratio(ok30["fee_usd"].sum(), gross30),
        "recovered_amount_30d_usd": float(pay["recovered_amount_30d_usd"].sum()),
        "recovery_rate_30d": _ratio(recovered_n, recovered_n + overdue_n),
        "at_risk_mrr_usd": float(at_risk),
        "expiring_card_mrr_30d_usd": float(expiring),
        "overdue_amount_usd": float(churn["overdue_amount_usd"].sum()),
        "trialing_customers": int(churn["is_in_trial"].sum()),
        "fx_missing_items": int(snaps.mrr["fx_missing_items"].sum()),
    }
