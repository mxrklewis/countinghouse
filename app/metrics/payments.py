"""
Payment signals + payment health score (per customer, point in time).

covers: success rates, failure patterns (soft/hard declines), consecutive failures, card expiry,
overdue invoices / dunning, payment speed and recovery, refunds, disputes, fees.
"""

import numpy as np
import pandas as pd

from app.metrics.common import classify, days_between
from app.metrics.dataset import View


def _win(df: pd.DataFrame, col: str, cutoff: pd.Timestamp, days: int) -> pd.DataFrame:
    return df[(df[col] >= cutoff - pd.Timedelta(days=days)) & (df[col] < cutoff)]


def _rate(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype="float64")
    total = df.groupby("customer_stripe_id").size()
    ok = df[df["status"] == "succeeded"].groupby("customer_stripe_id").size().reindex(total.index).fillna(0)
    return ok / total


def card_expiry_days(view: View, idx: pd.Index) -> pd.Series:
    """days until the card used on the latest successful card payment expires (negative = expired)."""
    ch = view.charges
    ok = ch[(ch["status"] == "succeeded") & ch["card_exp_year"].notna() & ch["card_exp_month"].notna()]
    if ok.empty:
        return pd.Series(np.nan, index=idx)

    latest = ok.sort_values("created_at").drop_duplicates("customer_stripe_id", keep="last").set_index("customer_stripe_id")
    first_of_month = pd.to_datetime(
        {"year": latest["card_exp_year"].astype(int), "month": latest["card_exp_month"].astype(int), "day": 1},
        errors="coerce",
    )
    exp_end = (first_of_month + pd.offsets.MonthEnd(0)).dt.tz_localize("UTC")
    days = (exp_end - pd.Timestamp(view.d, tz="UTC")).dt.days
    return pd.Series(idx.map(days), index=idx)


