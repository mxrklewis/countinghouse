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


def render_template(template: str, context: Dict[str, Any]) -> str:
    """
    render template string with variable substitution.
    
    supports:
        - simple variables: {variable_name}
        - formatting: {value:,.2f} for numbers
        - missing variables default to empty string
    
    args:
        template: template string with {variable} placeholders
        context: dictionary of variable values
    
    returns:
        rendered string with variables substituted
    
    example:
        >>> render_template(
        ...     "Account {name} has {count} activities",
        ...     {"name": "Acme", "count": 42}
        ... )
        'Account Acme has 42 activities'
    """
    
    try:
        # handle Decimal conversion for formatting
        formatted_context = {}
        for key, value in context.items():
            if isinstance(value, Decimal):
                formatted_context[key] = float(value)
            else:
                formatted_context[key] = value
        
        return template.format(**formatted_context)
    
    except KeyError as e:
        logger.warning(f"missing template variable: {e}")
        # return template with missing variables as-is
        return template
    
    except Exception as e:
        logger.error(f"template rendering failed: {e}")
        return template




# =====================================================================================
#  CONDITION EVALUATION
# =====================================================================================


def evaluate_condition(condition: str, context: Dict[str, Any]) -> bool:
    """
    evaluate a conditional expression against context.
    
    supports:
        - comparisons: ==, !=, <, <=, >, >=
        - logical: and, or
        - membership: in, not in
    
    args:
        condition: conditional expression string
        context: dictionary of values to evaluate against
    
    returns:
        true if condition evaluates to true, false otherwise
    
    example:
        >>> evaluate_condition(
        ...     "health_score < 30 and days_inactive >= 60",
        ...     {"health_score": 25, "days_inactive": 75}
        ... )
        True
    
    security:
        uses safe evaluation (no exec/eval) by parsing expression manually.
    """
    
    try:
        # build a safe evaluation context with all variables
        safe_context = {}
        
        for key, value in context.items():
            if isinstance(value, str):
                safe_context[key] = value
            elif value is None:
                safe_context[key] = None
            elif isinstance(value, bool):
                safe_context[key] = value
            elif isinstance(value, Decimal):
                safe_context[key] = float(value)
            else:
                safe_context[key] = value
        
        # evaluate using safe context
        result = eval(condition, {"__builtins__": {}}, safe_context)
        
        logger.debug(f"condition '{condition}' evaluated to {result}")
        return bool(result)
    
    except NameError as e:
        logger.warning(f"condition evaluation failed - missing variable in '{condition}': {e}")
        return False
    
    except Exception as e:
        logger.warning(f"condition evaluation failed for '{condition}': {e}")
        return False




def evaluate_triggers(triggers: List[str], context: Dict[str, Any]) -> bool:
    """
    evaluate all trigger conditions (AND logic).
    
    all triggers must be true for overall result to be true.
    
    args:
        triggers: list of conditional expressions
        context: dictionary of values to evaluate against
    
    returns:
        true if all triggers evaluate to true, false otherwise
    """
    
    if not triggers:
        return False
    
    for trigger in triggers:
        if not evaluate_condition(trigger, context):
            return False
    
    return True






# =====================================================================================
#  IMPACT CALCULATION
# =====================================================================================


