"""
Read model for the api. everything here reads snapshot tables, nothing is recalculated.
personal data is decrypted only for the single-customer views and customer lists, never stored in alerts.
"""

from datetime import date, timedelta
from typing import Any, Optional
from uuid import UUID

import pandas as pd
from sqlalchemy import Connection

from app.core.crypto import get_crypto, mask_email
from app.db.session import fetch_all, fetch_one
from app.reporting.forecast import forecast_mrr
from app.reporting.recommendations import build_action_plan

SORTS = {
    "risk": "c.blended_churn_score DESC NULLS LAST", "mrr": "c.mrr_usd DESC", "ltv": "c.lifetime_value_usd DESC",
    "failures": "c.consecutive_payment_failures DESC", "overdue": "c.overdue_amount_usd DESC",
}


def latest_date(conn: Connection, tenant_id: UUID) -> Optional[date]:
    row = fetch_one(conn, "SELECT max(calculation_date) AS d FROM portfolio_metrics_daily WHERE tenant_id = :t", {"t": tenant_id})
    return row["d"] if row else None


def _display(row: dict, crypto) -> dict:
    name, email = crypto.decrypt(row.pop("name_enc", None)), crypto.decrypt(row.pop("email_enc", None))
    row["display_name"] = name or mask_email(email) or row.get("customer_stripe_id")
    row["email_masked"] = mask_email(email)
    return row


# ---- portfolio ----------------------------------------------------------------------------------

def portfolio_overview(conn: Connection, tenant_id: UUID, d: Optional[date] = None) -> Optional[dict]:
    d = d or latest_date(conn, tenant_id)
    if not d:
        return None
    now = fetch_one(conn, "SELECT * FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date = :d", {"t": tenant_id, "d": d})
    if not now:
        return None
    prior = fetch_one(
        conn,
        """SELECT * FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date <= :d
           ORDER BY calculation_date DESC LIMIT 1""",
        {"t": tenant_id, "d": d - timedelta(days=30)},
    )
    changes = {}
    if prior:
        for k in ("mrr_usd", "active_customers", "arpa_usd"):
            if now.get(k) is not None and prior.get(k):
                changes[f"{k}_change_30d_pct"] = float((now[k] - prior[k]) / prior[k])
    return {"calculation_date": d, "metrics": now, "changes_30d": changes}


def portfolio_series(conn: Connection, tenant_id: UUID, start: date, end: date) -> list[dict]:
    return fetch_all(
        conn,
        "SELECT * FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date BETWEEN :s AND :e ORDER BY calculation_date",
        {"t": tenant_id, "s": start, "e": end},
    )


def mrr_movements(conn: Connection, tenant_id: UUID, start: date, end: date, grain: str = "month") -> list[dict]:
    if grain == "day":
        return fetch_all(
            conn,
            "SELECT * FROM mrr_movements_daily WHERE tenant_id = :t AND calculation_date BETWEEN :s AND :e ORDER BY calculation_date",
            {"t": tenant_id, "s": start, "e": end},
        )
    return fetch_all(
        conn,
        """
        SELECT date_trunc('month', calculation_date)::date AS period,
               (array_agg(opening_mrr_usd ORDER BY calculation_date))[1]        AS opening_mrr_usd,
               sum(new_mrr_usd) AS new_mrr_usd, sum(expansion_mrr_usd) AS expansion_mrr_usd,
               sum(contraction_mrr_usd) AS contraction_mrr_usd, sum(churned_mrr_usd) AS churned_mrr_usd,
               sum(reactivation_mrr_usd) AS reactivation_mrr_usd,
               (array_agg(closing_mrr_usd ORDER BY calculation_date DESC))[1]   AS closing_mrr_usd,
               sum(net_new_mrr_usd) AS net_new_mrr_usd, sum(new_customers) AS new_customers,
               sum(churned_customers) AS churned_customers, count(*) AS days_covered
        FROM mrr_movements_daily WHERE tenant_id = :t AND calculation_date BETWEEN :s AND :e
        GROUP BY 1 ORDER BY 1
        """,
        {"t": tenant_id, "s": start, "e": end},
    )


