"""
Alert queries: alerts that fired on a day, and the action plan built from them.

- PII is never stored in alerts.
"""

from datetime import date
from typing import Optional
from uuid import UUID

from sqlalchemy import Connection

from app.db.helpers import fetch_all
from app.reporting.alerts.recommendations import build_action_plan
from app.reporting.queries.shared import latest_date


ALERTS_SQL = """
    SELECT 
        entity_type, 
        entity_id, 
        rule_id, 
        severity, 
        category, 
        impact_type, 
        message, 
        insight,
        recommendation, 
        amount_at_risk_usd, 
        calculation_date

    FROM alerts
    WHERE 
        tenant_id = :tenant_id 
        AND calculation_date = :calculation_date
        
        AND (CAST(:severity AS text) IS NULL 
                OR severity = :severity)

        AND (CAST(:entity_type AS text) IS NULL 
                OR entity_type = :entity_type)

    ORDER BY 
        CASE severity 
            WHEN 'critical' THEN 5 
            WHEN 'high' THEN 4 
            WHEN 'medium' THEN 3
            WHEN 'low' THEN 2 
        ELSE 1 

    END DESC,
    amount_at_risk_usd DESC NULLS LAST
    LIMIT :limit
"""


ACTION_PLAN_ALERT_LIMIT = 5000



def alerts(
    conn: Connection,
    tenant_id: UUID,
    calculation_date: Optional[date] = None,
    *,
    severity: Optional[str] = None,
    entity_type: Optional[str] = None,
    limit: int = 100,

) -> dict:
    
    """
    Alerts that fired on one day
    
    Most severe first, then by amount at risk. Optionally filtered.
    """
    
    calculation_date = calculation_date or latest_date(conn, tenant_id)
    
    rows = fetch_all(
        conn,
        ALERTS_SQL,
        {'tenant_id': tenant_id, 'calculation_date': calculation_date, 'severity': severity, 'entity_type': entity_type, 'limit': limit}
    )
    
    return {
        'calculation_date': calculation_date, 
        'count': len(rows), 
        'items': rows
    }



def _with_float_amount(alert: dict) -> dict:
    """
    Copy of an alert with `amount_at_risk_usd` as a float (the database returns a Decimal).
    """
    
    amount = alert['amount_at_risk_usd']
    
    return {
        **alert, 
        'amount_at_risk_usd': None if amount is None else float(amount)
    }



def action_plan(
    conn: Connection, 
    tenant_id: UUID, 
    calculation_date: Optional[date] = None, 
    top_n: int = 10

) -> dict:
    
    """
    The `top_n` most urgent actions for one day
    
    Built from at most ACTION_PLAN_ALERT_LIMIT of that day's alerts.
    """
    
    calculation_date = calculation_date or latest_date(conn, tenant_id)
    
    result = alerts(
        conn, 
        tenant_id, 
        calculation_date, 
        limit=ACTION_PLAN_ALERT_LIMIT
    )
    rows = result['items']
    
    
    plan = build_action_plan(
        [_with_float_amount(row) for row in rows], 
        top_n
    )
    
    return {
        'calculation_date': calculation_date, 
        'actions': plan
    }
