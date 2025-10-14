"""Revenue signals + revenue health score (per customer, point in time)."""

import numpy as np
import pandas as pd

from app.metrics.common import classify, safe_div
from app.metrics.dataset import View


def revenue_frame(
    view: View, cfg: dict, idx: pd.Index, mrr: pd.DataFrame, sub: pd.DataFrame, payment_score: pd.Series
) -> pd.DataFrame:
    rh, hist = cfg["revenue_health"], cfg["history"]
    c = view.cutoff
    out = pd.DataFrame(index=idx)
    out.index.name = "customer_stripe_id"

    ok = view.charges[view.charges["status"] == "succeeded"].copy()
    ok["net_usd"] = ok["amount_usd"].fillna(0.0) - ok["amount_refunded_usd"].fillna(0.0)

    def window(start_days: int, end_days: int) -> pd.DataFrame:
        lo, hi = c - pd.Timedelta(days=start_days), c - pd.Timedelta(days=end_days)
        return ok[(ok["created_at"] >= lo) & (ok["created_at"] < hi)]

    w30, w60, w90 = window(30, 0), window(60, 30), window(90, 0)

    def total(df):  # noqa: ANN001
        return df.groupby("customer_stripe_id")["net_usd"].sum().reindex(idx).fillna(0.0)

    out["total_revenue_30d_usd"] = total(w30)
    out["prev_revenue_30d_usd"] = total(w60)
    out["total_revenue_90d_usd"] = total(w90)
    out["total_revenue_lifetime_usd"] = total(ok)
    out["transaction_count_30d"] = w30.groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)
    out["transaction_count_lifetime"] = ok.groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)
    out["avg_transaction_value_usd"] = safe_div(out["total_revenue_lifetime_usd"], out["transaction_count_lifetime"])
    out["revenue_momentum"] = safe_div(out["total_revenue_30d_usd"] - out["prev_revenue_30d_usd"], out["prev_revenue_30d_usd"])

    out["current_mrr_usd"] = mrr["mrr_usd"].reindex(idx).fillna(0.0)
    out["current_arr_usd"] = out["current_mrr_usd"] * 12
    out["active_subscription_count"] = mrr["active_subscription_count"].reindex(idx).fillna(0).astype(int)

    for col in ["has_active_subscription", "has_multiple_subscriptions", "primary_subscription_status",
                "primary_billing_period", "subscription_tenure_days", "next_billing_date",
                "days_until_next_billing", "next_billing_amount_usd"]:
        out[col] = sub[col]

    customer_created = view.customers.set_index("stripe_id")["created_at"]
    tenure = out["subscription_tenure_days"].copy()
    fallback = (pd.Timestamp(view.d, tz="UTC") - pd.Series(idx.map(customer_created), index=idx).dt.normalize()).dt.days
    out["subscription_tenure_days"] = tenure.fillna(fallback)

    out["sufficient_history"] = (
        (out["subscription_tenure_days"] >= hist["min_tenure_days"])
        | (out["transaction_count_lifetime"] >= hist["min_transactions"])
    )

    # ---- score -----------------------------------------------------------------------------
    w = rh["weights"]
    status_scores = rh["subscription_scores"]
    status = out["primary_subscription_status"].map(status_scores).fillna(status_scores["none"])
    sub_component = status.astype(float)

    momentum = out["revenue_momentum"].clip(-1, 1)
    momentum_component = (rh["momentum_neutral"] + momentum * rh["momentum_sensitivity"]).clip(0, 100)
    momentum_component = momentum_component.fillna(rh["momentum_neutral"])

    tenure_component = (out["subscription_tenure_days"].fillna(0) / rh["tenure_full_days"]).clip(0, 1) * 100

    score = (
        w["subscription"] * sub_component
        + w["payment"] * payment_score.reindex(idx).fillna(70)
        + w["momentum"] * momentum_component
        + w["tenure"] * tenure_component
    )
    out["revenue_health_score"] = score.clip(0, 100).round(2)
    out["revenue_health_classification"] = classify(out["revenue_health_score"], rh["classes"])
    return out
