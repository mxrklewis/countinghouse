"""
Rule based churn risk (the explainable baseline every model has to beat).

six components, each 0-100, weighted (config risk.weights). the composite is never lower than
`max_floor_factor` x the worst single component, so one critical signal cannot be averaged away.
"""

import numpy as np
import pandas as pd

from app.metrics.common import classify

COMPONENTS = {
    "payment_failure": "payment_failure_risk_score",
    "card_expiry": "card_expiry_risk_score",
    "cancellation": "cancellation_risk_score",
    "subscription_status": "subscription_status_risk_score",
    "dunning": "dunning_risk_score",
    "silent": "silent_churn_score",
}

DRIVER_LABELS = {
    "payment_failure": "payment_failures",
    "card_expiry": "card_expiry",
    "cancellation": "cancellation_pending",
    "subscription_status": "subscription_status",
    "dunning": "overdue_invoices",
    "silent": "silent_churn",
}


def _card_expiry_score(days: pd.Series, bands: list[dict]) -> pd.Series:
    out = pd.Series(0.0, index=days.index)
    assigned = pd.Series(False, index=days.index)
    for band in sorted(bands, key=lambda b: b["max_days"]):
        hit = days.notna() & ~assigned & (days <= band["max_days"])
        out[hit] = band["score"]
        assigned |= hit
    return out


def churn_frame(
    cfg: dict, idx: pd.Index, mrr: pd.Series, sub: pd.DataFrame, pay: pd.DataFrame, lifetime_value: pd.Series,
    lifetime_tx: pd.Series,
) -> pd.DataFrame:
    r = cfg["risk"]
    out = pd.DataFrame(index=idx)
    out.index.name = "customer_stripe_id"

    live = sub["has_active_subscription"].astype(bool)

    # ---- components ------------------------------------------------------------------------
    pf = (pay["consecutive_payment_failures"] * r["per_consecutive_failure"] + pay["failed_30d"] * r["per_failed_30d"])
    recent = pay["days_since_last_failed_payment"].between(0, r["recent_failure_days"])
    pf = (pf + np.where(recent & (pay["consecutive_payment_failures"] > 0), r["recent_failure_bonus"], 0)).clip(0, 100)
    out["payment_failure_risk_score"] = pf

    out["card_expiry_risk_score"] = _card_expiry_score(pay["days_until_card_expiry"], cfg["cards"]["expiry_bands"])

    canc = pd.Series(0.0, index=idx)
    pending = sub["has_cancellation_pending"].astype(bool)
    canc[pending] = r["cancellation_pending_score"]
    canc[pending & (sub["days_until_cancellation"] <= r["cancellation_imminent_days"])] = r["cancellation_imminent_score"]
    out["cancellation_risk_score"] = canc

    out["subscription_status_risk_score"] = sub["worst_status"].map(r["status_scores"]).fillna(0.0).astype(float)

    dn = r["dunning"]
    out["dunning_risk_score"] = (
        pay["overdue_invoice_count"] * dn["per_overdue_invoice"]
        + np.minimum(pay["max_overdue_days"].fillna(0), dn["overdue_day_cap"]) * dn["per_overdue_day"]
        + pay["dunning_attempt_count"] * dn["per_attempt"]
    ).clip(0, 100)

    sc = r["silent_churn"]
    threshold = np.maximum(sc["min_days"], sc["period_multiplier"] * sub["billing_period_days"].fillna(30.4375))
    silent = (
        live & (mrr > 0) & (lifetime_tx > 0)
        & (sub["primary_collection_method"] == "charge_automatically")
        & (pay["days_since_last_success"] > threshold)
        & ~sub["is_in_trial"].astype(bool)
    )
    out["is_silent_churn"] = silent
    out["silent_churn_score"] = np.where(silent, sc["score"], 0.0)

    # ---- composite ----------------------------------------------------------------------------
    w = r["weights"]
    cols = {k: out[v] for k, v in COMPONENTS.items()}
    weighted = sum(w[k] * s for k, s in cols.items())
    worst = pd.concat(cols, axis=1).max(axis=1)
    score = np.maximum(weighted, r["max_floor_factor"] * worst).clip(0, 100)

    out["churn_risk_score"] = np.where(live, score, 0.0).round(2)
    out["churn_risk_classification"] = classify(out["churn_risk_score"], r["classes"])
    out.loc[~live, "churn_risk_classification"] = "inactive"

    drivers = pd.concat(cols, axis=1)
    top = drivers.idxmax(axis=1).map(DRIVER_LABELS)
    out["primary_risk_driver"] = np.where((drivers.max(axis=1) > 0) & live, top, None)

    # ---- passthrough fields the reports need ------------------------------------------------------
    out["mrr_usd"] = mrr.reindex(idx).fillna(0.0)
    out["lifetime_value_usd"] = lifetime_value.reindex(idx).fillna(0.0)
    for col in ["consecutive_payment_failures", "days_since_last_failed_payment", "days_since_last_success",
                "days_until_card_expiry", "card_expired", "overdue_invoice_count", "overdue_amount_usd",
                "max_overdue_days", "dunning_attempt_count"]:
        out[col] = pay[col]
    out["total_failed_payments_30d"] = pay["failed_30d"]
    for col in ["subscription_past_due", "subscription_paused", "has_cancellation_pending", "days_since_cancel_clicked",
                "days_until_cancellation", "is_in_trial", "days_until_trial_end", "trial_without_payment_method"]:
        out[col] = sub[col]

    active_mrr = out.loc[out["mrr_usd"] > 0, "mrr_usd"]
    hv = cfg["high_value"]
    threshold_mrr = max(hv["min_mrr_usd"], active_mrr.quantile(hv["percentile"])) if len(active_mrr) else hv["min_mrr_usd"]
    out["is_high_value_customer"] = out["mrr_usd"] >= threshold_mrr

    # model columns are filled later by ml.scoring (nullable until a model exists)
    out["ml_churn_probability"] = np.nan
    out["ml_risk_score"] = np.nan
    out["ml_model_version"] = None
    out["ml_model_mode"] = None
    out["ml_top_drivers"] = None
    out["blended_churn_score"] = out["churn_risk_score"]
    out["blended_classification"] = out["churn_risk_classification"]
    return out
