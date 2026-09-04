"""
Portfolio queries: daily metrics, MRR movements, cohort retention and the MRR forecast.

- Reads snapshot tables, nothing is recalculated.
"""

from datetime import date, timedelta
from typing import Optional
from uuid import UUID

import pandas as pd
from sqlalchemy import Connection

from app.db.helpers import fetch_all, fetch_one
from app.reporting.forecast import forecast_mrr
from app.reporting.queries.shared import latest_date


CHANGE_METRICS = ('mrr_usd', 'active_customers', 'arpa_usd')

# portfolio_overview compares a day against the latest row on or before this many days earlier.
BASELINE_OFFSET_DAYS = 30



def _ratio(
    part, 
    whole

):
    
    return float(part / whole) if whole else None


def _pct_changes_30d(
    current: dict, 
    baseline: dict

) -> dict:
    
    """
    Percentage change of each tracked metric, skipping any that are missing or zero in the baseline row.
    """
    changes = {}
    
    for metric in CHANGE_METRICS:
        before, after = baseline.get(metric), current.get(metric)
        if after is not None and before:
            # The key text is part of the API payload, so it stays fixed instead of following BASELINE_OFFSET_DAYS.
            changes[f'{metric}_change_30d_pct'] = float((after - before) / before)
    
    return changes




def portfolio_overview(
    conn: Connection, 
    tenant_id: UUID, 
    calculation_date: Optional[date] = None

):
    
    """
    Portfolio metrics for one day, plus the % change against a baseline row.

    The baseline row is the latest one on or before BASELINE_OFFSET_DAYS earlier (so gaps in
    the data don't break it)
    """
    
    calculation_date = calculation_date or latest_date(conn, tenant_id)
    
    if not calculation_date:
        return None
    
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
    
    
    baseline = fetch_one(
        conn,
        """
        SELECT * FROM portfolio_metrics_daily
        WHERE 
            tenant_id = :tenant_id 
            AND calculation_date <= :on_or_before
        ORDER BY calculation_date DESC
        LIMIT 1
        """,
        
        {'tenant_id': tenant_id, 'on_or_before': calculation_date - timedelta(days=BASELINE_OFFSET_DAYS)},
    )
    
    changes = _pct_changes_30d(current, baseline) if baseline else {}
    
    return {
        'calculation_date': calculation_date, 
        'metrics': current, 
        'changes_30d': changes
    }




def portfolio_series(
    conn: Connection, 
    tenant_id: UUID, 
    start: date, 
    end: date

) -> list[dict]:
    
    """
    Daily portfolio metrics between two dates (inclusive), oldest first.
    """
    return fetch_all(
        conn,
        """
            SELECT * FROM portfolio_metrics_daily
            WHERE 
                tenant_id = :tenant_id 
                AND 
                calculation_date BETWEEN :start AND :end
            ORDER BY calculation_date
        """,
        
        {'tenant_id': tenant_id, 'start': start, 'end': end},
    )





MRR_MOVEMENTS_DAILY_SQL = """
    SELECT 
        * 
    FROM mrr_movements_daily
    WHERE 
        tenant_id = :tenant_id 
        AND 
        calculation_date BETWEEN :start AND :end
    ORDER BY calculation_date
"""

MRR_MOVEMENTS_MONTHLY_SQL = """
    SELECT 
        date_trunc('month', calculation_date)::date AS period,
        (array_agg(opening_mrr_usd ORDER BY calculation_date))[1] AS opening_mrr_usd,
        sum(new_mrr_usd) AS new_mrr_usd,
        sum(expansion_mrr_usd) AS expansion_mrr_usd,
        sum(contraction_mrr_usd) AS contraction_mrr_usd,
        sum(churned_mrr_usd) AS churned_mrr_usd,
        sum(reactivation_mrr_usd) AS reactivation_mrr_usd,
        (array_agg(closing_mrr_usd ORDER BY calculation_date DESC))[1] AS closing_mrr_usd,
        sum(net_new_mrr_usd) AS net_new_mrr_usd,
        sum(new_customers) AS new_customers,
        sum(churned_customers) AS churned_customers,
        count(*) AS days_covered

    FROM mrr_movements_daily
    WHERE 
        tenant_id = :tenant_id 
        AND 
        calculation_date BETWEEN :start AND :end
    GROUP BY 1
    ORDER BY 1
"""



def mrr_movements(
    conn: Connection, 
    tenant_id: UUID, 
    start: date, 
    end: date, 
    grain: str = 'month'

) -> list[dict]:
    
    """
    How MRR moved between two dates: new, expansion, contraction, churn, reactivation.
    """
    
    sql = MRR_MOVEMENTS_DAILY_SQL if grain == 'day' else MRR_MOVEMENTS_MONTHLY_SQL
    
    return fetch_all(
        conn, 
        sql, 
        {'tenant_id': tenant_id, 'start': start, 'end': end}
    )



def cohorts(
    conn: Connection, 
    tenant_id: UUID

) -> list[dict]:
    
    """
    Retention by signup cohort and months since signup.
    """
    
    rows = fetch_all(
        conn,
        """
        SELECT * FROM cohort_retention 
        WHERE 
            tenant_id = :tenant_id 
        ORDER BY 
            cohort_month, 
            months_since
        """,
        {'tenant_id': tenant_id},
    )
    
    for row in rows:
        row['logo_retention'] = _ratio(row['active_customers'], 
                                       row['cohort_size'])
        
        row['revenue_retention'] = _ratio(row['active_mrr_usd'], 
                                          row['cohort_mrr_usd'])
    
    return rows




def forecast(
    conn: Connection, 
    tenant_id: UUID, 
    horizon_days: int = 90

) -> dict:
    
    """
    Forecast MRR from the tenant's whole daily history
    """
    
    rows = fetch_all(
        conn,
        """
            SELECT 
                calculation_date, mrr_usd 
            FROM portfolio_metrics_daily 
            WHERE 
                tenant_id = :tenant_id 
            ORDER BY calculation_date
        """,
        {'tenant_id': tenant_id},
    )
    
    if not rows:
        return {'status': 'insufficient_history', 'points': []}
    
    
    series = pd.Series(
        [float(row['mrr_usd']) for row in rows],
        index=[row['calculation_date'] for row in rows],
    )
    
    return forecast_mrr(series, horizon_days)
