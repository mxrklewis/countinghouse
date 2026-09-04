"""
Helpers shared by the query modules.

- latest_date: the most recent day that has portfolio data
- _empty_page: the page returned when there is no day to read
"""

from uuid import UUID

from sqlalchemy import Connection

from app.db.helpers import fetch_one


def latest_date(
    conn: Connection, 
    tenant_id: UUID

):
    
    """
    The most recent calculation date that has portfolio data.
    """
    
    row = fetch_one(
        conn,
        """
            SELECT 
                max(calculation_date) AS date 
            FROM portfolio_metrics_daily 
            WHERE tenant_id = :tenant_id
        """,
        
        {'tenant_id': tenant_id})
    
    return row['date'] if row else None



def _empty_page() -> dict:
    """
    The page returned when there is no day to read: no date, a `total` of 0 and no items.
    """
    
    return {
        'calculation_date': None, 
        'total': 0, 
        'items': []
    }
