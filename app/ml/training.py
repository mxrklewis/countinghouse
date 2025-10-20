"""
Training + backtesting orchestration (this is the part that matters, not the algorithm).

flow:  snapshot history (db) + labels (dataset) -> time split with purge -> fit candidates + a
       survival benchmark -> compare with the RULES on the same validation window -> register ->
       shadow (records predictions only) or active (influences blended score) by thresholds.
"""

from datetime import date, timedelta
from typing import Optional
from uuid import UUID

import numpy as np
import pandas as pd
from sqlalchemy import text

from app.core.config import get_config
from app.core.dates import utc_today
from app.core.logging import get_logger
from app.db.session import fetch_df, tenant_tx
from app.metrics.dataset import Dataset, load_dataset
from app.ml.backtest import by_class_table, calibration_table, evaluate_scores
from app.ml.base import TrainingData
from app.ml.estimators import build_estimator
from app.ml.features import featurize
from app.ml.labels import build_churn_labels, customer_lifetimes
from app.ml.registry import save_model

logger = get_logger("ml.training")

HISTORY_SQL = """
SELECT c.customer_stripe_id, c.calculation_date,
       c.mrr_usd, c.consecutive_payment_failures, c.total_failed_payments_30d, c.days_since_last_failed_payment,
       c.days_since_last_success, c.days_until_card_expiry, c.card_expired, c.subscription_past_due,
       c.has_cancellation_pending, c.days_until_cancellation, c.overdue_invoice_count, c.overdue_amount_usd,
       c.max_overdue_days, c.dunning_attempt_count, c.is_in_trial, c.days_until_trial_end,
       c.payment_failure_risk_score, c.card_expiry_risk_score, c.subscription_status_risk_score, c.dunning_risk_score,
       c.churn_risk_score, c.churn_risk_classification, c.blended_churn_score, c.ml_churn_probability,
       r.active_subscription_count, r.subscription_tenure_days, r.revenue_momentum, r.transaction_count_30d,
       r.primary_billing_period, p.success_rate_30d, p.success_rate_lifetime
FROM churn_risk_daily c
JOIN revenue_health_daily r ON r.tenant_id = c.tenant_id AND r.customer_stripe_id = c.customer_stripe_id
                           AND r.calculation_date = c.calculation_date
JOIN payment_health_daily p ON p.tenant_id = c.tenant_id AND p.customer_stripe_id = c.customer_stripe_id
                           AND p.calculation_date = c.calculation_date
WHERE c.tenant_id = :t AND c.calculation_date = ANY(:dates) AND c.mrr_usd > 0
"""


def _numeric(frame: pd.DataFrame) -> pd.DataFrame:
    skip = {"customer_stripe_id", "calculation_date", "primary_billing_period", "churn_risk_classification"}
    for c in frame.columns:
        if c not in skip and frame[c].dtype == object:
            converted = pd.to_numeric(frame[c], errors="coerce")
            if converted.notna().any() or frame[c].isna().all():
                frame[c] = converted
    return frame


def labeled_history(
    tenant_id: UUID, as_of: date, ds: Optional[Dataset] = None, cfg: Optional[dict] = None
) -> tuple[pd.DataFrame, Dataset, dict]:
    """snapshot rows (active customers) joined with their known outcome."""
    cfg = cfg or get_config("metrics", "ml")
    ml = cfg["ml"]
    H, stride = ml["horizon_days"], ml["stride_days"]

    with tenant_tx(tenant_id) as conn:
        dates = [r[0] for r in conn.execute(
            text("SELECT DISTINCT calculation_date FROM churn_risk_daily WHERE tenant_id = :t ORDER BY 1"), {"t": tenant_id}
        ).fetchall()]
        ds = ds or load_dataset(conn, tenant_id, as_of)

    usable = [d for d in dates[::stride] if d + timedelta(days=H) <= as_of]
    info = {"snapshot_dates": len(dates), "usable_dates": len(usable)}
    if len(usable) < 4:
        return pd.DataFrame(), ds, {**info, "reason": "not enough labeled snapshot history (run a backfill first)"}

    labels = build_churn_labels(ds, usable, H, cfg)
    with tenant_tx(tenant_id) as conn:
        hist = fetch_df(conn, HISTORY_SQL, {"t": tenant_id, "dates": usable})
    hist = _numeric(hist)

    frame = hist.merge(labels, on=["customer_stripe_id", "calculation_date"], how="inner")
    return frame, ds, info


