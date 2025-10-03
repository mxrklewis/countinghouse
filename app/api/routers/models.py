from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.api.schemas import ModeRequest
from app.core.config import get_config
from app.core.security import tenant_context
from app.db.session import tenant_tx
from app.ml.registry import list_models, set_mode
from app.ml.training import backtest_report
from app.pipelines import daily
from app.pipelines.runs import run_existing, start_run

router = APIRouter(prefix="/models", tags=["models"])


@router.post("/train", status_code=202)
def train(bg: BackgroundTasks, tenant_id: UUID = Depends(tenant_context)):
    run_id = start_run(tenant_id, "train", {})
    bg.add_task(run_existing, tenant_id, run_id, lambda: daily.run_training(tenant_id))
    return {"run_id": run_id, "status": "running"}


@router.get("")
def models(tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return list_models(conn, tenant_id)


@router.get("/backtest")
def backtest(tenant_id: UUID = Depends(tenant_context)):
    """does the risk score actually separate customers who churned from those who stayed?"""
    return backtest_report(tenant_id)


@router.post("/mode")
def mode(body: ModeRequest, tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        ok = set_mode(conn, tenant_id, get_config("ml")["ml"]["model_name"], body.mode)
    if not ok:
        raise HTTPException(404, "no current model")
    return {"mode": body.mode}
