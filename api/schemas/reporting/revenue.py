"""
Pydantic Models: Revenue Intelligence
"""

from uuid import UUID
from datetime import datetime

from typing import List
from pydantic import BaseModel, Field




class Insight(BaseModel):
    id: str = Field(alias="insight_id")
    severity: str 
    category: str 
    insight_text: str
    supporting_data: dict 




class Recommendation(BaseModel):
    id: str = Field(alias="recommendation_id")
    priority: int
    response_hours: int
    category: str
    action: str
    steps: List = Field(alias="suggested_steps")
    reason: str = Field(alias="urgency_reason")



class ChurnAnalysisItem(BaseModel):
    summary: dict 
    at_risk_customers: list
    insights: list[Insight]
    recommendations: list[Recommendation]



class Alert(BaseModel):
    id: str = Field(alias="alert_id")
    severity: str 
    category: str 
    customer_id: str
    customer_name: str
    mrr: float = Field(alias="mrr_usd")
    insight: str 
    recommendation : Recommendation



class RevenueReport(BaseModel):
    summary: dict = Field(alias="executive_summary")
    critical_alerts: List[Alert]
    churn_analysis: ChurnAnalysisItem
    forecasting: dict