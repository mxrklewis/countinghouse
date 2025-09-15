from fastapi import Depends
from typing import Optional

from api.database.session import get_db
from matching.database.client import DuckDBClient
from matching.stripe.core.engine import IntelligentHierarchicalMatcher



# --- matching engine singleton ---

_engine_instance: Optional[IntelligentHierarchicalMatcher] = None
_engine_initialized: bool = False


def get_matching_engine(db: DuckDBClient = Depends(get_db)) -> IntelligentHierarchicalMatcher:
    """
    Returns initialized matching engine singleton.
    Lazy initialization on first request.
    """
    global _engine_instance, _engine_initialized
    
    if _engine_instance is None:
        _engine_instance = IntelligentHierarchicalMatcher()
    
    if not _engine_initialized:
        _engine_instance.initialize(db)
        _engine_initialized = True
    
    return _engine_instance