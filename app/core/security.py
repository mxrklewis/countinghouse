"""
Counting House: API auth
"""

import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader, HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import text

from app.auth.token_verification import verify_jwt
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import admin_tx


admin_security = APIKeyHeader(name='X-API-Key')

tenant_security = HTTPBearer()



log = get_logger('security')



def require_admin(
    key: str = Depends(admin_security)
):
    
    if not key:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, 
            'Missing X-API-Key header'
        )
    
    # prevent timing attacks
    if not secrets.compare_digest(key.encode(), settings.ADMIN_API_KEY.encode()):
        log.warning('admin_auth_failed')
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, 
            'Invalid API key'
        )

    return True




def authenticate_tenant (
    creds: HTTPAuthorizationCredentials = Depends(tenant_security),
    _admin: bool = True
):

    if not _admin:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            'Invalid App API key'
        )

    
    try:
        token = creds.credentials
        payload = verify_jwt(token)

        clerk_id = payload.get('sub')

        with admin_tx() as conn:
            tenant = conn.execute(
                text("""
                    SELECT id, status FROM tenants
                    WHERE clerk_id = :clerk_id
                """), 

                {'clerk_id': clerk_id}

                ).mappings().first()


        if not tenant:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                'Tenant not found, retry shortly'
            )

        if tenant['status'] == 'deleted':
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                'Tenant is not active'
            )


        return tenant['id']

    
    except Exception as e:
        log.error('tenant_verification_failed', error=str(e))
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            'Invalid tenant context'
        )
    