"""
Database access (postgres only).

  tenant_tx(tenant_id)  -> transaction scoped to ONE tenant (row level security enforces it)
  admin_tx()            -> transaction without a tenant (tenants table, scheduler lookups)
  fetch_df / fetch_all  -> small read helpers
"""

from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Iterator, Optional
from uuid import UUID

import pandas as pd
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(
        s.DATABASE_URL,
        pool_size=s.DB_POOL_SIZE,
        max_overflow=s.DB_MAX_OVERFLOW,
        pool_timeout=s.DB_POOL_TIMEOUT,
        pool_pre_ping=True,
        future=True,
    )


def dispose_engine() -> None:
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()


@contextmanager
def admin_tx() -> Iterator[Connection]:
    with get_engine().begin() as conn:
        yield conn


@contextmanager
def tenant_tx(tenant_id: UUID | str) -> Iterator[Connection]:
    """transaction where `app.tenant_id` is set, so every policy sees only this tenant."""
    with get_engine().begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        yield conn


def fetch_df(conn: Connection, sql: str, params: Optional[dict[str, Any]] = None) -> pd.DataFrame:
    result = conn.execute(text(sql), params or {})
    return pd.DataFrame(result.fetchall(), columns=list(result.keys()))


def fetch_all(conn: Connection, sql: str, params: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    result = conn.execute(text(sql), params or {})
    return [dict(row) for row in result.mappings().all()]


def fetch_one(conn: Connection, sql: str, params: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
    row = conn.execute(text(sql), params or {}).mappings().first()
    return dict(row) if row else None
