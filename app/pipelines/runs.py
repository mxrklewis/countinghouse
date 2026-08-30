"""
Pipeline Runs Audit Trail (For runs started from the API)

- every run leaves a row (status, params, summary, error)
- a row:
    created when the job is scheduled [running]
    updated when the job ends [success or failed]

- the caller can poll GET /operations/runs/{id} to get status
"""

import traceback
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import BackgroundTasks
from sqlalchemy import text

from app.core.logging import get_logger
from app.db.bulk import json_dumps
from app.db.session import admin_tx, tenant_tx


log = get_logger('pipeline-runs')


MAX_ERROR_CHARS = 4000
TRACEBACK_DEPTH = 5  # innermost frames kept

STALE_AFTER_HOURS = {
    'daily': 24,
    'other': 72
}



# record the start of a new run
def start_run(
    tenant_id: UUID, 
    kind: str, 
    params: Optional[dict] = None

):
    
    with tenant_tx(tenant_id) as conn:
        row = conn.execute(
            text("""
                INSERT INTO pipeline_runs (
                    tenant_id, kind, params
                ) 
                VALUES (
                    :tid, :kind, CAST(:params AS jsonb)
                ) 
                RETURNING id
            """),
            
            {'tid': tenant_id, 'kind': kind, 'params': json_dumps(params or {}) }
        
        ).first()
    
    return row[0]



# record the end of a new run
def finish_run(
    tenant_id: UUID, 
    run_id: UUID, 
    status: str, 
    summary: Any = None, 
    error: Optional[str] = None

):
    
    with tenant_tx(tenant_id) as conn:
        conn.execute(
            text("""
                UPDATE pipeline_runs 
                SET 
                    status = :status, 
                    finished_at = NOW(), -- fixed always
                    summary = CAST(:summary AS jsonb), 
                    error = :err

                WHERE id = :id
                """),
            
            {'status': status, 
             'summary': json_dumps(summary) if summary is not None else None,
             'err': error, 
             'id': run_id
        })




# RUN IN THE BACKGROUND

def _run_and_record(
    tenant_id: UUID, 
    run_id: UUID, 
    job, 
    job_kwargs: dict

):
    
    """
    Call the job, then close the run as success or failed.
    """
    status, summary, error = 'success', None, None
    
    try:
        summary = job(tenant_id, **job_kwargs)
    
    except Exception as exc:
        status, summary = 'failed', getattr(exc, 'summary', None)
        error = traceback.format_exc(limit=-TRACEBACK_DEPTH)[-MAX_ERROR_CHARS:]
    
    
    finish_run(tenant_id, run_id, status, summary, error)




def run_in_background(
    background: BackgroundTasks, 
    tenant_id: UUID,
    kind: str, 
    job,
    **job_kwargs: Any

) -> dict:
    
    """
    Schedule a job to run in the background after the response is sent

        `job_kwargs` = params of the run in the table

    Returns: run id.
    """
    
    run_id = start_run(tenant_id, kind, job_kwargs)
    background.add_task(_run_and_record, tenant_id, run_id, job, job_kwargs)
    
    return {'run_id': run_id, 'status': 'running'}




# FAILED RUNS
def cleanup_abandoned_runs(tenant_id: UUID) -> list[dict]:
    """
    Mark this tenant's runs that are still 'running' after STALE_AFTER_HOURS as failed.

    Why ?
    - A job that fails mid execution remains in 'running' forever
    """
    
    closed = []
    now = datetime.now(timezone.utc)
    
    with tenant_tx(tenant_id) as conn:
        running = conn.execute(
            text("""
                    SELECT 
                        id, kind, started_at 
                    FROM pipeline_runs 
                    WHERE 
                        tenant_id = :tenant 
                        AND status = 'running'
                """),
            
            {'tenant': tenant_id},
        
            ).fetchall()
        
        
        for run_id, kind, started_at in running:
            hours = STALE_AFTER_HOURS['daily'] if kind == 'daily' else STALE_AFTER_HOURS['other']
            
            limit = timedelta(hours=hours)
            if now - started_at <= limit:
                continue
            
            result = conn.execute(
                text(
                    """
                    UPDATE pipeline_runs
                    SET 
                        status = 'failed',
                        finished_at = NOW(), 
                        error = :error
                    WHERE 
                        tenant_id = :tenant 
                        AND id = :id
                        AND status = 'running'

                """),
                
                {'error': f'abandoned: still running after the {hours} hours', 
                'tenant': tenant_id, 
                'id': run_id}
            )
            
            if result.rowcount:
                closed.append({
                    'id': run_id, 
                    'kind': kind, 
                    'started_at': started_at
                })
    
    
    if closed:
        log.error(f'Closed {len(closed)} abandoned run(s) for tenant {tenant_id}: '
                  f'{[(run['id'], run['kind']) for run in closed]}')
    
    return closed



def cleanup_all_tenants() -> dict:
    """
    Cleanup Abandoned Runs for all Tenants
     
    One tenant failing never stops the others.
    """
    
    with admin_tx() as conn:
        tenant_ids = [
            row[0] 
            for row in conn.execute(
                text("""
                        SELECT 
                            id 
                        FROM tenants 
                        ORDER BY created_at
                    """)
            ).fetchall()
        ]
    
    
    closed, failed_tenants = [], []
    
    for tenant_id in tenant_ids:
        try:
            runs = cleanup_abandoned_runs(tenant_id)
        
        except Exception as exc:
            log.error(f'Cleanup of abandoned runs failed for tenant {tenant_id}: {exc!r}')  
            failed_tenants.append({
                'tenant_id': str(tenant_id), 
                'error': repr(exc)}
            )
            
            continue
        
        
        if runs:
            closed.append({
                'tenant_id': str(tenant_id), 
                'runs': runs}
            )
    
    
    return {'closed': closed, 
            'failed_tenants': failed_tenants}
