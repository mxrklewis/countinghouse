"""
Customer queries: a page of customers with churn-risk metrics, and one customer's detail.

PII is decrypted into `display_name` and `email_masked` here, and nowhere else.
"""

from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import Connection

from app.core.crypto import Crypto, get_crypto, mask_email
from app.db.helpers import fetch_all, fetch_one
from app.reporting.queries.shared import _empty_page, latest_date


CUSTOMER_SORTS = {
    'risk': 'c.churn_risk_score DESC NULLS LAST',
    'mrr': 'c.mrr_usd DESC',
    'ltv': 'c.lifetime_value_usd DESC',
    'failures': 'c.consecutive_payment_failures DESC',
    'overdue': 'c.overdue_amount_usd DESC',
}

CUSTOMER_FILTERS = """
    c.tenant_id = :tenant_id 

    AND c.calculation_date = :calculation_date 
    AND c.mrr_usd >= :min_mrr

    AND (CAST(:risk AS text) IS NULL 
            OR c.churn_risk_classification = :risk)

    AND (CAST(:account_id AS uuid) IS NULL 
            OR c.account_id = :account_id)

"""


def _swap_in_display_fields(
    row: dict, 
    crypto: Crypto

) -> dict:
    
    """
    Swap a row's encrypted name and email for `display_name` and `email_masked`.

    Returns a clean displayable row

    `display_name` 
        a name --> fallback: masked_email --> fallback: customer_id
    """
    
    name = crypto.decrypt(row.pop('name_enc', None))
    email = crypto.decrypt(row.pop('email_enc', None))
    
    row['display_name'] = name or mask_email(email) or row.get('customer_stripe_id')
    row['email_masked'] = mask_email(email)
    
    return row




def customers(
    conn: Connection,
    tenant_id: UUID,
    calculation_date: Optional[date] = None,
    *,
    risk: Optional[str] = None,
    min_mrr: float = 0,
    account_id: Optional[UUID] = None,
    sort: str = 'risk',
    limit: int = 50,
    offset: int = 0,

) -> dict:
    
    """
    One page of customers with their churn-risk metrics, for one day.

    PII is decrypted into display_name` and `email_masked`
    """
    
    calculation_date = calculation_date or latest_date(conn, tenant_id)
    
    if not calculation_date:
        return _empty_page()
    
    
    order = CUSTOMER_SORTS.get(sort, CUSTOMER_SORTS['risk'])
    
    params = {
        'tenant_id': tenant_id, 
        'calculation_date': calculation_date, 
        'risk': risk, 
        'min_mrr': min_mrr,
        'account_id': account_id, 
        'limit': limit, 
        'offset': offset
    }
    
    
    total = fetch_one(
        conn,
        f"""
            SELECT count(*) AS count FROM churn_risk_daily c 
            WHERE {CUSTOMER_FILTERS}
        """,
        params
    )['count']
    
    
    rows = fetch_all(
        conn,
        f"""
        SELECT 
            c.customer_stripe_id, c.account_id, c.mrr_usd, c.lifetime_value_usd,
            c.churn_risk_score, c.churn_risk_classification, c.primary_risk_driver,
            c.consecutive_payment_failures, c.days_until_card_expiry, 
            c.has_cancellation_pending,
            c.overdue_amount_usd, 
            c.is_high_value_customer, 
            
            cu.name_enc, 
            cu.email_enc

        FROM churn_risk_daily c
        JOIN customers cu 
            ON cu.tenant_id = c.tenant_id AND cu.stripe_id = c.customer_stripe_id

        WHERE {CUSTOMER_FILTERS}
        ORDER BY {order}

        LIMIT :limit 
        OFFSET :offset
        """,
        params,
    )
    
    crypto = get_crypto()
    
    return {
        'calculation_date': calculation_date,
        'total': total,
        'items': [_swap_in_display_fields(row, crypto) for row in rows],
    }





def _daily_row(
    conn: Connection, 
    table: str, 
    tenant_id: UUID, 
    stripe_id: str, 
    calculation_date: Optional[date]

):
    
    """
    One customer's row from a daily health table. 
    """
    return fetch_one(
        conn,
        f"""
            SELECT * FROM {table}
            WHERE 
                tenant_id = :tenant_id 
                AND customer_stripe_id = :stripe_id 
                AND calculation_date = :calculation_date
        """,
        
        {'tenant_id': tenant_id, 'stripe_id': stripe_id, 'calculation_date': calculation_date}
    )




def customer_detail(
    conn: Connection, 
    tenant_id: UUID, 
    stripe_id: str, 
    calculation_date: Optional[date] = None, 
    history_days: int = 90,

) -> Optional[dict]:
    """
    Everything about one customer on one day: 
     - profile 
     - revenue 
     - payment and churn snapshots
     - a short history
     - the alerts that fired
    """
    
    calculation_date = calculation_date or latest_date(conn, tenant_id)
    
    profile = fetch_one(
        conn,
        """
        SELECT 
            stripe_id AS customer_stripe_id, 
            id AS internal_id, 
            account_id, 
            country, 
            currency,
            delinquent, 
            created_at, 
            name_enc, 
            email_enc
        
        FROM customers
        WHERE 
            tenant_id = :tenant_id 
            AND stripe_id = :stripe_id
        """,
        
        {'tenant_id': tenant_id, 'stripe_id': stripe_id},
    )
    
    if not profile:
        return None
    
    
    params = {
        'tenant_id': tenant_id, 
        'stripe_id': stripe_id, 
        'calculation_date': calculation_date
    }
    
    
    history = fetch_all(
        conn,
        """
        SELECT 
            c.calculation_date, c.mrr_usd, c.churn_risk_score, p.success_rate_30d
        
        FROM churn_risk_daily c
        JOIN payment_health_daily p 
            USING (tenant_id, customer_stripe_id, calculation_date)

        WHERE 
            c.tenant_id = :tenant_id 
            AND c.customer_stripe_id = :stripe_id
            AND c.calculation_date BETWEEN :history_start AND :calculation_date
        
        ORDER BY c.calculation_date
        """,
        
        {**params,
        'history_start': (calculation_date or date.today()) - timedelta(days=history_days)}
    )
    
    
    customer_alerts = fetch_all(
        conn,
        """
        SELECT 
            severity, 
            rule_id, 
            message, insight, recommendation, amount_at_risk_usd
        
        FROM alerts
        WHERE 
            tenant_id = :tenant_id 
            AND entity_type = 'customer' 
            AND entity_id = :stripe_id
            AND calculation_date = :calculation_date
        """,
        
        params=params     
    )
    
    
    return {
        'profile': _swap_in_display_fields(profile, get_crypto()),
        'calculation_date': calculation_date,
        'revenue': _daily_row(conn, 'revenue_health_daily', tenant_id, stripe_id, calculation_date),
        'payment': _daily_row(conn, 'payment_health_daily', tenant_id, stripe_id, calculation_date),
        'churn': _daily_row(conn, 'churn_risk_daily', tenant_id, stripe_id, calculation_date),
        'history': history,
        'alerts': customer_alerts,
    }