def cohorts(conn: Connection, tenant_id: UUID) -> list[dict]:
    rows = fetch_all(conn, "SELECT * FROM cohort_retention WHERE tenant_id = :t ORDER BY cohort_month, months_since", {"t": tenant_id})
    for r in rows:
        r["logo_retention"] = float(r["active_customers"] / r["cohort_size"]) if r["cohort_size"] else None
        r["revenue_retention"] = float(r["active_mrr_usd"] / r["cohort_mrr_usd"]) if r["cohort_mrr_usd"] else None
    return rows


def forecast(conn: Connection, tenant_id: UUID, horizon_days: int = 90) -> dict:
    rows = fetch_all(conn, "SELECT calculation_date, mrr_usd FROM portfolio_metrics_daily WHERE tenant_id = :t ORDER BY calculation_date", {"t": tenant_id})
    if not rows:
        return {"status": "insufficient_history", "points": []}
    series = pd.Series([float(r["mrr_usd"]) for r in rows], index=[r["calculation_date"] for r in rows])
    return forecast_mrr(series, horizon_days)


def renewals(conn: Connection, tenant_id: UUID, days: int = 60) -> list[dict]:
    """what renews when: subscriptions by week with the amount that will be billed."""
    return fetch_all(
        conn,
        """
        WITH sub_amount AS (
            SELECT s.stripe_id, s.current_period_end,
                   sum(i.monthly_usd * CASE i.billing_interval
                         WHEN 'year' THEN 12 * i.interval_count WHEN 'month' THEN i.interval_count
                         WHEN 'week' THEN i.interval_count * 12.0 / 52 WHEN 'day' THEN i.interval_count * 12.0 / 365.25
                         ELSE i.interval_count END) AS amount_usd
            FROM subscriptions s JOIN subscription_items i
              ON i.tenant_id = s.tenant_id AND i.subscription_stripe_id = s.stripe_id
            WHERE s.tenant_id = :t AND s.status IN ('active', 'past_due')
              AND s.current_period_end >= now() AND s.current_period_end < now() + make_interval(days => :days)
              AND NOT s.cancel_at_period_end
            GROUP BY s.stripe_id, s.current_period_end
        )
        SELECT date_trunc('week', current_period_end)::date AS week, count(*) AS renewals, sum(amount_usd) AS amount_usd
        FROM sub_amount GROUP BY 1 ORDER BY 1
        """,
        {"t": tenant_id, "days": days},
    )


def receivables_aging(conn: Connection, tenant_id: UUID) -> list[dict]:
    """open invoices bucketed by how overdue they are (cash you are still waiting for)."""
    return fetch_all(
        conn,
        """
        SELECT bucket, count(*) AS invoices, sum(amount_remaining_usd) AS amount_usd FROM (
          SELECT amount_remaining_usd,
                 CASE WHEN due_date IS NULL AND attempt_count = 0 THEN 'not_due'
                      WHEN coalesce(due_date, finalized_at, created_at) >= now() THEN 'not_due'
                      WHEN now() - coalesce(due_date, finalized_at, created_at) <= interval '30 days' THEN '1_30_days'
                      WHEN now() - coalesce(due_date, finalized_at, created_at) <= interval '60 days' THEN '31_60_days'
                      ELSE '60_plus_days' END AS bucket
          FROM invoices WHERE tenant_id = :t AND status = 'open' AND amount_remaining_usd > 0
        ) x GROUP BY bucket ORDER BY bucket
        """,
        {"t": tenant_id},
    )


# ---- customers ----------------------------------------------------------------------------------

