"""
StripeInsights: Database Session and Access

- tenant_tx(tenant_id)  -> transaction scoped to ONE tenant (row level security enforces it)
- admin_tx()            -> transaction without a tenant (tenants table, scheduler lookups)
"""

from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import settings



def get_engine(
) -> Engine:
    
    return create_engine(
        settings.DATABASE_URL,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_pre_ping=True,
        future=True,
    )



def dispose_engine() -> None:
    get_engine().dispose()




@contextmanager

def admin_tx():
    # global (no RLS)
    
    with get_engine().begin() as conn:
        yield conn




@contextmanager

def tenant_tx(tenant_id: UUID | str):
    """
    Transaction where `app.tenant_id` is set (RLS Enabled)
    - every policy sees only this tenant
    """
    
    with get_engine().begin() as conn:
        
        conn.execute(   
            text("SELECT set_config('app.tenant_id', :t, true)"), 
                
            {'t': str(tenant_id)}
        )
        
        yield conn
