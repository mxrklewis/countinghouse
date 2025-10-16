"""Subscription derived signals per customer: status, cancellation, trial, billing cadence."""

import numpy as np
import pandas as pd

from app.metrics.common import as_bool, days_between, period_days
from app.metrics.dataset import LIVE_STATUSES, View

_STATUS_PRIORITY = {"unpaid": 5, "past_due": 4, "paused": 3, "trialing": 2, "active": 1}


def subscription_signals(view: View, cfg: dict, idx: pd.Index, mrr: pd.DataFrame) -> pd.DataFrame:
    d = view.d
    live = view.subs[view.subs["status"].isin(LIVE_STATUSES)].copy()
    out = pd.DataFrame(index=idx)
    out.index.name = "customer_stripe_id"

    if live.empty:
        for col, default in [
            ("has_active_subscription", False), ("has_multiple_subscriptions", False),
            ("subscription_past_due", False), ("subscription_paused", False), ("worst_status", None),
            ("primary_subscription_status", None), ("primary_billing_period", None), ("billing_period_days", np.nan),
            ("subscription_tenure_days", np.nan), ("next_billing_date", pd.NaT), ("days_until_next_billing", np.nan),
            ("next_billing_amount_usd", np.nan), ("has_cancellation_pending", False),
            ("days_until_cancellation", np.nan), ("days_since_cancel_clicked", np.nan), ("is_in_trial", False),
            ("days_until_trial_end", np.nan), ("trial_without_payment_method", False),
            ("primary_collection_method", None),
        ]:
            out[col] = default
        return out

    # subscription level mrr + dominant item (billing cadence)
    item = view.items.copy()
    item["monthly_usd"] = item["monthly_usd"].fillna(0.0)
    item["period_days"] = period_days(item["billing_interval"] if "billing_interval" in item else pd.Series("month", index=item.index),
                                      item["interval_count"])
    top_item = item.sort_values("monthly_usd", ascending=False).drop_duplicates("subscription_stripe_id")
    sub_mrr = item.groupby("subscription_stripe_id")["monthly_usd"].sum().rename("sub_mrr")
    live = live.merge(sub_mrr, left_on="stripe_id", right_index=True, how="left")
    live = live.merge(top_item[["subscription_stripe_id", "period_days"]], left_on="stripe_id",
                      right_on="subscription_stripe_id", how="left")
    live["sub_mrr"] = live["sub_mrr"].fillna(0.0)
    live["period_days"] = live["period_days"].fillna(30.4375)

    live["priority"] = live["status"].map(_STATUS_PRIORITY).fillna(0)
    g = live.groupby("customer_stripe_id")

    worst = live.sort_values(["customer_stripe_id", "priority"], ascending=[True, False]).drop_duplicates("customer_stripe_id")
    primary = live.sort_values(["customer_stripe_id", "sub_mrr"], ascending=[True, False]).drop_duplicates("customer_stripe_id").set_index("customer_stripe_id")
    worst = worst.set_index("customer_stripe_id")

    out["has_active_subscription"] = out.index.isin(live["customer_stripe_id"])
    out["has_multiple_subscriptions"] = as_bool(pd.Series(out.index.map(g.size().gt(1)), index=out.index))
    out["worst_status"] = out.index.map(worst["status"])
    out["subscription_past_due"] = out["worst_status"].isin(["past_due", "unpaid"])
    out["subscription_paused"] = out["worst_status"].eq("paused")
    out["primary_subscription_status"] = out.index.map(primary["status"])
    out["primary_collection_method"] = out.index.map(primary["collection_method"])
    out["billing_period_days"] = out.index.map(primary["period_days"])
    out["primary_billing_period"] = pd.cut(
        out["billing_period_days"], bins=[0, 10, 45, 100, 200, 400, 10_000],
        labels=["weekly", "monthly", "quarterly", "semiannual", "annual", "multiyear"],
    ).astype(object)

    first_start = live.groupby("customer_stripe_id")["start_date"].min()
    out["subscription_tenure_days"] = days_between(d, pd.Series(out.index.map(first_start), index=out.index))

    nb = live.groupby("customer_stripe_id")["next_billing"].min()
    out["next_billing_date"] = pd.Series(out.index.map(nb), index=out.index)
    out["days_until_next_billing"] = -days_between(d, out["next_billing_date"])
    amount = primary["sub_mrr"] * (primary["period_days"] / 30.4375)
    out["next_billing_amount_usd"] = out.index.map(amount)
    out["next_billing_date"] = out["next_billing_date"].dt.date

    # cancellation
    pending = live[live["cancel_known"] & (live["cancel_at_period_end"] | live["cancel_at"].notna())]
    out["has_cancellation_pending"] = out.index.isin(pending["customer_stripe_id"])
    end = pending.groupby("customer_stripe_id")["scheduled_end"].min()
    out["days_until_cancellation"] = -days_between(d, pd.Series(out.index.map(end), index=out.index))
    clicked = pending.groupby("customer_stripe_id")["canceled_at"].max()
    out["days_since_cancel_clicked"] = days_between(d, pd.Series(out.index.map(clicked), index=out.index))

    # trials
    trial = live[live["status"] == "trialing"]
    out["is_in_trial"] = out.index.isin(trial["customer_stripe_id"])
    te = trial.groupby("customer_stripe_id")["trial_end"].min()
    out["days_until_trial_end"] = -days_between(d, pd.Series(out.index.map(te), index=out.index))

    has_pm_sub = trial.groupby("customer_stripe_id")["has_payment_method"].any()
    cust_pm = view.customers.set_index("stripe_id")["has_default_payment_method"]
    sub_pm = as_bool(pd.Series(out.index.map(has_pm_sub), index=out.index))
    cust_has = as_bool(pd.Series(out.index.map(cust_pm), index=out.index))
    out["trial_without_payment_method"] = out["is_in_trial"] & ~sub_pm & ~cust_has

    return out
