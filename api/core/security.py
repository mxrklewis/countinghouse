"""
Security utilities: encryption, decryption, and authentication.
"""

import secrets
import structlog

from typing import Optional
from fastapi import HTTPException, Header, status

from api.core.config import settings


logger = structlog.get_logger()




def verify_admin_key(x_api_key: Optional[str] = Header(None)) -> bool:
    """
    Verify admin API key with timing-safe comparison.
    
    Args:
        x_api_key: API key from X-API-Key header
        
    Returns:
        True if valid
        
    Raises:
        HTTPException: If invalid or missing
    """

    if not x_api_key:
        logger.warning("admin_auth_failed", reason="missing_key")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header"
        )
    
    
    # timing-safe comparison to prevent timing attacks

    if not secrets.compare_digest(x_api_key, settings.ADMIN_API_KEY):
        logger.warning("admin_auth_failed", reason="invalid_key")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key"
        )
    

    return True