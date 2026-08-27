"""
Storing results to the database. 

Every write is 'replace this date for this tenant', 
so re-running a day always leaves exactly one consistent set of rows.
"""

from datetime import date
from typing import Optional
from uuid import UUID

import pandas as pd
from sqlalchemy import Connection, text

from app.db.bulk import upsert_df
from app.metrics.helpers import CUSTOMER_ID

CUSTOMER_TABLES = (
    'revenue_health_daily', 
    'payment_health_daily', 
    'churn_risk_daily'
)


# remembered for the life of the process
# if a table gains a column, restart the process to see it.
_known_columns = {}


def columns_of_table(
    conn: Connection, 
    table: str

) -> list[str]:
    
    """
    The column names the database has for `table`. 
    Looked up once, then remembered.
    """
    if table not in _known_columns:
        rows = conn.execute(
            text("""
            SELECT 
                column_name 
            FROM information_schema.columns 
            WHERE 
                table_schema = 'public' 
                AND 
                table_name = :t
            """),
            
            {'t': table},
        
        ).fetchall()
        
        _known_columns[table] = [row[0] for row in rows]
    
    return _known_columns[table]



def _keep_table_columns(
    conn: Connection, 
    table: str, 
    df: pd.DataFrame, 
    tenant_id: UUID, 
    calculation_date: Optional[date], 
    index_is_data: bool
    
) -> pd.DataFrame:
    
    """
    Add tenant_id and calculation_date,
        and drop every column the table does not have.
    """
    
    rows = df.reset_index() if index_is_data else df.copy()
    
    rows['tenant_id'] = tenant_id
    
    if calculation_date is not None:
        rows['calculation_date'] = calculation_date
    
    table_columns = set(columns_of_table(conn, table))
   
    return rows[[
        column 
        for column in rows.columns if column in table_columns
        ]
    ]



def replace_rows_for_day(
    conn: Connection, 
    table: str, 
    df: pd.DataFrame, 
    tenant_id: UUID, 
    calculation_date: date, 
    key_columns: list[str],
    index_is_data: bool = False,

) -> int:
    """
    Delete the tenant's rows for the date from `table`, then write `df`. 
    """
    
    conn.execute(
        text(f"""
        DELETE FROM "{table}" 
        WHERE 
            tenant_id = :t 
            AND calculation_date = :d
        """), 
        
        {'t': tenant_id, 'd': calculation_date}
    )
    
    if df is None or df.empty:
        return 0
    
    rows = _keep_table_columns(
        conn, 
        table, df, tenant_id, calculation_date, index_is_data
    )
    
    return upsert_df(
        conn, 
        table, rows, ['tenant_id', *key_columns]
    )



def save_customer_scores(
    conn: Connection, 
    tenant_id: UUID, 
    scores

):
    
    """
    Save the three customer tables of a `CustomerScores`
    """
    
    day = scores.calculation_date
    key = [CUSTOMER_ID, 'calculation_date']
    
    return {
        'revenue_health_daily': replace_rows_for_day(
            conn, 
            'revenue_health_daily', scores.revenue_health, tenant_id, day, key, True
        ),
        
        'payment_health_daily': replace_rows_for_day(
            conn, 
            'payment_health_daily', scores.payment_health, tenant_id, day, key, True
        ),
        
        'churn_risk_daily': replace_rows_for_day(
            conn, 
            'churn_risk_daily', scores.churn_risk, tenant_id, day, key, True
        )
    }



def save_account_health(
    conn: Connection, 
    tenant_id: UUID, 
    calculation_date: date, 
    accounts: pd.DataFrame

):
    
    """
    Save the account health table for one day.
    """
    return replace_rows_for_day(
        conn, 
        'account_health_daily', 
        accounts, tenant_id, calculation_date, 
        ['account_id', 'calculation_date']
    )



def save_business_kpis(
    conn: Connection, 
    table: str, 
    tenant_id: UUID, 
    calculation_date: date, 
    kpis: dict

):
    
    """
    Save one row of headline numbers for one day
    """
    
    row = {
        key: value 
        for key, value in kpis.items() if not key.startswith('_')
    }
    
    return replace_rows_for_day(
        conn, 
        table, 
        pd.DataFrame([row]), tenant_id, calculation_date, 
        ['calculation_date']
    )



def save_cohort_retention(
    conn: Connection, 
    tenant_id: UUID, 
    cohorts: pd.DataFrame

):
    
    """
    Replace ALL of the tenant's cohort rows 
    """
    
    conn.execute(
        text("""
            DELETE FROM cohort_retention 
            WHERE tenant_id = :t
        """), 
        
        {'t': tenant_id}
    )
    
    if cohorts is None or cohorts.empty:
        return 0
    
    rows = _keep_table_columns(
        conn, 'cohort_retention', cohorts, tenant_id, None, False
    )
    
    return upsert_df(
        conn, 
        'cohort_retention', 
        rows, 
        ['tenant_id', 'cohort_month', 'months_since']
    )




def delete_old_customer_scores(
    conn: Connection, 
    tenant_id: UUID, 
    older_than: date

):
    
    """
    Delete the tenant's customer-table rows dated before `older_than`
    """
    
    deleted = 0
    
    for table in CUSTOMER_TABLES:
        deleted += conn.execute(
            text(f"""
                    DELETE FROM "{table}" 
                    WHERE tenant_id = :t 
                        AND calculation_date < :d
                """), 
                {'t': tenant_id, 'd': older_than}
        
        ).rowcount
    
    return deleted
