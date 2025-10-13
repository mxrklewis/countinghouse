"""Account level health = customer snapshots grouped by account_id."""

import numpy as np
import pandas as pd

from app.metrics.common import classify, safe_div
from app.metrics.snapshot import Snapshots


def account_frame(snaps: Snapshots, cfg: dict) -> pd.DataFrame:
    ah = cfg["account_health"]
    rev, pay, churn = snaps.revenue, snaps.payment, snaps.churn

    df = pd.DataFrame({
        "account_id": churn["account_id"],
        "mrr": rev["current_mrr_usd"],
        "rev30": rev["total_revenue_30d_usd"],
        "prev30": rev["prev_revenue_30d_usd"],
        "active": rev["current_mrr_usd"] > 0,
        "attempts": pay["attempts_30d"],
        "failed": pay["failed_30d"],
        "overdue": churn["overdue_amount_usd"],
        "score": churn["blended_churn_score"],
        "last_success": churn["days_since_last_success"],
        "at_risk": churn["blended_classification"].isin(cfg["portfolio"]["at_risk_classes"]),
    }).dropna(subset=["account_id"])

    if df.empty:
        return pd.DataFrame()

    df["wscore"] = df["score"].fillna(0) * df["mrr"]
    df["at_risk_mrr"] = np.where(df["at_risk"], df["mrr"], 0.0)
    df["last_success_active"] = df["last_success"].where(df["active"])

    g = df.groupby("account_id")
    out = pd.DataFrame({
        "customer_count": g.size(),
        "active_customer_count": g["active"].sum().astype(int),
        "mrr_usd": g["mrr"].sum(),
        "revenue_30d_usd": g["rev30"].sum(),
        "prev_revenue_30d_usd": g["prev30"].sum(),
        "failed_payments_30d": g["failed"].sum().astype(int),
        "overdue_amount_usd": g["overdue"].sum(),
        "max_customer_churn_score": g["score"].max(),
        "at_risk_mrr_usd": g["at_risk_mrr"].sum(),
        "days_since_last_success": g["last_success_active"].min(),
    })
    out["arr_usd"] = out["mrr_usd"] * 12
    out["revenue_momentum"] = safe_div(out["revenue_30d_usd"] - out["prev_revenue_30d_usd"], out["prev_revenue_30d_usd"])
    attempts = g["attempts"].sum()
    out["payment_success_rate_30d"] = safe_div(attempts - out["failed_payments_30d"], attempts)
    out["mrr_weighted_churn_score"] = safe_div(g["wscore"].sum(), out["mrr_usd"]).fillna(out["max_customer_churn_score"]).round(2)
    out["churn_risk_classification"] = classify(out["mrr_weighted_churn_score"], cfg["risk"]["classes"])

    pay_c = (out["payment_success_rate_30d"] * 100).fillna(70)
    mom_c = (cfg["revenue_health"]["momentum_neutral"] + out["revenue_momentum"].clip(-1, 1) * 100).clip(0, 100).fillna(60)
    risk_c = (100 - out["mrr_weighted_churn_score"]).clip(0, 100)
    w = ah["weights"]
    out["health_score"] = (w["payment"] * pay_c + w["momentum"] * mom_c + w["risk"] * risk_c).clip(0, 100).round(2)
    out["health_classification"] = classify(out["health_score"], ah["classes"])
    out.index.name = "account_id"
    return out.reset_index()
