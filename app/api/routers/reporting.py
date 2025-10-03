from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.dates import utc_today
from app.core.security import tenant_context
from app.db.session import tenant_tx
from app.reporting import queries as Q

router = APIRouter(prefix="/reporting", tags=["reporting"])


@router.get("/portfolio")
def portfolio(d: Optional[date] = Query(None, alias="date"), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        out = Q.portfolio_overview(conn, tenant_id, d)
    if not out:
        raise HTTPException(404, "no snapshots yet: run /operations/run/backfill first")
    return out


@router.get("/portfolio/series")
def portfolio_series(start: Optional[date] = None, end: Optional[date] = None, tenant_id: UUID = Depends(tenant_context)):
    end = end or utc_today()
    with tenant_tx(tenant_id) as conn:
        return Q.portfolio_series(conn, tenant_id, start or end - timedelta(days=180), end)


@router.get("/mrr-movements")
def mrr_movements(start: Optional[date] = None, end: Optional[date] = None, grain: str = Query("month", pattern="^(day|month)$"),
                  tenant_id: UUID = Depends(tenant_context)):
    end = end or utc_today()
    with tenant_tx(tenant_id) as conn:
        return Q.mrr_movements(conn, tenant_id, start or end - timedelta(days=365), end, grain)


@router.get("/cohorts")
def cohorts(tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.cohorts(conn, tenant_id)


@router.get("/forecast")
def forecast(horizon_days: int = Query(90, ge=7, le=365), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.forecast(conn, tenant_id, horizon_days)


@router.get("/renewals")
def renewals(days: int = Query(60, ge=7, le=365), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.renewals(conn, tenant_id, days)


@router.get("/receivables")
def receivables(tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.receivables_aging(conn, tenant_id)


@router.get("/customers")
def customers(d: Optional[date] = Query(None, alias="date"), risk: Optional[str] = None, min_mrr: float = 0,
              account_id: Optional[UUID] = None, sort: str = Query("risk", pattern="^(risk|mrr|ltv|failures|overdue)$"),
              limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.customers(conn, tenant_id, d, risk=risk, min_mrr=min_mrr, account_id=account_id, sort=sort, limit=limit, offset=offset)


@router.get("/customers/{stripe_id}")
def customer(stripe_id: str, d: Optional[date] = Query(None, alias="date"), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        out = Q.customer_detail(conn, tenant_id, stripe_id, d)
    if not out:
        raise HTTPException(404, "customer not found")
    return out


@router.get("/accounts")
def accounts(d: Optional[date] = Query(None, alias="date"), sort: str = Query("mrr", pattern="^(mrr|risk|health)$"),
             limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.accounts(conn, tenant_id, d, sort, limit, offset)


@router.get("/accounts/{account_id}")
def account(account_id: UUID, d: Optional[date] = Query(None, alias="date"), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        out = Q.account_detail(conn, tenant_id, account_id, d)
    if not out:
        raise HTTPException(404, "account not found")
    return out


@router.get("/alerts")
def alerts(d: Optional[date] = Query(None, alias="date"), severity: Optional[str] = None, entity_type: Optional[str] = None,
           limit: int = Query(100, ge=1, le=1000), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.alerts(conn, tenant_id, d, severity=severity, entity_type=entity_type, limit=limit)


@router.get("/action-plan")
def action_plan(d: Optional[date] = Query(None, alias="date"), top_n: int = Query(10, ge=1, le=50), tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return Q.action_plan(conn, tenant_id, d, top_n)
