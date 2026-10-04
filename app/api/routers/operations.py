"""
StripeInsights API: Trigger Pipeline Runs

    `run_in_background (background_tasks, tenant_id, kind, job, **job-args)`

job = a function that runs a pipeline
"""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.api.schemas import BackfillRequest, CatchupRequest, DailyRequest, ReplayRequest
from app.core.security import require_admin, authenticate_tenant
from app.db.helpers import fetch_all, fetch_one
from app.db.session import tenant_tx
from app.pipelines import main
from app.pipelines.runs import cleanup_all_tenants, run_in_background



router = APIRouter()


# how far back a backfill can go (days)
MAX_BACKFILL_RANGE = 800



@router.post('/run/daily', status_code=status.HTTP_202_ACCEPTED)

def run_daily(
    body: DailyRequest, 
    background_tasks: BackgroundTasks, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    return run_in_background(
        background_tasks, 
        tenant_id, 
        'daily', 
        main.run_daily,
        calculation_date=body.calculation_date, 
        ingest=body.ingest
    )




@router.post('/run/backfill', status_code=status.HTTP_202_ACCEPTED)

def run_backfill(
    body: BackfillRequest, 
    background_tasks: BackgroundTasks, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    if body.end < body.start or (body.end - body.start).days > MAX_BACKFILL_RANGE:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, 
            f'end must be >= start and the range at most {MAX_BACKFILL_RANGE} days' # 800
        )
    
    return run_in_background(
        background_tasks, 
        tenant_id, 
        'backfill', 
        main.run_backfill, 
        start=body.start, 
        end=body.end
    )



@router.post('/run/catchup', status_code=status.HTTP_202_ACCEPTED)

def run_catchup(
    body: CatchupRequest, 
    background_tasks: BackgroundTasks, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    return run_in_background(
        background_tasks, 
        tenant_id, 
        'catchup', 
        main.run_catchup, 
        start=body.start, 
        end=body.end
    )



@router.post('/run/replay', status_code=status.HTTP_202_ACCEPTED)

def run_replay(
    body: ReplayRequest, 
    background_tasks: BackgroundTasks, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    return run_in_background(
        background_tasks, 
        tenant_id, 
        'replay', 
        main.run_replay, 
        dates=body.dates
    )



@router.get('/runs')

def list_runs(
    limit: int = Query(20, ge=1, le=100), 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        return fetch_all(
            conn,
            """
                SELECT 
                    id, kind, status, started_at, finished_at, error 
                FROM pipeline_runs
                WHERE 
                    tenant_id = :t 

                ORDER BY started_at 
                DESC 
                LIMIT :limit
            """,
            
            {'t': tenant_id, 'limit': limit},
        )



@router.get('/runs/{run_id}')

def get_run(
    run_id: UUID, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        row = fetch_one(
                conn, 
                """
                SELECT * FROM pipeline_runs 
                WHERE 
                    tenant_id = :t 
                    AND id = :id
                """, 
                {'t': tenant_id, 'id': run_id})
    
    if not row:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, 
            'run not found'
        )
    
    return row




@router.post(
    '/cleanup-runs', 
    dependencies=[Depends(require_admin)]
)

def cleanup_runs():
    """
    Cleanup Abandoned Runs for all Tenants
    """
    return cleanup_all_tenants()



@router.get('/sync-status')

def sync_status(tenant_id: UUID = Depends(authenticate_tenant)):
    """
    Get a Tenant's Stripe Resources and the status of the last sync for each resource.
    """
    
    with tenant_tx(tenant_id) as conn:
        return fetch_all(
            conn, 
            """
            SELECT 
                resource, 
                last_status, 
                last_run_at, 
                rows_loaded, 
                last_error 

            FROM sync_state 
            WHERE tenant_id = :t
            """,
            {'t': tenant_id}
        )
