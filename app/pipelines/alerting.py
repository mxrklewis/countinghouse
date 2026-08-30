"""
Alert generation pipeline

- Read a day's metrics
- Run the rules
- Replace the stored alerts with new ones.
"""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from app.core.logging import get_logger
from app.db.bulk import upsert_rows
from app.db.helpers import fetch_all, fetch_one
from app.db.session import tenant_tx
from app.reporting.alerts import (
    account as accountAlerts, 
    customer as customerAlerts, 
    portfolio as portfolioAlerts
)


log = get_logger('alert')


# columns that create a unique alert key (c1, c2, cN)
ALERT_UNIQUE_KEY = [
    'tenant_id', 
    'calculation_date', 
    'entity_type', 
    'entity_id', 
    'rule_id'
]


# customers worth evaluating: paying, about to cancel, or on a trial.
CUSTOMER_SQL = """
    SELECT 
        c.*, 
        
        r.revenue_momentum,
        r.total_revenue_30d_usd, 
        r.prev_revenue_30d_usd, 
        r.sufficient_history,
           
        p.disputed_90d_count, 
        p.success_rate_30d, 
        p.failed_30d

    FROM churn_risk_daily c
    JOIN revenue_health_daily r
      ON r.tenant_id = c.tenant_id 
        AND r.customer_stripe_id = c.customer_stripe_id
        AND r.calculation_date = c.calculation_date

    JOIN payment_health_daily p
      ON p.tenant_id = c.tenant_id 
        AND p.customer_stripe_id = c.customer_stripe_id
        AND p.calculation_date = c.calculation_date

    WHERE 
        c.tenant_id = :tenant_id 
        AND c.calculation_date = :calculation_date
        AND (
            c.mrr_usd > 0 
            OR c.has_cancellation_pending 
            OR c.is_in_trial
        )
"""

# accounts worth evaluating
ACCOUNT_SQL = """
    SELECT 
        a.*, 
        acc.name AS account_name
    
    FROM account_health_daily a
    JOIN accounts acc ON acc.id = a.account_id
    WHERE 
        a.tenant_id = :tenant_id 
        AND a.calculation_date = :calculation_date
"""





def _decimals_to_floats(record: dict):
    """
    Copy of a record with every Decimal Object converted to a float.
    """
    return {
        key: float(value) if isinstance(value, Decimal) else value 
        for key, value in record.items()
    }


def portfolio_context(
    conn, 
    tenant_id: UUID, 
    calculation_date: date

):
    
    """
    The day's portfolio metrics, with two extra fields comparing against 30 days earlier.

    Adds `mrr_change_30d_pct` and `active_customers_change_30d`, 
    but only when MRR a month ago was above zero. 
    """
    
    current = fetch_one(
        conn,
        """
            SELECT * FROM portfolio_metrics_daily 
            WHERE 
                tenant_id = :tenant_id 
                AND calculation_date = :calculation_date
        """,
        
        {'tenant_id': tenant_id, 'calculation_date': calculation_date}
    )
    
    if not current:
        return None
    
    current = _decimals_to_floats(current)
    
    month_ago = fetch_one(
        conn,
        """
        SELECT 
            mrr_usd, 
            active_customers 
        FROM portfolio_metrics_daily
        WHERE 
            tenant_id = :tenant_id 
            AND calculation_date <= :on_or_before
        
        ORDER BY calculation_date DESC
        LIMIT 1
        """,
        
        {'tenant_id': tenant_id, 'on_or_before': calculation_date - timedelta(days=30)},
   
    )
    
    
    previous_mrr = float(month_ago['mrr_usd'] or 0) if month_ago else 0
    
    if previous_mrr > 0:
        current['mrr_change_30d_pct'] = (current['mrr_usd'] - previous_mrr) / previous_mrr
        current['active_customers_change_30d'] = current['active_customers'] - month_ago['active_customers']
    
    return current





# main work: generate alerts

def _load_metrics(
    tenant_id: UUID, 
    calculation_date: date

):
    
    """
    Customer rows, account rows and the portfolio context for one day, read in one transaction.
    """
    
    params = {'tenant_id': tenant_id, 'calculation_date': calculation_date}
    
    with tenant_tx(tenant_id) as conn:
        customers = [
            _decimals_to_floats(record) 
            for record in fetch_all(conn, CUSTOMER_SQL, params)
        ]
        
        accounts = [
            _decimals_to_floats(record) 
            for record in fetch_all(conn, ACCOUNT_SQL, params)
        ]
        
        portfolio = portfolio_context(conn, tenant_id, calculation_date)
    
    
    return customers, accounts, portfolio



def _replace_stored_alerts(
    tenant_id: UUID, 
    calculation_date: date, 
    found: list[dict]

):
    
    """
    Delete the day's stored alerts and write the new ones, 
    so alerts that stopped firing disappear.
    """
    
    with tenant_tx(tenant_id) as conn:
        conn.execute(
            text("""
                DELETE FROM alerts 
                WHERE 
                    tenant_id = :tenant_id 
                    AND calculation_date = :calculation_date
            """),
            
            {'tenant_id': tenant_id, 'calculation_date': calculation_date},
        )
        
        upsert_rows(conn, 'alerts', found, ALERT_UNIQUE_KEY)



def generate_alerts(
    tenant_id: UUID, 
    calculation_date: date
    
) -> dict:
    
    """
    Generate and store one tenant's alerts for one day.

    Replaces any alerts already stored for that day. 
    """
    
    customers, accounts, portfolio = _load_metrics(tenant_id, calculation_date)
  
    found = []
    
    
    for customer in customers:
        found += customerAlerts.customer_alerts(customer)
    
    for account in accounts:
        found += accountAlerts.account_alerts(account)
    
    if portfolio:
        found += portfolioAlerts.portfolio_alerts(portfolio)
    
    
    for alert in found:
        alert['tenant_id'] = tenant_id
        alert['calculation_date'] = calculation_date
    
    _replace_stored_alerts(tenant_id, calculation_date, found)
    
    
    summary = {
        'date': calculation_date.isoformat(),
        'alerts': len(found),
        'by_severity': dict(Counter(alert['severity'] for alert in found)),
    }
    
    log.info('alerts_generated', **summary)
    
    return summary
