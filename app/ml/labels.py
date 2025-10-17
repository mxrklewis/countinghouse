"""Churn labels + customer lifetimes, both derived from the in-memory dataset."""

from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.metrics.dataset import Dataset
from app.metrics.mrr import customer_mrr


def build_churn_labels(ds: Dataset, dates: list[date], horizon_days: int, cfg: dict) -> pd.DataFrame:
    """
    label = 1 when a customer that has mrr on `d` has NONE `horizon_days` later.
    only dates whose outcome is already known (d + horizon <= data_as_of) can be labeled.
    """
    cache: dict[date, pd.Series] = {}

    def mrr_on(day: date) -> pd.Series:
        if day not in cache:
            cache[day] = customer_mrr(ds.at(day), cfg)["mrr_usd"]
        return cache[day]

    frames = []
    for d in dates:
        outcome_day = d + timedelta(days=horizon_days)
        if outcome_day > ds.data_as_of:
            continue
        now, later = mrr_on(d), mrr_on(outcome_day)
        active = now[now > 0].index
        label = (later.reindex(active).fillna(0.0) <= 0).astype(int)
        frames.append(pd.DataFrame({
            "customer_stripe_id": active, "calculation_date": d, "label": label.to_numpy(),
        }))

    if not frames:
        return pd.DataFrame(columns=["customer_stripe_id", "calculation_date", "label"])
    return pd.concat(frames, ignore_index=True)


def customer_lifetimes(ds: Dataset, as_of: date) -> pd.DataFrame:
    """
    one row per customer that ever subscribed: how long they lasted (days) and whether they left.
    customers still running at `as_of` are censored (event = 0).
    """
    view = ds.at(as_of)
    s = view.subs
    if s.empty:
        return pd.DataFrame(columns=["duration_days", "event"])

    running = s["status"].isin(["active", "trialing", "past_due", "unpaid", "paused"])
    g = s.assign(running=running).groupby("customer_stripe_id")
    start = g["start_date"].min()
    still_running = g["running"].any()
    last_end = g["ended_at"].max()

    end_ts = last_end.where(~still_running, pd.Timestamp(as_of, tz="UTC"))
    end_ts = end_ts.fillna(pd.Timestamp(as_of, tz="UTC"))
    duration = ((end_ts - start).dt.days).clip(lower=0)
    return pd.DataFrame({"duration_days": duration.astype(float), "event": (~still_running).astype(int)})
