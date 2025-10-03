"""trigger pipelines. every call returns 202 + a run id immediately; poll /operations/runs/{id}."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.api.schemas import CatchupRequest, DailyRequest, IngestRequest, RangeRequest, ReplayRequest
from app.core.security import tenant_context
from app.db.session import fetch_all, fetch_one, tenant_tx
from app.pipelines import daily
from app.pipelines.ingest import run_ingestion
from app.pipelines.runs import run_existing, start_run

router = APIRouter(prefix="/operations", tags=["operations"])


def _launch(bg: BackgroundTasks, tenant_id: UUID, kind: str, params: dict, fn) -> dict:
    run_id = start_run(tenant_id, kind, params)
    bg.add_task(run_existing, tenant_id, run_id, fn)
    return {"run_id": run_id, "status": "running"}


@router.post("/ingest", status_code=202)
def ingest(body: IngestRequest, bg: BackgroundTasks, tenant_id: UUID = Depends(tenant_context)):
    return _launch(bg, tenant_id, "ingest", body.model_dump(), lambda: run_ingestion(tenant_id, objects=body.objects, full=body.full))


@router.post("/run/daily", status_code=202)
def run_daily(body: DailyRequest, bg: BackgroundTasks, tenant_id: UUID = Depends(tenant_context)):
    return _launch(bg, tenant_id, "daily", body.model_dump(mode="json"),
                   lambda: daily.run_daily(tenant_id, body.calculation_date, ingest=body.ingest))


@router.post("/run/backfill", status_code=202)
def run_backfill(body: RangeRequest, bg: BackgroundTasks, tenant_id: UUID = Depends(tenant_context)):
    if body.end < body.start or (body.end - body.start).days > 800:
        raise HTTPException(400, "end must be >= start and the range at most 800 days")
    return _launch(bg, tenant_id, "backfill", body.model_dump(mode="json"), lambda: daily.run_backfill(tenant_id, body.start, body.end))


@router.post("/run/catchup", status_code=202)
def run_catchup(body: CatchupRequest, bg: BackgroundTasks, tenant_id: UUID = Depends(tenant_context)):
    return _launch(bg, tenant_id, "catchup", body.model_dump(mode="json"), lambda: daily.run_catchup(tenant_id, body.start, body.end))


@router.post("/run/replay", status_code=202)
def run_replay(body: ReplayRequest, bg: BackgroundTasks, tenant_id: UUID = Depends(tenant_context)):
    return _launch(bg, tenant_id, "replay", body.model_dump(mode="json"), lambda: daily.run_replay(tenant_id, body.dates))


@router.get("/runs")
def list_runs(limit: int = 20, tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return fetch_all(conn, "SELECT id, kind, status, started_at, finished_at, error FROM pipeline_runs "
                               "WHERE tenant_id = :t ORDER BY started_at DESC LIMIT :l", {"t": tenant_id, "l": min(limit, 100)})


@router.get("/runs/{run_id}")
def get_run(run_id: UUID, tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        row = fetch_one(conn, "SELECT * FROM pipeline_runs WHERE tenant_id = :t AND id = :i", {"t": tenant_id, "i": run_id})
    if not row:
        raise HTTPException(404, "run not found")
    return row


@router.get("/sync-status")
def sync_status(tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return fetch_all(conn, "SELECT object_type, last_status, last_run_at, rows_loaded, last_error FROM sync_state WHERE tenant_id = :t", {"t": tenant_id})
