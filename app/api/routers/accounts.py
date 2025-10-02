"""manual account management (overrides the automatic domain grouping)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text

from app.api.schemas import AccountAssign, AccountCreate
from app.core.security import tenant_context
from app.db.session import tenant_tx

router = APIRouter(tags=["accounts"])


@router.post("/accounts", status_code=201)
def create_account(body: AccountCreate, tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        aid = conn.execute(text("INSERT INTO accounts (tenant_id, name, source) VALUES (:t, :n, 'manual') RETURNING id"),
                           {"t": tenant_id, "n": body.name}).scalar_one()
    return {"id": aid, "name": body.name, "source": "manual"}


@router.put("/customers/{stripe_id}/account")
def assign_customer(stripe_id: str, body: AccountAssign, tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        res = conn.execute(
            text("UPDATE customers SET account_id = :a, account_locked = TRUE WHERE tenant_id = :t AND stripe_id = :s"),
            {"a": body.account_id, "t": tenant_id, "s": stripe_id})
    if not res.rowcount:
        raise HTTPException(404, "customer not found")
    return {"customer": stripe_id, "account_id": body.account_id, "locked": True}