def customers(
    conn: Connection, tenant_id: UUID, d: Optional[date] = None, *, risk: Optional[str] = None, min_mrr: float = 0,
    account_id: Optional[UUID] = None, sort: str = "risk", limit: int = 50, offset: int = 0,
) -> dict:
    d = d or latest_date(conn, tenant_id)
    if not d:
        return {"calculation_date": None, "total": 0, "items": []}
    order = SORTS.get(sort, SORTS["risk"])
    params = {"t": tenant_id, "d": d, "risk": risk, "min_mrr": min_mrr, "acc": account_id, "limit": limit, "offset": offset}
    where = """c.tenant_id = :t AND c.calculation_date = :d AND c.mrr_usd >= :min_mrr
               AND (CAST(:risk AS text) IS NULL OR c.blended_classification = :risk)
               AND (CAST(:acc AS uuid) IS NULL OR c.account_id = :acc)"""

    total = fetch_one(conn, f"SELECT count(*) AS n FROM churn_risk_daily c WHERE {where}", params)["n"]
    rows = fetch_all(
        conn,
        f"""
        SELECT c.customer_stripe_id, c.account_id, c.mrr_usd, c.lifetime_value_usd, c.churn_risk_score, c.churn_risk_classification,
               c.blended_churn_score, c.blended_classification, c.primary_risk_driver, c.ml_churn_probability,
               c.consecutive_payment_failures, c.days_until_card_expiry, c.has_cancellation_pending,
               c.overdue_amount_usd, c.is_high_value_customer, cu.name_enc, cu.email_enc
        FROM churn_risk_daily c JOIN customers cu ON cu.tenant_id = c.tenant_id AND cu.stripe_id = c.customer_stripe_id
        WHERE {where} ORDER BY {order} LIMIT :limit OFFSET :offset
        """,
        params,
    )
    crypto = get_crypto()
    return {"calculation_date": d, "total": total, "items": [_display(r, crypto) for r in rows]}


def customer_detail(conn: Connection, tenant_id: UUID, stripe_id: str, d: Optional[date] = None, history_days: int = 90) -> Optional[dict]:
    d = d or latest_date(conn, tenant_id)
    profile = fetch_one(
        conn,
        """SELECT stripe_id AS customer_stripe_id, id AS internal_id, account_id, country, currency, delinquent,
                  created_at, name_enc, email_enc FROM customers WHERE tenant_id = :t AND stripe_id = :s""",
        {"t": tenant_id, "s": stripe_id},
    )
    if not profile:
        return None

    key = {"t": tenant_id, "s": stripe_id, "d": d}
    one = lambda tbl: fetch_one(conn, f"SELECT * FROM {tbl} WHERE tenant_id = :t AND customer_stripe_id = :s AND calculation_date = :d", key)  # noqa: E731
    history = fetch_all(
        conn,
        """SELECT c.calculation_date, c.mrr_usd, c.churn_risk_score, c.blended_churn_score, c.ml_churn_probability,
                  p.success_rate_30d
           FROM churn_risk_daily c JOIN payment_health_daily p USING (tenant_id, customer_stripe_id, calculation_date)
           WHERE c.tenant_id = :t AND c.customer_stripe_id = :s AND c.calculation_date BETWEEN :a AND :d
           ORDER BY c.calculation_date""",
        {**key, "a": (d or date.today()) - timedelta(days=history_days)},
    )
    alerts = fetch_all(
        conn,
        """SELECT severity, rule_id, message, insight, recommendation, amount_at_risk_usd FROM alerts
           WHERE tenant_id = :t AND entity_type = 'customer' AND entity_id = :s AND calculation_date = :d""",
        key,
    )
    return {
        "profile": _display(profile, get_crypto()), "calculation_date": d,
        "revenue": one("revenue_health_daily"), "payment": one("payment_health_daily"), "churn": one("churn_risk_daily"),
        "history": history, "alerts": alerts,
    }


# ---- accounts -----------------------------------------------------------------------------------

