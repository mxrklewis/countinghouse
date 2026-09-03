"""
Account queries: a page of account health, and one account's detail.
"""

from datetime import date
from typing import Optional
from uuid import UUID

from sqlalchemy import Connection

from app.db.helpers import fetch_all, fetch_one
from app.reporting.queries.customer import customers
from app.reporting.queries.shared import _empty_page, latest_date


ACCOUNT_SORTS = {
    'mrr': 'h.mrr_usd DESC',
    'risk': 'h.at_risk_mrr_usd DESC',
    'health': 'h.health_score ASC',
}


ACCOUNT_CUSTOMER_LIMIT = 200



def accounts(
    conn: Connection, 
    tenant_id: UUID, 
    calculation_date: Optional[date] = None, 
    sort: str = 'mrr', 
    limit: int = 50, 
    offset: int = 0

) -> dict:
    
    """
    One page of account health for one day. 
    """
    
    calculation_date = calculation_date or latest_date(conn, tenant_id)
    
    if not calculation_date:
        return _empty_page()
    
    
    order = ACCOUNT_SORTS.get(sort, ACCOUNT_SORTS['mrr'])
    
    params = {
        'tenant_id': tenant_id, 
        'calculation_date': calculation_date, 
        'limit': limit, 
        'offset': offset
    }
    
    
    total = fetch_one(
        conn,
        """
        SELECT count(*) AS count FROM account_health_daily 
        WHERE 
            tenant_id = :tenant_id 
            AND calculation_date = :calculation_date
        """,
        params,
    )['count']
    
    
    rows = fetch_all(
        conn,
        f"""
            SELECT 
                a.id AS account_id, 
                a.name, a.domain, a.source, 
                
                h.*
                
            FROM account_health_daily h
            JOIN accounts a ON a.id = h.account_id
            WHERE 
                h.tenant_id = :tenant_id 
                AND h.calculation_date = :calculation_date
            
            ORDER BY {order}
            LIMIT :limit OFFSET :offset
        """,
        params,
    )
    
    return {
        'calculation_date': calculation_date, 
        'total': total, 
        'items': rows
    }





def account_detail(
    conn: Connection, 
    tenant_id: UUID, 
    account_id: UUID, 
    calculation_date: Optional[date] = None

) -> Optional[dict]:
    
    """
    One account on one day: 
    - health
    - customers (at most ACCOUNT_CUSTOMER_LIMIT) by MRR
    - the alerts that fired for it.
    """
    
    calculation_date = calculation_date or latest_date(conn, tenant_id)
   
    account = fetch_one(
        conn,
        """
            SELECT 
                a.id AS account_id, 
                a.name, 
                a.domain, 
                a.source,
                
                h.*
            FROM accounts a
            LEFT JOIN account_health_daily h 
                ON h.account_id = a.id AND h.calculation_date = :calculation_date

            WHERE 
                a.tenant_id = :tenant_id 
                AND a.id = :account_id
        """,
        
        {'tenant_id': tenant_id, 'account_id': account_id, 'calculation_date': calculation_date}
    )
    
    if not account:
        return None
    
    
    members = customers(conn, tenant_id, calculation_date, account_id=account_id, sort='mrr', limit=ACCOUNT_CUSTOMER_LIMIT)
    
    account_alerts = fetch_all(
        conn,
        """
        SELECT 
            severity, 
            rule_id, 
            message, recommendation, amount_at_risk_usd

        FROM alerts
        WHERE 
            tenant_id = :tenant_id 
            AND entity_type = 'account' 
            AND entity_id = :account_id
            AND calculation_date = :calculation_date
        """,
        
        {'tenant_id': tenant_id, 'account_id': str(account_id), 'calculation_date': calculation_date}
    )
    
    return {
        'account': account, 
        'customers': members['items'], 
        'alerts': account_alerts
    }
