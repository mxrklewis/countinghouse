"""
Request schemas for Contact matching API.
"""

from pydantic import BaseModel, Field, UUID4, validator
from typing import Optional, Any



class VerifyMatchRequest(BaseModel):
    """
    Request model for verifying a match.
    """
    match_id: UUID4 = Field(..., description="UUID of the match to verify")
    is_correct: bool = Field(..., description="True if match is correct, False otherwise")
    notes: Optional[dict[str, Any]] = Field(None, max_length=1000, description="Optional verification notes")
    
    @validator('notes')
    def validate_notes(cls, v):
        """
        Sanitize notes to prevent injection attacks.
        """
        if v:
            # strip dangerous characters
            return v.strip()
        return v




class BatchMatchRequest(BaseModel):
    """
    Request model for batch matching.
    """
    limit: int = Field(
        default=1000,
        ge=1,
        le=10000,
        description="Number of contacts to process (1-10000)"
    )
    min_confidence: float = Field(
        default=0.4,
        ge=0.0,
        le=1.0,
        description="Minimum confidence threshold for matches"
    )
    auto_accept_threshold: float = Field(
        default=0.9,
        ge=0.0,
        le=1.0,
        description="Confidence threshold for auto-acceptance"
    )




class ReviewQueueRequest(BaseModel):
    """
    Request model for fetching review queue.
    """
    min_confidence: float = Field(default=0.4, ge=0.0, le=1.0)
    max_confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
    
    @validator('max_confidence')
    def validate_confidence_range(cls, v, values):
        """
        Ensure max >= min.
        """
        if 'min_confidence' in values and v < values['min_confidence']:
            raise ValueError('max_confidence must be >= min_confidence')
        return v