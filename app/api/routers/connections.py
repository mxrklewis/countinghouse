"""
StripeInsights API: Tenants + Stripe connections
- secrets are encrypted and never returned.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text

from app.api.schemas import ConnectionCreate, TenantCreate
from app.core.crypto import get_crypto
from app.core.security import require_admin, authenticate_tenant
from app.db.helpers import fetch_all
from app.db.session import admin_tx, tenant_tx
from app.ingestion.client import connect_stripe



router = APIRouter()


# create a new tenant

@router.post(
    '/tenants', 
    status_code=status.HTTP_201_CREATED, 
    dependencies=[Depends(require_admin)]
)

def create_tenant(body: TenantCreate): 
    with admin_tx() as conn:
        
        tenant_id = conn.execute(
                    text("""
                        INSERT INTO tenants (name) 
                        VALUES (:name)
                        RETURNING id
                    """), 
                    
                    {'name': body.name}
        
        ).scalar_one()
    
        
    return {'id': tenant_id, 
            'name': body.name}



# add a new stripe connection

@router.post('/connections', status_code=status.HTTP_201_CREATED)

def create_connection(
    body: ConnectionCreate, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    encrypted_key = None
    
    if body.kind == 'restricted_key':
        key = (body.api_key or '').strip()
        
        # deny secret keys
        if key.startswith('sk_'):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, 
                'Use a read-only restricted key (rk_...), not a full secret key.'
            )
        
        if not key.startswith('rk_'):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, 
                'api_key must be a restricted key starting with rk_'
            )
        
        
        if body.verify:
            try:
                client = connect_stripe(
                    key, 
                    max_network_retries=1  # just a verification test
                )  
                
                client.v1.customers.list(params={'limit': 1})
            
            except Exception:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST, 
                    'Stripe rejected this key (needs read access to customers, charges, invoices, subscriptions).'
                )
        
        # Fernet Encryption
        encrypted_key = get_crypto().encrypt(key)
    
    
    with tenant_tx(tenant_id) as conn:
        
        cid = conn.execute(
            text("""
                INSERT INTO stripe_connections (
                    tenant_id, kind, stripe_account_id, api_key_enc
                )

                VALUES (:tid, :kind, :aid, :e_key)
                ON CONFLICT (tenant_id, stripe_account_id)
                DO UPDATE 
                    SET kind = EXCLUDED.kind, 
                    api_key_enc = EXCLUDED.api_key_enc, 
                    status = 'active'

                RETURNING id                   
            """),
            
            {'tid': tenant_id, 
             'kind': body.kind, 
             'aid': body.stripe_account_id, 
             'e_key': encrypted_key }
        
        ).scalar_one()
    
    
    return {'id': cid, 
            'kind': body.kind, 
            'stripe_account_id': body.stripe_account_id, 
            'status': 'active'}




# list all available stripe keys (connections) per tenant

@router.get('/connections')

def list_connections(
    tenant_id: UUID = Depends(authenticate_tenant)
):
    with tenant_tx(tenant_id) as conn:
        
        return fetch_all(
            conn, 
            """
            SELECT 
                id, kind, stripe_account_id, status, livemode, created_at, last_synced_at   
            
            FROM stripe_connections 
            WHERE 
                tenant_id = :t
            """, 
            
            {'t': tenant_id}
        )



# deletes a tenant's stripe key (connection)

@router.delete(
    '/connections/{connection_id}', 
    status_code=status.HTTP_204_NO_CONTENT
)

def delete_connection(
    connection_id: UUID, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn:
        conn.execute(
            text("""
                DELETE FROM stripe_connections 
                WHERE 
                    tenant_id = :tid
                        AND 
                    id = :id
            """), 
            
            {'tid': tenant_id, 'id': connection_id}
        )
