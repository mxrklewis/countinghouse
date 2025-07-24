"""
Intelligence base utilities

purpose:
    foundational data structures, utilities, and helper functions
    for the account intelligence engine.

exports:
    - AccountContext: comprehensive account data structure
    - Insight: insight data structure
    - Recommendation: recommendation data structure
    - Alert: alert data structure
    - Prediction: prediction data structure
    - load_config: configuration loader
    - render_template: template string substitution
    - evaluate_condition: condition evaluation engine
    - calculate_impact: impact calculation
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional, Dict, Any, List
from decimal import Decimal
import yaml

from api.database.initialize import logger




# =====================================================================================
#  DATA STRUCTURES
# =====================================================================================


@dataclass
class AccountContext:
    """
    comprehensive context for a single account.
    
    contains all metrics from account_engagement_daily plus derived values
    needed for intelligence generation.
    """
    
    # identifiers
    account_id: str
    account_name: Optional[str] = None
    calculation_date: date = None
    
    # core scores
    engagement_score: float = 0.0
    account_health_score: float = 0.0
    composite_score: float = 0.0
    account_status: str = 'unknown'
    
    # activity metrics
    emails_sent_count: int = 0
    emails_received_count: int = 0
    email_reply_rate: float = 0.0
    meetings_count: int = 0
    unique_contacts_touched: int = 0
    engagement_balance: float = 0.0
    opportunity_activity_ratio: float = 0.0
    total_touchpoints: int = 0
    activities_last_7d: int = 0
    activities_last_30d: int = 0
    activities_30d_avg: int = 0
    days_since_last_activity: int = 999
    days_inactive: int = 999
    engagement_trend: str = 'flat'
    
    # transaction metrics
    transaction_count_7d: int = 0
    transaction_count_30d: int = 0
    transaction_count_90d: int = 0
    transaction_value_7d: Decimal = Decimal('0.0')
    transaction_value_30d: Decimal = Decimal('0.0')
    transaction_value_90d: Decimal = Decimal('0.0')
    avg_transaction_size: Decimal = Decimal('0.0')
    days_since_last_transaction: int = 999
    days_since_first_transaction: int = 999
    transaction_trend: str = 'flat'
    payment_success_rate: float = 0.0
    payment_pending_rate: float = 0.0
    payment_failed_rate: float = 0.0
    
    # classification flags
    is_ghost_risk: bool = False
    is_health_risk: bool = False
    
    # derived values (calculated from metrics)
    velocity_drop_pct: float = 0.0
    velocity_gain_pct: float = 0.0
    transaction_drop_pct: float = 0.0
    health_score_delta: float = 0.0
    annual_revenue_at_risk: Decimal = Decimal('0.0')
    annual_revenue_potential: Decimal = Decimal('0.0')
    
    # historical comparison (if available)
    previous_health_score: Optional[float] = None
    previous_engagement_score: Optional[float] = None




@dataclass
class Insight:
    """natural language insight about an account."""
    
    insight_id: str
    account_id: str
    account_name: Optional[str]
    
    severity: str  # critical, high, medium, low
    category: str  # churn_risk, payment_risk, expansion, etc.
    
    insight_text: str  # natural language insight
    consultant_insight: str  # strategic reasoning
    
    supporting_data: Dict[str, Any]
    impact_type: str  # revenue_loss, revenue_expansion, etc.
    impact_value: Optional[Decimal] = None
    
    generated_at: datetime = field(default_factory=lambda: datetime.now())




@dataclass
class Recommendation:
    """actionable recommendation with specific steps."""
    
    recommendation_id: str
    account_id: str
    account_name: Optional[str]
    
    priority: int  # 1=critical, 5=low
    response_hours: int
    category: str
    
    action: str  # headline action
    steps: List[str]  # specific steps to take
    
    impact_usd: Decimal
    impact_description: str
    
    generated_at: datetime = field(default_factory=lambda: datetime.now())




@dataclass
class Alert:
    """critical alert requiring immediate attention."""
    
    alert_id: str
    alert_text: str
    
    severity: str  # critical, high
    
    affected_accounts: List[Dict[str, Any]]
    escalate_to: str
    notification_channels: List[str]
    
    generated_at: datetime = field(default_factory=lambda: datetime.now())




@dataclass
class Prediction:
    """predictive analytics for an account."""
    
    account_id: str
    account_name: Optional[str]
    
    churn_probability: float  # 0.0 to 1.0
    churn_risk_level: str  # high, medium, low
    
    revenue_forecast_30d: Decimal
    revenue_forecast_90d: Decimal
    forecast_confidence: float  # 0.0 to 1.0
    
    expansion_probability: float  # 0.0 to 1.0
    expansion_potential_usd: Decimal
    
    prediction_method: str  # rule_based or ml_model
    generated_at: datetime = field(default_factory=lambda: datetime.now())




# =====================================================================================
#  CONFIGURATION MANAGEMENT
# =====================================================================================


def load_config(config_path: str = 'accounts/config.yaml') -> Dict[str, Any]:
    """
    load intelligence configuration from yaml file.
    
    args:
        config_path: path to configuration file
    
    returns:
        configuration dictionary
    
    raises:
        FileNotFoundError: if config file doesn't exist
        yaml.YAMLError: if config is invalid yaml
    """
    
    try:
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)
        
        logger.info(f"configuration loaded from {config_path}")
        return config
    
    except FileNotFoundError:
        logger.error(f"configuration file not found: {config_path}")
        raise
    
    except yaml.YAMLError as e:
        logger.error(f"invalid yaml in configuration: {e}")
        raise




# =====================================================================================
#  TEMPLATE RENDERING
# =====================================================================================


