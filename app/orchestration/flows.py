"""
Counting House: Prefect Orchestration

- Prefect flows configured with retries, logging, scheduling
- No business logic lives here and the order of the steps lives in pipelines/main.py
"""

from datetime import date
from typing import Optional
from uuid import UUID

from prefect import flow, get_run_logger
from sqlalchemy import text

from app.core.config import get_config
from app.db.session import admin_tx
from app.pipelines import main


_PIPELINE = get_config()['pipeline']

RETRIES, DELAY = _PIPELINE['retries'], _PIPELINE['retry_delay_seconds']


@flow(
    name='daily-per-tenant', 
    retries=RETRIES, 
    retry_delay_seconds=DELAY
)

def daily_flow(
    tenant_id: str, 
    calculation_date: Optional[str] = None, 
    ingest: bool = True

) -> dict:
    
    day = date.fromisoformat(calculation_date) if calculation_date else None
    
    return main.run_daily(UUID(tenant_id), day, ingest)




def _for_every_tenant(flow):
    """
    Run a flow for each tenant. 
    One tenant failing never stops the others.
    """  
    
    with admin_tx() as conn:
        tenants = [
            str(r[0]) 
            for r in conn.execute(text('SELECT id FROM tenants ORDER BY created_at')).fetchall()
        ]
    
    log = get_run_logger()
    
    results = {}
    
    for tenant in tenants:
        try:
            results[tenant] = {
                'status': 'ok', 
                'summary': flow(tenant)
            }
            
        except Exception as exc:
            log.error(f'tenant {tenant} failed: {exc!r}')
            results[tenant] = {
                'status': 'failed', 
                'error': repr(exc)
            }
    
    return results




# master flow
@flow(name='master-daily')

def master_daily_flow() -> dict:
    
    return _for_every_tenant(
        daily_flow
    )
