"""
Pydantic Models: Opportunity Intelligence.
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






class OpportunityItem(BaseModel):  
    id: str = Field(alias="opportunity_id")
    name: str = Field(alias="opportunity_name")
    amount: float = Field(alias="deal_amount")  
    stage: int = Field(alias="current_stage") 
    health_score: float
    risk_level: str

    insights: List[Insight]
    recommendations: List[Recommendation]

    win_probability: float
    predicted_days_to_close: int
    health_trend: str



class OpportunityReport(BaseModel):
    report_metadata: dict
    portfolio_overview: dict
    critical_alerts: List
    deal_intelligence: List[OpportunityItem]