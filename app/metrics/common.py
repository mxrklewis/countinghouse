"""shared helpers for the metric modules."""

from datetime import date
from typing import Any, Optional

import numpy as np
import pandas as pd

CUSTOMER_KEY = "customer_stripe_id"


def days_between(d: date, series: pd.Series) -> pd.Series:
    """whole days from each timestamp up to day d (negative when the timestamp is after d)."""
    today = pd.Timestamp(d, tz="UTC")
    return (today - series.dt.normalize()).dt.days


def safe_div(a, b):
    a = pd.Series(a, dtype="float64") if not isinstance(a, pd.Series) else a.astype("float64")
    b = pd.Series(b, dtype="float64") if not isinstance(b, pd.Series) else b.astype("float64")
    out = a / b.replace(0, np.nan)
    return out.replace([np.inf, -np.inf], np.nan)


def classify(score: pd.Series, classes: list[dict], default: str = "unknown") -> pd.Series:
    """classes = [{min: 75, label: critical}, ...] in descending order of min."""
    ordered = sorted(classes, key=lambda c: c["min"], reverse=True)
    out = pd.Series(default, index=score.index, dtype="object")
    for c in reversed(ordered):
        out[score >= c["min"]] = c["label"]
    out[score.isna()] = default
    return out


def universe(view) -> pd.Index:
    """customers worth a snapshot row: anything with a charge, subscription or invoice."""
    ids = pd.concat([
        view.charges["customer_stripe_id"], view.subs["customer_stripe_id"], view.invoices["customer_stripe_id"],
    ]).dropna().unique()
    known = set(view.customers["stripe_id"])
    return pd.Index(sorted(i for i in ids if i in known), name=CUSTOMER_KEY)


def to_py(value: Any) -> Any:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, np.generic):
        return value.item()
    return value


def period_days(interval: pd.Series, count: pd.Series) -> pd.Series:
    base = interval.map({"day": 1.0, "week": 7.0, "month": 30.4375, "year": 365.25}).fillna(30.4375)
    return base * count.fillna(1.0)


def as_bool(series: pd.Series) -> pd.Series:
    """null -> False, without pandas' silent-downcast warning."""
    return series.astype("object").where(series.notna(), False).astype(bool)
