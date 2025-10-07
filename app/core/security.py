"""
API auth. this file is the single seam to replace with an idp (okta / auth0 / clerk):
swap `require_admin` + `tenant_context` for a jwt verifier that returns the tenant id.
"""

import secrets
from typing import Optional
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import admin_tx

logger = get_logger("security")


def require_admin(x_api_key: Optional[str] = Header(None)) -> bool:
    if not x_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing X-API-Key header")

    if not secrets.compare_digest(x_api_key, get_settings().ADMIN_API_KEY):
        logger.warning("admin_auth_failed")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")

    return True


def tenant_context(
    x_tenant_id: Optional[str] = Header(None),
    _admin: bool = Depends(require_admin),
) -> UUID:
    if not x_tenant_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing X-Tenant-ID header")

    try:
        tenant_id = UUID(x_tenant_id)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Tenant-ID must be a uuid")

    with admin_tx() as conn:
        found = conn.execute(text("SELECT 1 FROM tenants WHERE id = :t"), {"t": tenant_id}).first()

    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown tenant")

    return tenant_id
