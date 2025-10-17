"""
Feature engineering: ONE function used by training (history from the snapshot tables) and by
scoring (today's in-memory snapshot). identical code on both sides = no train/serve skew.
"""

import numpy as np
import pandas as pd

BILLING_PERIOD_DAYS = {"weekly": 7, "monthly": 30.4, "quarterly": 91, "semiannual": 182, "annual": 365, "multiyear": 730}
NO_EVENT_DAYS = 365      # "nothing is coming up" for days_until_* / days_since_* features

RAW_COLUMNS = [
    "mrr_usd", "active_subscription_count", "subscription_tenure_days", "success_rate_30d", "success_rate_lifetime",
    "consecutive_payment_failures", "total_failed_payments_30d", "days_since_last_failed_payment",
    "days_since_last_success", "days_until_card_expiry", "card_expired", "subscription_past_due",
    "has_cancellation_pending", "days_until_cancellation", "overdue_invoice_count", "overdue_amount_usd",
    "max_overdue_days", "dunning_attempt_count", "revenue_momentum", "transaction_count_30d", "is_in_trial",
    "days_until_trial_end", "primary_billing_period", "payment_failure_risk_score", "card_expiry_risk_score",
    "subscription_status_risk_score", "dunning_risk_score",
]


def _num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df:
        return pd.Series(np.nan, index=df.index)
    return pd.to_numeric(df[col], errors="coerce").astype("float64")


def featurize(wide: pd.DataFrame, feature_names: list[str]) -> pd.DataFrame:
    """wide: one row per (customer, date) with the snapshot columns listed in RAW_COLUMNS."""
    f = pd.DataFrame(index=wide.index)

    f["log_mrr"] = np.log1p(_num(wide, "mrr_usd").fillna(0).clip(lower=0))
    f["log_overdue_amount"] = np.log1p(_num(wide, "overdue_amount_usd").fillna(0).clip(lower=0))
    f["active_subscription_count"] = _num(wide, "active_subscription_count").fillna(0)
    f["subscription_tenure_days"] = _num(wide, "subscription_tenure_days").fillna(0).clip(lower=0)
    f["success_rate_30d"] = _num(wide, "success_rate_30d")          # NaN allowed: imputed by the model
    f["success_rate_lifetime"] = _num(wide, "success_rate_lifetime")
    f["revenue_momentum"] = _num(wide, "revenue_momentum").clip(-1, 5)

    for col in ["consecutive_payment_failures", "total_failed_payments_30d", "overdue_invoice_count",
                "dunning_attempt_count", "transaction_count_30d", "max_overdue_days"]:
        f[col] = _num(wide, col).fillna(0)

    # "days until / since" fields: no event means far away, never a missing value
    for col in ["days_since_last_failed_payment", "days_since_last_success", "days_until_card_expiry",
                "days_until_cancellation", "days_until_trial_end"]:
        f[col] = _num(wide, col).fillna(NO_EVENT_DAYS).clip(-NO_EVENT_DAYS, NO_EVENT_DAYS)

    for col in ["card_expired", "subscription_past_due", "has_cancellation_pending", "is_in_trial"]:
        f[col] = wide[col].astype("object").where(wide[col].notna(), False).astype(bool).astype(float) if col in wide else 0.0

    period = wide["primary_billing_period"].map(BILLING_PERIOD_DAYS) if "primary_billing_period" in wide else np.nan
    f["billing_period_days"] = pd.to_numeric(period, errors="coerce").fillna(30.4)

    for col in ["payment_failure_risk_score", "card_expiry_risk_score", "subscription_status_risk_score", "dunning_risk_score"]:
        f[col] = _num(wide, col).fillna(0)

    missing = [c for c in feature_names if c not in f]
    if missing:
        raise KeyError(f"unknown feature(s) in config ml.features: {missing}")
    return f[feature_names]


def wide_from_snapshots(revenue: pd.DataFrame, payment: pd.DataFrame, churn: pd.DataFrame) -> pd.DataFrame:
    """in-memory snapshot frames (indexed by customer) -> one wide frame."""
    wide = churn.copy()
    for col in ["subscription_tenure_days", "primary_billing_period", "transaction_count_30d", "revenue_momentum",
                "active_subscription_count"]:
        wide[col] = revenue[col]
    for col in ["success_rate_30d", "success_rate_lifetime"]:
        wide[col] = payment[col]
    return wide
