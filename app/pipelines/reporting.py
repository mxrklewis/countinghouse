"""Reporting pipeline: read snapshots FROM THE DB, evaluate yaml rules, store alerts."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import text

from app.core.logging import get_logger
from app.db.bulk import upsert_rows
from app.db.session import fetch_all, tenant_tx
from app.reporting import alerts as A

logger = get_logger("reporting")

CUSTOMER_SQL = """
SELECT c.*, r.revenue_momentum, r.total_revenue_30d_usd, r.prev_revenue_30d_usd, r.sufficient_history,
       p.disputed_90d_count, p.success_rate_30d, p.failed_30d
FROM churn_risk_daily c
JOIN revenue_health_daily r ON r.tenant_id = c.tenant_id AND r.customer_stripe_id = c.customer_stripe_id
                           AND r.calculation_date = c.calculation_date
JOIN payment_health_daily p ON p.tenant_id = c.tenant_id AND p.customer_stripe_id = c.customer_stripe_id
                           AND p.calculation_date = c.calculation_date
WHERE c.tenant_id = :t AND c.calculation_date = :d
  AND (c.mrr_usd > 0 OR c.has_cancellation_pending OR c.is_in_trial)
"""

ACCOUNT_SQL = """
SELECT a.*, acc.name AS account_name
FROM account_health_daily a JOIN accounts acc ON acc.id = a.account_id
WHERE a.tenant_id = :t AND a.calculation_date = :d
"""


def _floatify(row: dict) -> dict:
    return {k: (float(v) if isinstance(v, Decimal) else v) for k, v in row.items()}


def portfolio_context(conn, tenant_id: UUID, d: date) -> Optional[dict]:
    rows = fetch_all(conn, "SELECT * FROM portfolio_metrics_daily WHERE tenant_id = :t AND calculation_date = :d",
                     {"t": tenant_id, "d": d})
    if not rows:
        return None
    now = _floatify(rows[0])

    prior = fetch_all(
        conn,
        """SELECT mrr_usd, active_customers FROM portfolio_metrics_daily
           WHERE tenant_id = :t AND calculation_date <= :d ORDER BY calculation_date DESC LIMIT 1""",
        {"t": tenant_id, "d": d - timedelta(days=30)},
    )
    if prior and float(prior[0]["mrr_usd"] or 0) > 0:
        old = float(prior[0]["mrr_usd"])
        now["mrr_change_30d_pct"] = (now["mrr_usd"] - old) / old
        now["active_customers_change_30d"] = now["active_customers"] - prior[0]["active_customers"]
    return now


def generate_alerts(tenant_id: UUID, d: date) -> dict:
    with tenant_tx(tenant_id) as conn:
        customers = [_floatify(r) for r in fetch_all(conn, CUSTOMER_SQL, {"t": tenant_id, "d": d})]
        accounts = [_floatify(r) for r in fetch_all(conn, ACCOUNT_SQL, {"t": tenant_id, "d": d})]
        portfolio = portfolio_context(conn, tenant_id, d)

    found: list[dict] = []
    found += A.evaluate_rules(A.customer_rules(), customers, entity_type="customer", id_field="customer_stripe_id",
                              calculation_date=d, enrich=A.enrich_customer)
    found += A.evaluate_rules(A.account_rules(), accounts, entity_type="account", id_field="account_id",
                              calculation_date=d, enrich=A.enrich_account)
    if portfolio:
        found += A.evaluate_rules(A.portfolio_rules(), [portfolio], entity_type="portfolio", id_field="entity",
                                  calculation_date=d, enrich=A.enrich_portfolio)

    for a in found:
        a["tenant_id"] = tenant_id

    with tenant_tx(tenant_id) as conn:
        conn.execute(text("DELETE FROM alerts WHERE tenant_id = :t AND calculation_date = :d"), {"t": tenant_id, "d": d})
        upsert_rows(conn, "alerts", found, ["tenant_id", "calculation_date", "entity_type", "entity_id", "rule_id"])

    by_severity: dict[str, int] = {}
    for a in found:
        by_severity[a["severity"]] = by_severity.get(a["severity"], 0) + 1
    summary = {"date": d.isoformat(), "alerts": len(found), "by_severity": by_severity}
    logger.info("alerts_generated", **summary)
    return summary
