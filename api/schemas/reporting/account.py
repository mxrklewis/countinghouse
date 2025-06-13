"""
Pydantic Models: Account Intelligence
"""

from uuid import UUID
from datetime import datetime

from typing import List, Optional
from pydantic import BaseModel, Field



class Insight(BaseModel):
    id: str = Field(alias="insight_id")
    severity: str 
    category: str 
    text: str = Field(alias="insight_text")
    consultant_insight: str
    supporting_data: dict 
    impact_type: str
    impact_value: Optional[float]
    generated_at: datetime



class Recommendation(BaseModel):
    id: str = Field(alias="recommendation_id")
    priority: int
    response_hours: int
    category: str
    action: str
    steps: List
    impact_usd: Optional[float]
    impact_description: str
    generated_at: datetime



class EntityItem(BaseModel):  
    id: str = Field(alias="account_id")
    name: str = Field(alias="account_name")
    status: str = Field(alias="account_status")
    engagement_score: float
    health_score: float
    composite_score: float

    insights: List[Insight]
    recommendations: List[Recommendation]

    predictions: dict



class AccountReport(BaseModel):
    report_metadata: dict
    portfolio_overview: dict
    anomalies: List
    critical_alerts: List
    entity_intelligence: List[EntityItem]
    predictive_analytics: dict 





class AccountListResponse(BaseModel):
    id: str
    x: int
    y: int
    z: int