def train_churn_models(
    tenant_id: UUID, *, as_of: Optional[date] = None, dataset: Optional[Dataset] = None, make_current: bool = True
) -> dict:
    cfg = get_config("metrics", "ml")
    ml = cfg["ml"]
    as_of = as_of or utc_today()
    H = ml["horizon_days"]

    frame, ds, info = labeled_history(tenant_id, as_of, dataset, cfg)
    if frame.empty:
        return {"status": "skipped", **info}

    if ml.get("exclude_pending_cancellation", True):
        frame = frame[~frame["has_cancellation_pending"].fillna(False).astype(bool)]

    n, pos = len(frame), int(frame["label"].sum())
    if n < ml["min_labeled_rows"] or pos < ml["min_positives"]:
        return {"status": "skipped", "reason": f"need >= {ml['min_labeled_rows']} rows and >= {ml['min_positives']} churn "
                                               f"events, have {n} rows / {pos} events", **info}

    # ---- time split with purge ------------------------------------------------------------
    all_dates = sorted(frame["calculation_date"].unique())
    split_date = all_dates[min(len(all_dates) - 1, max(1, int(len(all_dates) * (1 - ml["valid_fraction"]))))]
    train_mask = frame["calculation_date"] < split_date - timedelta(days=H)
    valid_mask = frame["calculation_date"] >= split_date
    train, valid = frame[train_mask], frame[valid_mask]

    if valid["label"].sum() < ml["min_validation_positives"] or train["label"].sum() < ml["min_validation_positives"] \
            or train["label"].nunique() < 2:
        return {"status": "skipped", "reason": "too few churn events in the train or validation window", **info,
                "train_rows": len(train), "valid_rows": len(valid)}

    features = ml["features"]
    X_all, X_tr, X_va = (featurize(f, features) for f in (frame, train, valid))
    y_tr, y_va = train["label"], valid["label"]

    lifetimes = customer_lifetimes(ds, train["calculation_date"].max() + timedelta(days=H))
    td_train = TrainingData(X_tr, y_tr, train["calculation_date"], H, lifetimes)

    # ---- candidates vs benchmarks ------------------------------------------------------------
    rules = evaluate_scores(y_va, valid["churn_risk_score"])
    results: dict[str, dict] = {}
    fitted: dict[str, object] = {}
    for name in [*ml["candidates"], "survival_km"]:
        est = build_estimator(name, ml).fit(td_train)
        p = est.predict_proba(X_va)
        results[name] = {"metrics": evaluate_scores(y_va, p, prob=p), "calibration": calibration_table(y_va, p)}
        fitted[name] = est

    metric = ml["selection_metric"]
    best_name = max(ml["candidates"], key=lambda k: results[k]["metrics"].get(metric) or -1)
    best_metrics = results[best_name]["metrics"]

    # ---- refit the winner on everything we know, keep score distribution for the 0-100 mapping ---
    final = build_estimator(best_name, ml).fit(TrainingData(X_all, frame["label"], frame["calculation_date"], H, lifetimes))
    final.reference_quantiles = np.quantile(final.predict_proba(X_all), np.linspace(0, 1, 101)).tolist()
    final.horizon_days = H

    act = ml["activation"]
    auc, rules_auc = best_metrics.get("roc_auc"), rules.get("roc_auc")
    beats_rules = auc is not None and (rules_auc is None or auc >= rules_auc + act["min_improvement_over_rules"])
    mode = "active" if (auc is not None and auc >= act["min_auc"] and beats_rules) else "shadow"
    reason = (f"auc {auc} vs rules {rules_auc} (needs >= {act['min_auc']} and rules + {act['min_improvement_over_rules']})")

    report = {
        "status": "trained", "estimator": best_name, "mode": mode, "mode_reason": reason,
        "horizon_days": H, "train_rows": len(train), "valid_rows": len(valid), "rows_total": n,
        "positives_total": pos, "split_date": split_date.isoformat(),
        "rules_baseline": rules, "candidates": {k: v["metrics"] for k, v in results.items()},
        "calibration": results[best_name]["calibration"], **info,
    }

    with tenant_tx(tenant_id) as conn:
        version = save_model(
            conn, tenant_id, ml["model_name"], final, estimator_name=best_name, feature_names=features,
            horizon_days=H, metrics=report, n_train=len(train), n_valid=len(valid), mode=mode, make_current=make_current,
        )
    report["version"] = version
    logger.info("model_trained", estimator=best_name, mode=mode, auc=auc, rules_auc=rules_auc, version=version)
    return report


def backtest_report(tenant_id: UUID, *, as_of: Optional[date] = None) -> dict:
    """does the stored risk score separate churners from stayers? (rules, and blended if a model ran)."""
    cfg = get_config("metrics", "ml")
    as_of = as_of or utc_today()
    frame, _, info = labeled_history(tenant_id, as_of, None, cfg)
    if frame.empty:
        return {"status": "skipped", **info}

    y = frame["label"]
    out = {
        "status": "ok", **info, "rows": len(frame), "horizon_days": cfg["ml"]["horizon_days"],
        "rules": evaluate_scores(y, frame["churn_risk_score"]),
        "rules_by_class": by_class_table(y, frame["churn_risk_classification"]),
    }
    scored = frame[frame["ml_churn_probability"].notna()]
    if len(scored):
        out["model"] = evaluate_scores(scored["label"], scored["ml_churn_probability"], prob=scored["ml_churn_probability"])
        out["blended"] = evaluate_scores(scored["label"], scored["blended_churn_score"])
    return out
