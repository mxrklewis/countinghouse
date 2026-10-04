"""
StripeInsights API: Stripe Reports
"""

from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dates import utc_today
from app.core.security import authenticate_tenant
from app.db.session import tenant_tx
from app.reporting.queries import (
    account as queryAccounts, 
    alert as queryAlerts, 
    billing as queryBilling, 
    customer as queryCustomers, 
    portfolio as queryPortfolio
)


router = APIRouter()



@router.get('/portfolio')

def portfolio(
    date: Optional[date] = None, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        out = queryPortfolio.portfolio_overview(conn, tenant_id, date)
    
    if not out:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            'no snapshots yet: run /operations/run/backfill first'
        )
    
    return out



@router.get('/portfolio/series')

def portfolio_series(
    start: Optional[date] = None, 
    end: Optional[date] = None, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    end = end or utc_today()
    
    with tenant_tx(tenant_id) as conn:
        return queryPortfolio.portfolio_series(
            conn, 
            tenant_id, 
            start or end - timedelta(days=180), end
        )





# METRICS

@router.get('/mrr-movements')

def mrr_movements(
    start: Optional[date] = None, 
    end: Optional[date] = None, 
    grain: str = 'month',
    tenant_id: UUID = Depends(authenticate_tenant)

):
    end = end or utc_today()
    with tenant_tx(tenant_id) as conn:
        return queryPortfolio.mrr_movements(
            conn, 
            tenant_id, 
            start or end - timedelta(days=365), 
            end, 
            grain
        )


@router.get('/cohorts')

def cohorts(
    tenant_id: UUID = Depends(authenticate_tenant)
):
    with tenant_tx(tenant_id) as conn:
        return queryPortfolio.cohorts(conn, tenant_id)



@router.get('/forecast')

def forecast(
    horizon_days: int = Query(90, ge=7, le=365),    # 7 -> 365 days (default: 90)
    tenant_id: UUID = Depends(authenticate_tenant)
):
    with tenant_tx(tenant_id) as conn:
        return queryPortfolio.forecast(
            conn, 
            tenant_id, 
            horizon_days
        )


@router.get('/renewals')

def renewals(
    days: int = Query(60, ge=7, le=365), 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        return queryBilling.renewals(
            conn, 
            tenant_id, 
            days
        )


@router.get('/receivables')

def receivables(
    tenant_id: UUID = Depends(authenticate_tenant)
):
    with tenant_tx(tenant_id) as conn:
        return queryBilling.receivables_aging(conn, tenant_id)






# customers

@router.get('/customers')

def customers(
    date: Optional[date] = None, 
    risk: Optional[str] = None, 
    min_mrr: float = 0,
    account_id: Optional[UUID] = None, 
    sort: str = 'risk',
    limit: int = Query(50, ge=1, le=200),  # 1 -> 200 customers (default: 50)
    offset: int = Query(0, ge=0), 
    tenant_id: UUID = Depends(authenticate_tenant)
):
    
    with tenant_tx(tenant_id) as conn:
        return queryCustomers.customers(
            conn, tenant_id, date, 
            risk=risk, 
            min_mrr=min_mrr, 
            account_id=account_id, 
            sort=sort, 
            limit=limit, 
            offset=offset
        )


@router.get('/customers/{stripe_id}')

def customer(
    stripe_id: str, 
    date: Optional[date] = None, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        out = queryCustomers.customer_detail(
            conn, 
            tenant_id, stripe_id, date
        )
    
    if not out:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, 
            'customer not found'
        )
    
    return out





# accounts

@router.get('/accounts')

def accounts(
    date: Optional[date] = None, 
    sort: str = 'mrr', 
    limit: int = Query(50, ge=1, le=200), 
    offset: int = Query(0, ge=0), 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        return queryAccounts.accounts(
            conn, 
            tenant_id, date, sort, limit, offset
        )


@router.get('/accounts/{account_id}')

def account(
    account_id: UUID, 
    date: Optional[date] = None, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        out = queryAccounts.account_detail(
                conn, 
                tenant_id, account_id, date
            )
    
    if not out:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            'account not found'
        )
    
    return out





# alerts and action plan

@router.get('/alerts')

def alerts(
    date: Optional[date] = None, 
    severity: Optional[str] = None, 
    entity_type: Optional[str] = None,
    limit: int = Query(100, ge=1, le=1000),     # 1 -> 1000 alerts (default: 100)
    tenant_id: UUID = Depends(authenticate_tenant)
):
    with tenant_tx(tenant_id) as conn:
        return queryAlerts.alerts(
            conn, tenant_id, 
            date, 
            severity=severity, 
            entity_type=entity_type, 
            limit=limit
        )


@router.get('/action-plan')

def action_plan(
    date: Optional[date] = None, 
    top_n: int = Query(10, ge=1, le=50), 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        return queryAlerts.action_plan(conn, tenant_id, date, top_n)
