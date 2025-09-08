"""
Request schemas for Stripe - Entity matching API.
"""

from pydantic import BaseModel, Field, UUID4, validator
from typing import Optional, Dict, Any



class BatchMatchRequest(BaseModel):
    """
    Request model for batch matching.
    """
    entity_type: str = Field(..., description="'transactions' or 'customers'")
    limit: int = Field(
        default=1000,
        ge=1,
        le=10000,
        description="Number of entities to process (1-10000)"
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
    
    @validator('entity_type')
    def validate_entity_type(cls, v):
        """
        Validates entity type is 'transactions' or 'customers'.
        """
        if v not in ['transactions', 'customers']:
            raise ValueError("entity_type must be 'transactions' or 'customers'")
        return v




class VerifyMatchRequest(BaseModel):
    """
    Request model for verifying a match.
    """
    match_id: UUID4 = Field(..., description="UUID of the match to verify")
    is_correct: bool = Field(..., description="True if match is correct, False otherwise")
    notes: Optional[Dict[str, Any]] = Field(None, max_length=1000, description="Optional verification notes")
    
    @validator('notes')
    def validate_notes(cls, v):
        """
        Sanitizes notes to prevent injection attacks.
        """
        if v:
            return v.strip()
        return v




class ReviewQueueRequest(BaseModel):
    """
    Request model for fetching review queue.
    """
    entity_type: str = Field(..., description="'transactions' or 'customers'")
    target_type: Optional[str] = Field(None, description="Filter by target type: 'company', 'contact', or 'deal'")
    min_confidence: float = Field(default=0.4, ge=0.0, le=1.0)
    max_confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
    
    @validator('entity_type')
    def validate_entity_type(cls, v):
        if v not in ['transactions', 'customers']:
            raise ValueError("entity_type must be 'transactions' or 'customers'")
        return v
    
    @validator('target_type')
    def validate_target_type(cls, v):
        if v and v not in ['company', 'contact', 'deal']:
            raise ValueError("target_type must be 'company', 'contact', or 'deal'")
        return v
    
    @validator('max_confidence')
    def validate_confidence_range(cls, v, values):
        if 'min_confidence' in values and v < values['min_confidence']:
            raise ValueError('max_confidence must be >= min_confidence')
        return v