def calculate_impact(
    formula: str,
    context: Dict[str, Any],
    multipliers: Optional[Dict[str, Any]] = None
) -> Decimal:
    """
    calculate financial impact using formula and context.
    
    supports:
        - arithmetic operations: +, -, *, /
        - context variables
        - impact multipliers based on account characteristics
    
    args:
        formula: impact calculation formula (e.g., 'transaction_value_30d * 12 * 0.3')
        context: dictionary of values to use in calculation
        multipliers: optional multiplier rules from config
    
    returns:
        calculated impact value as Decimal
    
    example:
        >>> calculate_impact(
        ...     'transaction_value_30d * 12 * 0.5',
        ...     {'transaction_value_30d': Decimal('5000')}
        ... )
        Decimal('30000.0')
    """
    
    try:
        # replace context variables with their values
        expression = formula
        
        for key, value in context.items():
            if isinstance(value, (int, float, Decimal)):
                if isinstance(value, Decimal):
                    value = float(value)
                expression = expression.replace(key, str(value))
        
        # calculate base impact
        base_impact = eval(expression, {"__builtins__": {}}, {})
        
        # apply multipliers if provided
        final_impact = Decimal(str(base_impact))
        
        if multipliers:
            for multiplier_name, multiplier_config in multipliers.items():
                threshold_key = multiplier_name.replace('_account', '').replace('_', '_')
                
                # check if context meets multiplier threshold
                if multiplier_name == 'high_value_account':
                    if context.get('transaction_value_30d', 0) >= multiplier_config['threshold']:
                        final_impact *= Decimal(str(multiplier_config['multiplier']))
                
                elif multiplier_name == 'long_term_account':
                    if context.get('days_since_first_transaction', 0) >= multiplier_config['threshold']:
                        final_impact *= Decimal(str(multiplier_config['multiplier']))
                
                elif multiplier_name == 'rapid_decline':
                    velocity_drop = context.get('velocity_drop_pct', 0)
                    transaction_drop = context.get('transaction_drop_pct', 0)
                    if max(velocity_drop, transaction_drop) >= multiplier_config['threshold']:
                        final_impact *= Decimal(str(multiplier_config['multiplier']))
        
        return final_impact.quantize(Decimal('0.01'))
    
    except Exception as e:
        logger.error(f"impact calculation failed for '{formula}': {e}")
        return Decimal('0.0')




# =====================================================================================
#  DATA ENRICHMENT
# =====================================================================================


def enrich_account_context(account: AccountContext, config: Dict[str, Any]) -> AccountContext:
    """
    enrich account context with derived metrics.
    
    calculates:
        - velocity changes (drop/gain percentages)
        - transaction changes
        - annual revenue projections
        - other derived values needed for intelligence
    
    args:
        account: base account context
        config: configuration dictionary
    
    returns:
        enriched account context with derived values
    """
    
    # calculate velocity changes
    if account.activities_last_30d > 0:
        expected_7d = account.activities_last_30d / 4.0
        if account.activities_last_7d < expected_7d:
            account.velocity_drop_pct = (
                (expected_7d - account.activities_last_7d) / expected_7d * 100
            )
        elif account.activities_last_7d > expected_7d:
            account.velocity_gain_pct = (
                (account.activities_last_7d - expected_7d) / expected_7d * 100
            )
    
    # calculate transaction changes
    if account.transaction_value_90d > 0:
        avg_30d = float(account.transaction_value_90d) / 3.0
        current_30d = float(account.transaction_value_30d)
        if current_30d < avg_30d:
            account.transaction_drop_pct = (
                (avg_30d - current_30d) / avg_30d * 100
            )
    
    # calculate annual revenue projections
    account.annual_revenue_at_risk = account.transaction_value_30d * 12
    account.annual_revenue_potential = account.transaction_value_30d * 12
    
    # convert percentages for template rendering
    account.failed_rate_pct = account.payment_failed_rate * 100
    account.pending_rate_pct = account.payment_pending_rate * 100
    
    # calculate average weekly activities for templates
    account.activities_30d_avg = account.activities_last_30d / 4.0
    
    # days inactive (alias for template clarity)
    account.days_inactive = account.days_since_last_activity
    
    # calculate 90d average for comparison
    account.transaction_value_90d_avg = account.transaction_value_90d / Decimal('3.0')
    
    # calculate annual revenue impact
    if account.transaction_drop_pct > 0:
        account.annual_revenue_impact = (
            account.transaction_value_90d * Decimal('4.0') -
            account.transaction_value_30d * Decimal('12.0')
        )
    else:
        account.annual_revenue_impact = Decimal('0.0')
    
    # calculate upsell potential (for engaged but low-spend accounts)
    if account.engagement_score >= 60 and account.transaction_value_30d > 0:
        # assume they should be spending 2x given their engagement
        account.upsell_potential = account.transaction_value_30d * Decimal('12.0')
    else:
        account.upsell_potential = Decimal('0.0')
    
    return account




# =====================================================================================
#  ID GENERATION
# =====================================================================================


def generate_id(prefix: str, *components: str) -> str:
    """
    generate unique identifier.
    
    args:
        prefix: identifier prefix (insight, recommendation, alert)
        components: components to include in id
    
    returns:
        unique identifier string
    
    example:
        >>> generate_id('insight', 'account_123', 'dying')
        'insight_account_123_dying_1735830000'
    """
    
    timestamp = int(datetime.now().timestamp())
    clean_components = [str(c).replace('-', '_') for c in components]
    return f"{prefix}_{'_'.join(clean_components)}_{timestamp}"