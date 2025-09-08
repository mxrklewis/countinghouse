"""
Response schemas for Contact matching API.
"""

from pydantic import BaseModel
from uuid import UUID
from typing import List, Optional, Dict, Any
from datetime import datetime



class MatchSignalResponse(BaseModel):
    """
    Individual signal within a match.
    """
    strategy: str
    confidence: float
    evidence: Dict[str, Any]




class ReviewItemResponse(BaseModel):
    """
    Single match item for review queue.
    """
    match_id: UUID
    contact_id: UUID
    company_id: UUID
    confidence: float
    status: str
    contact_name: str
    contact_email: Optional[str]
    company_name: str
    company_domain: Optional[str]
    signals: List[str]
    evidence: Dict[str, Any]
    created_at: datetime
    
    class Config:
        from_attributes = True




class PaginatedReviewResponse(BaseModel):
    """
    Paginated response for review queue.
    """
    items: List[ReviewItemResponse]
    total: int
    page: int
    page_size: int
    has_next: bool
    has_prev: bool




class CompanyReviewSummaryResponse(BaseModel):
    """
    Company summary for grouped review.
    """
    company_id: UUID
    company_name: str
    company_domain: Optional[str]
    pending_count: int
    avg_confidence: float
    highest_confidence: float




class BatchMatchResponse(BaseModel):
    """
    Response from batch matching operation.
    """
    processed: int
    matches_found: int
    auto_accepted: int
    pending_review: int
    skipped_existing: int
    processing_time_seconds: float




class VerificationResponse(BaseModel):
    """
    Response from match verification.
    """
    status: str
    match_id: UUID
    retraining_scheduled: bool
    message: str




class StatsResponse(BaseModel):
    """
    System statistics response.
    """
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
    timestamp: datetime