def accounts(conn: Connection, tenant_id: UUID, d: Optional[date] = None, sort: str = "mrr", limit: int = 50, offset: int = 0) -> dict:
    d = d or latest_date(conn, tenant_id)
    if not d:
        return {"calculation_date": None, "total": 0, "items": []}
    order = {"mrr": "h.mrr_usd DESC", "risk": "h.at_risk_mrr_usd DESC", "health": "h.health_score ASC"}.get(sort, "h.mrr_usd DESC")
    p = {"t": tenant_id, "d": d, "limit": limit, "offset": offset}
    total = fetch_one(conn, "SELECT count(*) AS n FROM account_health_daily WHERE tenant_id = :t AND calculation_date = :d", p)["n"]
    rows = fetch_all(
        conn,
        f"""SELECT a.id AS account_id, a.name, a.domain, a.source, h.* FROM account_health_daily h
            JOIN accounts a ON a.id = h.account_id WHERE h.tenant_id = :t AND h.calculation_date = :d
            ORDER BY {order} LIMIT :limit OFFSET :offset""",
        p,
    )
    return {"calculation_date": d, "total": total, "items": rows}


def account_detail(conn: Connection, tenant_id: UUID, account_id: UUID, d: Optional[date] = None) -> Optional[dict]:
    d = d or latest_date(conn, tenant_id)
    acc = fetch_one(
        conn,
        """SELECT a.id AS account_id, a.name, a.domain, a.source, h.* FROM accounts a
           LEFT JOIN account_health_daily h ON h.account_id = a.id AND h.calculation_date = :d
           WHERE a.tenant_id = :t AND a.id = :a""",
        {"t": tenant_id, "a": account_id, "d": d},
    )
    if not acc:
        return None
    members = customers(conn, tenant_id, d, account_id=account_id, sort="mrr", limit=200)
    alerts = fetch_all(
        conn,
        """SELECT severity, rule_id, message, recommendation, amount_at_risk_usd FROM alerts
           WHERE tenant_id = :t AND entity_type = 'account' AND entity_id = :a AND calculation_date = :d""",
        {"t": tenant_id, "a": str(account_id), "d": d},
    )
    return {"account": acc, "customers": members["items"], "alerts": alerts}


# ---- alerts + plan ------------------------------------------------------------------------------

def alerts(
    conn: Connection, tenant_id: UUID, d: Optional[date] = None, *, severity: Optional[str] = None,
    entity_type: Optional[str] = None, limit: int = 100,
) -> dict:
    d = d or latest_date(conn, tenant_id)
    rows = fetch_all(
        conn,
        """
        SELECT entity_type, entity_id, rule_id, severity, category, impact_type, message, insight, recommendation,
               amount_at_risk_usd, calculation_date
        FROM alerts WHERE tenant_id = :t AND calculation_date = :d
          AND (CAST(:sev AS text) IS NULL OR severity = :sev) AND (CAST(:et AS text) IS NULL OR entity_type = :et)
        ORDER BY CASE severity WHEN 'critical' THEN 5 WHEN 'high' THEN 4 WHEN 'medium' THEN 3 WHEN 'low' THEN 2 ELSE 1 END DESC,
                 amount_at_risk_usd DESC NULLS LAST
        LIMIT :limit
        """,
        {"t": tenant_id, "d": d, "sev": severity, "et": entity_type, "limit": limit},
    )
    return {"calculation_date": d, "count": len(rows), "items": rows}


def action_plan(conn: Connection, tenant_id: UUID, d: Optional[date] = None, top_n: int = 10) -> dict:
    d = d or latest_date(conn, tenant_id)
    rows = alerts(conn, tenant_id, d, limit=5000)["items"]
    plan = build_action_plan([{**r, "amount_at_risk_usd": float(r["amount_at_risk_usd"]) if r["amount_at_risk_usd"] is not None else None}
                              for r in rows], top_n)
    return {"calculation_date": d, "actions": plan}
