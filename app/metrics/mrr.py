"""MRR per customer at a point in time."""

import pandas as pd

from app.metrics.dataset import View


def customer_mrr(view: View, cfg: dict) -> pd.DataFrame:
    """index: customer_stripe_id | columns: mrr_usd, active_subscription_count, fx_missing_items"""
    statuses = cfg["mrr"]["statuses"]
    subs = view.subs[view.subs["status"].isin(statuses)]

    if subs.empty:
        return pd.DataFrame(
            {"mrr_usd": pd.Series(dtype="float64"), "active_subscription_count": pd.Series(dtype="int64"),
             "fx_missing_items": pd.Series(dtype="int64")},
            index=pd.Index([], name="customer_stripe_id"),
        )

    items = view.items.merge(
        subs[["stripe_id", "customer_stripe_id"]], left_on="subscription_stripe_id", right_on="stripe_id", suffixes=("", "_sub")
    )
    items["monthly_usd"] = items["monthly_usd"].fillna(0.0)

    mrr = items.groupby("customer_stripe_id").agg(
        mrr_usd=("monthly_usd", "sum"), fx_missing_items=("fx_missing", "sum"),
    )
    counts = subs.groupby("customer_stripe_id").size().rename("active_subscription_count")

    out = mrr.join(counts, how="outer").fillna(0)
    out["active_subscription_count"] = out["active_subscription_count"].astype("int64")
    out["fx_missing_items"] = out["fx_missing_items"].astype("int64")
    out.index.name = "customer_stripe_id"
    return out[["mrr_usd", "active_subscription_count", "fx_missing_items"]]


def first_subscription_start(view: View) -> pd.Series:
    """first time each customer ever had a subscription (used to tell new from reactivated)."""
    return view.subs.groupby("customer_stripe_id")["start_date"].min()
