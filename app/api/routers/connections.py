"""tenants + stripe connections. secrets are encrypted on the way in and never returned."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text

from app.api.schemas import ConnectionCreate, TenantCreate
from app.core.crypto import get_crypto
from app.core.security import require_admin, tenant_context
from app.db.session import admin_tx, fetch_all, tenant_tx
from app.ingestion.client import build_client

router = APIRouter(tags=["connections"])


@router.post("/tenants", status_code=201, dependencies=[Depends(require_admin)])
def create_tenant(body: TenantCreate):
    with admin_tx() as conn:
        tid = conn.execute(text("INSERT INTO tenants (name) VALUES (:n) RETURNING id"), {"n": body.name}).scalar_one()
    return {"id": tid, "name": body.name}


@router.post("/connections", status_code=201)
def create_connection(body: ConnectionCreate, tenant_id: UUID = Depends(tenant_context)):
    encrypted = None
    if body.kind == "restricted_key":
        key = (body.api_key or "").strip()
        if key.startswith("sk_"):
            raise HTTPException(400, "Use a read-only restricted key (rk_...), not a full secret key.")
        if not key.startswith("rk_"):
            raise HTTPException(400, "api_key must be a restricted key starting with rk_")
        if body.verify:
            try:
                build_client(key, max_network_retries=1).v1.customers.list(params={"limit": 1})
            except Exception:
                raise HTTPException(400, "Stripe rejected this key (needs read access to customers, charges, invoices, subscriptions).")
        encrypted = get_crypto().encrypt(key)

    with tenant_tx(tenant_id) as conn:
        cid = conn.execute(
            text("""INSERT INTO stripe_connections (tenant_id, kind, stripe_account_id, api_key_enc)
                    VALUES (:t, :k, :a, :e)
                    ON CONFLICT (tenant_id, stripe_account_id)
                    DO UPDATE SET kind = EXCLUDED.kind, api_key_enc = EXCLUDED.api_key_enc, status = 'active'
                    RETURNING id"""),
            {"t": tenant_id, "k": body.kind, "a": body.stripe_account_id, "e": encrypted},
        ).scalar_one()
    return {"id": cid, "kind": body.kind, "stripe_account_id": body.stripe_account_id, "status": "active"}


@router.get("/connections")
def list_connections(tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        return fetch_all(conn, "SELECT id, kind, stripe_account_id, status, livemode, created_at, last_synced_at "
                               "FROM stripe_connections WHERE tenant_id = :t", {"t": tenant_id})


@router.delete("/connections/{connection_id}", status_code=204)
def delete_connection(connection_id: UUID, tenant_id: UUID = Depends(tenant_context)):
    with tenant_tx(tenant_id) as conn:
        conn.execute(text("DELETE FROM stripe_connections WHERE tenant_id = :t AND id = :i"), {"t": tenant_id, "i": connection_id})
