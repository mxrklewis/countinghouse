"""
StripeInsights API: Manual Account Management 
- overrides the automatic domain grouping
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text

from app.api.schemas import AccountAssign, AccountCreate
from app.core.security import authenticate_tenant
from app.db.session import tenant_tx


router = APIRouter()


# create a brand new account for grouping customers

@router.post('/accounts', status_code=status.HTTP_201_CREATED)

def create_account(
    body: AccountCreate, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn: 
        account_id = conn.execute(
            text("""
                INSERT INTO accounts (
                    tenant_id, name, source
                ) 
                VALUES (
                    :tid, :name, 'manual'
                ) 
                RETURNING id;
            """),
            
            {'tid': tenant_id, 
             'name': body.name}
        
        ).scalar_one()
    
        
    return {'id': account_id, 
            'name': body.name, 
            'source': 'manual'}




# assign a customer an account manually (locks the account id to this customer !)
# to un-assign, set account id to `NULL`

@router.put('/customers/{stripe_id}/account')

def assign_customer(
    stripe_id: str, 
    body: AccountAssign, 
    tenant_id: UUID = Depends(authenticate_tenant)

):
    
    with tenant_tx(tenant_id) as conn: 
        res = conn.execute(
            text("""
                UPDATE customers 
                SET 
                    account_id = :a, 
                    account_locked = TRUE 
                
                WHERE tenant_id = :t AND stripe_id = :s
            """),
            
            {'a': body.account_id, 
             't': tenant_id, 
             's': stripe_id}
        )
    
    
    if not res.rowcount:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, 
            'customer not found'
        )
    
    return {'customer': stripe_id, 
            'account_id': body.account_id, 
            'locked': True}