def payment_frame(view: View, cfg: dict, idx: pd.Index) -> pd.DataFrame:
    pc, hv = cfg["payments"], cfg["payment_health"]
    c = view.cutoff
    out = pd.DataFrame(index=idx)
    out.index.name = "customer_stripe_id"

    ch = view.charges
    att = ch[ch["status"].isin(pc["attempt_statuses"])]
    a30, a90 = _win(att, "created_at", c, 30), _win(att, "created_at", c, 90)

    out["success_rate_30d"] = _rate(a30).reindex(idx)
    out["success_rate_90d"] = _rate(a90).reindex(idx)
    out["success_rate_lifetime"] = _rate(att).reindex(idx)
    out["attempts_30d"] = a30.groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)

    # ---- failures ------------------------------------------------------------------------
    f30 = a30[a30["status"] == "failed"].copy()
    out["failed_30d"] = f30.groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)
    f30["reason"] = f30["decline_reason"].fillna(f30["failure_code"]).fillna("unknown")
    soft, hard = set(pc["soft_decline_reasons"]), set(pc["hard_decline_reasons"])
    out["soft_declines_30d"] = f30[f30["reason"].isin(soft)].groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)
    out["hard_declines_30d"] = f30[f30["reason"].isin(hard)].groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)

    if f30.empty:
        out["top_failure_reason"] = None
    else:
        top = (f30.groupby(["customer_stripe_id", "reason"]).size().reset_index(name="n")
               .sort_values(["customer_stripe_id", "n"], ascending=[True, False]).drop_duplicates("customer_stripe_id")
               .set_index("customer_stripe_id")["reason"])
        out["top_failure_reason"] = out.index.map(top)

    # consecutive failures counted back from the most recent attempt
    if att.empty:
        out["consecutive_payment_failures"] = 0
    else:
        s = att.sort_values(["customer_stripe_id", "created_at"]).copy()
        s["rev"] = s.groupby("customer_stripe_id").cumcount(ascending=False)
        first_ok = s[s["status"] == "succeeded"].groupby("customer_stripe_id")["rev"].min()
        total = s.groupby("customer_stripe_id").size()
        consec = first_ok.reindex(total.index).fillna(total).astype(int)
        out["consecutive_payment_failures"] = consec.reindex(idx).fillna(0).astype(int)

    last_fail = att[att["status"] == "failed"].groupby("customer_stripe_id")["created_at"].max()
    last_ok = ch[ch["status"] == "succeeded"].groupby("customer_stripe_id")["created_at"].max()
    out["days_since_last_failed_payment"] = days_between(view.d, pd.Series(idx.map(last_fail), index=idx))
    out["days_since_last_success"] = days_between(view.d, pd.Series(idx.map(last_ok), index=idx))

    # ---- cards ---------------------------------------------------------------------------
    out["days_until_card_expiry"] = card_expiry_days(view, idx)
    out["card_expired"] = out["days_until_card_expiry"] < 0

    # ---- money out: refunds, disputes, fees ----------------------------------------------
    ok30 = _win(ch[ch["status"] == "succeeded"], "created_at", c, 30)
    ok90 = _win(ch[ch["status"] == "succeeded"], "created_at", c, 90)
    out["refunded_30d_usd"] = ok30.groupby("customer_stripe_id")["amount_refunded_usd"].sum().reindex(idx).fillna(0.0)
    out["fees_30d_usd"] = ok30.groupby("customer_stripe_id")["fee_usd"].sum().reindex(idx).fillna(0.0)
    out["disputed_90d_count"] = ok90[ok90["disputed"]].groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)

    # ---- invoices: overdue, dunning, speed, recovery -------------------------------------
    inv = view.invoices
    open_inv = inv[(inv["status"] == "open") & (inv["amount_remaining_usd"].fillna(0) > 0)].copy()
    due_ref = open_inv["due_date"].fillna(open_inv["finalized_at"]).fillna(open_inv["created_at"])
    overdue = open_inv[
        (open_inv["due_date"].notna() & (open_inv["due_date"] < c))
        | (open_inv["due_date"].isna() & (open_inv["attempt_count"].fillna(0) >= 1))
    ].copy()
    overdue["overdue_days"] = ((c - due_ref.loc[overdue.index]).dt.days).clip(lower=0)

    g = overdue.groupby("customer_stripe_id")
    out["overdue_invoice_count"] = g.size().reindex(idx).fillna(0).astype(int)
    out["overdue_amount_usd"] = g["amount_remaining_usd"].sum().reindex(idx).fillna(0.0)
    out["max_overdue_days"] = g["overdue_days"].max().reindex(idx)
    out["dunning_attempt_count"] = g["attempt_count"].sum().reindex(idx).fillna(0).astype(int)

    paid90 = _win(inv[(inv["status"] == "paid") & inv["paid_at"].notna()], "paid_at", c, 90).copy()
    paid90["days_to_pay"] = (paid90["paid_at"] - paid90["finalized_at"].fillna(paid90["created_at"])).dt.total_seconds() / 86400
    paid90["first_try"] = (paid90["attempt_count"].fillna(1) <= 1).astype(float)
    out["avg_days_to_payment"] = paid90.groupby("customer_stripe_id")["days_to_pay"].mean().reindex(idx)
    out["first_attempt_pay_rate_90d"] = paid90.groupby("customer_stripe_id")["first_try"].mean().reindex(idx)

    rec = _win(inv[(inv["status"] == "paid") & inv["paid_at"].notna()], "paid_at", c, 30)
    rec = rec[rec["attempt_count"].fillna(1) > 1]
    out["recovered_invoices_30d"] = rec.groupby("customer_stripe_id").size().reindex(idx).fillna(0).astype(int)
    out["recovered_amount_30d_usd"] = rec.groupby("customer_stripe_id")["amount_paid_usd"].sum().reindex(idx).fillna(0.0)

    # ---- score ---------------------------------------------------------------------------
    blend = (hv["success_weight_short"] * out["success_rate_30d"] + hv["success_weight_lifetime"] * out["success_rate_lifetime"])
    blend = blend.fillna(out["success_rate_lifetime"]).fillna(out["success_rate_30d"])
    base = (blend * 100).fillna(hv["neutral_score_without_attempts"])

    penalty = (
        np.minimum(out["consecutive_payment_failures"] * hv["per_consecutive_failure_penalty"], hv["max_consecutive_penalty"])
        + np.minimum(out["overdue_invoice_count"] * hv["per_overdue_invoice_penalty"], hv["max_overdue_penalty"])
        + np.minimum(out["disputed_90d_count"] * hv["per_dispute_penalty"], hv["max_dispute_penalty"])
    )
    out["payment_health_score"] = (base - penalty).clip(0, 100).round(2)
    out["payment_health_classification"] = classify(out["payment_health_score"], hv["classes"])
    return out
