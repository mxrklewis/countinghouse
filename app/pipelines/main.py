"""
Counting House: Main Full Pipelines

The prefect flows and the api both call these, so behaviour is identical wherever it runs.

  run_daily    : ingest -> refresh accounts -> snapshots (one date) -> alerts
  run_backfill : snapshots for a date range (+ alerts for the last day)
  run_catchup  : find dates with no portfolio row and compute only those
  run_replay   : recompute specific dates (after a rule / config change)
"""

from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import text

from app.accounts.service import build_accounts
from app.core.dates import date_range, utc_today
from app.core.logging import get_logger
from app.db.session import tenant_tx
from app.pipelines import alerting, analysis, ingestion


log = get_logger('pipeline')



# DAILY
def run_daily(
    tenant_id: UUID,
    calculation_date: Optional[date] = None,
    ingest: bool = True,
    client=None,

) -> dict:
    
    d = calculation_date or utc_today()
    
    summary = {'date': d.isoformat()}
    
    if ingest:
        summary['ingest'] = ingestion.run_ingestion(tenant_id, client=client)
    
    summary['accounts']  = build_accounts(tenant_id)
    summary['snapshots'] = analysis.compute_snapshots(tenant_id, [d])
    summary['alerts']    = alerting.generate_alerts(tenant_id, d)
    
    return summary




# BACKFILL
def run_backfill(
    tenant_id: UUID, 
    start: date, 
    end: date,   
    alerts_for_last_day: bool = True

) -> dict:
    
    dates = date_range(start, end)
    snaps = analysis.compute_snapshots(tenant_id, dates)
    out = {'snapshots': snaps}
    
    if alerts_for_last_day:
        out['alerts'] = alerting.generate_alerts(tenant_id, end)
    
    return out




# CATCHUP
def _missing_dates(
    tenant_id: UUID, 
    start: date, 
    end: date

):
    
    with tenant_tx(tenant_id) as conn: 
        have = {      
            r[0] for r in conn.execute(       
                text("""
                    SELECT 
                        calculation_date 
                    FROM portfolio_metrics_daily 
                    WHERE 
                        tenant_id = :t 
                        AND 
                        calculation_date BETWEEN :s AND :e
                """),
                
                {'t': tenant_id, 's': start, 'e': end}
            
            ).fetchall()
        }
    
    return [d for d in date_range(start, end) if d not in have]



def run_catchup(
    tenant_id: UUID, 
    start: Optional[date] = None, 
    end: Optional[date] = None

) -> dict:
    
    end = end or utc_today()
    start = start or end - timedelta(days=30)
    todo = _missing_dates(tenant_id, start, end)
    
    if not todo:
        return {'missing': 0, 'message': 'nothing to catch up'}
    
    out = {
        'missing': len(todo), 
        'snapshots': analysis.compute_snapshots(tenant_id, todo)
    }
    
    out['alerts'] = alerting.generate_alerts(tenant_id, max(todo))
    
    return out




# REPLAY
def run_replay(
    tenant_id: UUID, 
    dates: list[date]

) -> dict:
    
    out = {
        'snapshots': analysis.compute_snapshots(tenant_id, dates),
        'alerts': []
    }
    
    for d in sorted(set(dates)):
        out['alerts'].append(alerting.generate_alerts(tenant_id, d))
    
    return out
