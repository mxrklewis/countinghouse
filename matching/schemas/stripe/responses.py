"""
Response schemas for Stripe - Entity matching API.
"""

from pydantic import BaseModel, Field
from uuid import UUID
from typing import List, Dict, Any
from datetime import datetime




class MatchSignalResponse(BaseModel):
    """
    Individual signal within a match.
    """
    strategy: str
    confidence: float
    evidence: Dict[str, Any]
    attribute: str




class EntityMatchResponse(BaseModel):
    """
    Single match result for review or display.
    """
    match_id: UUID
    entity_id: UUID
    target_type: str  # 'company', 'contact', or 'deal'
    target_id: UUID
    target_name: str
    confidence: float
    status: str
    signals: List[str]
    evidence: Dict[str, Any]
    metadata: Dict[str, Any]
    created_at: datetime
    
    class Config:
        from_attributes = True




class PaginatedMatchesResponse(BaseModel):
    """
    Paginated response for match review queues.
    """
    items: List[EntityMatchResponse]
    total: int
    page: int
    page_size: int
    has_next: bool
    has_prev: bool




class TargetSummaryResponse(BaseModel):
    """
    Summary of matches grouped by target (for bulk review).
    """
    target_id: UUID
    target_type: str
    target_name: str
    pending_count: int
    avg_confidence: float
    highest_confidence: float




class BatchMatchResponse(BaseModel):
    """
    Response from batch matching operation.
    """
    entity_type: str  # 'transactions' or 'customers'
    processed: int
    matches_found: int
    auto_accepted: int
    pending_review: int
    skipped_existing: int
    processing_time_seconds: float
    
    # breakdown by target type
    matches_by_target: Dict[str, int]  # {'company': 50, 'contact': 30, 'deal': 20}




class VerificationResponse(BaseModel):
    """
    Response from match verification.
    """
    status: str
    match_id: UUID
    entity_type: str
    retraining_scheduled: bool
    message: str




class StatsResponse(BaseModel):
    """
    System statistics response.
    """
    entity_type: str  # 'transactions' or 'customers'
    report: str
    timestamp: datetime
    
    class Config:
        from_attributes = True




class HealthCheckResponse(BaseModel):
    """
    API health check response.
    """
    status: str
    engine_initialized: bool
    database_connected: bool
    targets_loaded: Dict[str, int]  # {'companies': 100, 'contacts': 200, 'deals': 50}
    timestamp: datetime