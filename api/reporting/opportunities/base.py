"""
=====================================================================================
INTELLIGENCE BASE - SHARED UTILITIES
=====================================================================================
Purpose: Common functions, base classes, and utilities for all intelligence engines

Provides:
- Configuration loading
- Data fetching utilities
- Template rendering
- Impact calculations
- Common transformations
=====================================================================================
"""

import re

from datetime import date, timedelta
from typing import Dict, List, Any, Optional

from dataclasses import dataclass
from enum import Enum


from api.database.initialize import execute_query, logger



# -------------------------------------------------------------------------------------
#  ENUMS & DATA CLASSES
# -------------------------------------------------------------------------------------

class Severity(Enum):
    """Alert/insight severity levels"""
    CRITICAL = 'critical'
    HIGH = 'high'
    MEDIUM = 'medium'
    LOW = 'low'
    INFO = 'info'


class Category(Enum):
    """Insight/recommendation categories"""
    RISK = 'risk'
    OPPORTUNITY = 'opportunity'
    STALLED = 'stalled'
    REGRESSION = 'regression'
    ENGAGEMENT = 'engagement'
    DATA_QUALITY = 'data_quality'
    DEAL_RESCUE = 'deal_rescue'
    PIPELINE_MANAGEMENT = 'pipeline_management'
    PIPELINE_VELOCITY = 'pipeline_velocity'
    EXPANSION = 'expansion'
    DATA_HYGIENE = 'data_hygiene'
    REVENUE_RISK = 'revenue_risk'
    PIPELINE_HEALTH = 'pipeline_health'
    FORECASTING = 'forecasting'


@dataclass
class DealContext:
    """Complete context for a single deal"""
    opportunity_id: str
    opportunity_name: str
    account_id: str
    account_name: str
    rep_id: str
    rep_name: str
    
    # From deal_health_daily
    current_stage: int
    deal_amount: float
    expected_close_date: Optional[date]
    health_score: float
    risk_level: str
    stage_velocity_score: float
    engagement_momentum: str
    
    activities_last_7_days: int
    activities_last_30_days: int
    days_since_last_activity: Optional[int]
    
    is_stalled: bool
    is_at_risk: bool
    needs_attention: bool
    has_regressed: bool
    
    stage_duration_days: int
    stage_duration_percentile: Optional[float]
    days_to_expected_close: Optional[int]
    
    total_transacted_amount: float
    transaction_fulfillment_rate: Optional[float]
    transactions_last_30_days: int
    
    data_completeness_score: float
    activity_attribution_confidence: float
    
    calculation_date: date




# -------------------------------------------------------------------------------------
# CONTEXT BUILDING
# -------------------------------------------------------------------------------------

def build_deal_context_dict(deal: DealContext, config: Dict) -> Dict[str, Any]:
    """
    Build complete evaluation context from DealContext.
    
    This ensures ALL fields are available for condition evaluation
    in insights, recommendations, and alerts.
     
    Returns:
        Complete context dictionary with all deal fields + derived values
    """

    business_config = config.get('business_context', {})
    
    # calculate derived values
    stage_name = get_stage_name(deal.current_stage)
    previous_stage_name = get_stage_name(deal.current_stage - 1) if deal.has_regressed else None
    
    is_closed = deal.current_stage in [0, 6]
    is_high_value = deal.deal_amount >= 50000
    

    # annual risk calculation
    annual_risk = (
        deal.deal_amount * business_config.get('annual_multiplier', 12)
        if business_config.get('revenue_model') == 'recurring'
        else deal.deal_amount
    )
    

    # days overdue
    days_overdue = (
        abs(deal.days_to_expected_close) 
        if deal.days_to_expected_close and deal.days_to_expected_close < 0 
        else 0
    )
    

    # deal tier
    deal_tier = classify_deal_tier(deal.deal_amount, config)
    

    return {
        # -------------------------------------------------------------------------
        #  IDENTITY
        # -------------------------------------------------------------------------
        'opportunity_id': deal.opportunity_id,
        'opportunity_name': deal.opportunity_name,
        'account_id': deal.account_id,
        'account_name': deal.account_name,
        'rep_id': deal.rep_id,
        'rep_name': deal.rep_name,
        
        # -------------------------------------------------------------------------
        #  CORE METRICS
        # -------------------------------------------------------------------------
        'current_stage': deal.current_stage,
        'current_stage_name': stage_name,
        'previous_stage': deal.current_stage - 1 if deal.has_regressed else None,
        'previous_stage_name': previous_stage_name,
        
        'deal_amount': deal.deal_amount,
        'expected_close_date': deal.expected_close_date,
        
        'health_score': deal.health_score,
        'risk_level': deal.risk_level,
        'stage_velocity_score': deal.stage_velocity_score,
        'engagement_momentum': deal.engagement_momentum,
        
        # -------------------------------------------------------------------------
        #  ACTIVITY METRICS
        # -------------------------------------------------------------------------
        'activities_last_7_days': deal.activities_last_7_days,
        'activities_last_30_days': deal.activities_last_30_days,
        'days_since_last_activity': deal.days_since_last_activity if deal.days_since_last_activity is not None else 999,
        
        # -------------------------------------------------------------------------
        #  FLAGS (CRITICAL FOR ALERT RULES)
        # -------------------------------------------------------------------------
        'is_stalled': deal.is_stalled,
        'is_at_risk': deal.is_at_risk,
        'needs_attention': deal.needs_attention,  # ← WAS MISSING
        'has_regressed': deal.has_regressed,
        'is_closed': is_closed,  # ← Derived
        'is_high_value': is_high_value,  # ← Derived
        
        # -------------------------------------------------------------------------
        #  VELOCITY & TIMELINE
        # -------------------------------------------------------------------------
        'stage_duration_days': deal.stage_duration_days,
        'stage_duration_percentile': deal.stage_duration_percentile if deal.stage_duration_percentile is not None else 50,
        'days_to_expected_close': deal.days_to_expected_close if deal.days_to_expected_close is not None else 999,
        'days_overdue': days_overdue,
        
        # -------------------------------------------------------------------------
        #  TRANSACTIONS
        # -------------------------------------------------------------------------
        'total_transacted_amount': deal.total_transacted_amount,
        'transaction_fulfillment_rate': deal.transaction_fulfillment_rate if deal.transaction_fulfillment_rate is not None else 0.0,
        'transactions_last_30_days': deal.transactions_last_30_days,
        
        # -------------------------------------------------------------------------
        #  DATA QUALITY
        # -------------------------------------------------------------------------
        'data_completeness_score': deal.data_completeness_score,
        'activity_attribution_confidence': deal.activity_attribution_confidence,
        
        # -------------------------------------------------------------------------
        #  DERIVED / CALCULATED
        # -------------------------------------------------------------------------
        'deal_tier': deal_tier,
        'annual_risk': annual_risk,
        
        # -------------------------------------------------------------------------
        #  METADATA
        # -------------------------------------------------------------------------
        'calculation_date': deal.calculation_date,
    }





# -------------------------------------------------------------------------------------
# DATA FETCHING UTILITIES
# -------------------------------------------------------------------------------------

def fetch_deal_health_data(
    calculation_date: date,
    opportunity_ids: Optional[List[str]] = None,
    config: Dict = None
) -> List[DealContext]:
    
    """
    Fetch deal health data with all context for intelligence generation.
    
    Args:
        calculation_date: Date to fetch data for
        opportunity_ids: Specific opportunities (None = all)
        config: Intelligence configuration
    
    Returns:
        List of DealContext objects with complete deal information
    """

    
    # Build query
    query = """
        SELECT 
            dhd.opportunity_id,
            o.opportunity_name,
            dhd.account_id,
            a.account_name,
            NULL::uuid AS rep_id,
            NULL::text AS rep_name,
            
            dhd.current_stage,
            dhd.deal_amount_usd AS deal_amount,
            dhd.expected_close_date,
            dhd.health_score,
            dhd.risk_level,
            dhd.stage_velocity_score,
            dhd.engagement_momentum,
            
            dhd.activities_last_7_days,
            dhd.activities_last_30_days,
            dhd.days_since_last_activity,
            
            dhd.is_stalled,
            dhd.is_at_risk,
            dhd.needs_attention,
            dhd.has_regressed,
            
            dhd.stage_duration_days,
            dhd.stage_duration_percentile,
            dhd.days_to_expected_close,
            
            dhd.total_transacted_amount_usd AS total_transacted_amount,
            dhd.transaction_fulfillment_rate,
            dhd.transactions_last_30_days,
            
            dhd.data_completeness_score,
            dhd.activity_attribution_confidence,
            
            dhd.calculation_date
        
        FROM deal_health_daily dhd
        INNER JOIN opportunities o ON dhd.opportunity_id = o.id
        LEFT JOIN accounts a ON dhd.account_id = a.id
        
        WHERE dhd.calculation_date = :calculation_date
    """
    
    params = {"calculation_date": calculation_date}
    
    # filter by specific opportunities if provided
    if opportunity_ids:
        query += " AND dhd.opportunity_id = ANY(:opportunity_ids)"
        params["opportunity_ids"] = opportunity_ids
    
    result = execute_query(query, params)
    
    # convert to DealContext objects
    deal_contexts = []

    for row in result:
        deal_contexts.append(DealContext(
            opportunity_id=str(row[0]),
            opportunity_name=str(row[1]) if row[1] else 'Unnamed Opportunity',
            account_id=str(row[2]) if row[2] else None,
            account_name=str(row[3]) if row[3] else 'Unknown Account',
            rep_id=str(row[4]) if row[4] else None,
            rep_name=str(row[5]),
            
            current_stage=int(row[6]),
            deal_amount=float(row[7]) if row[7] else 0.0,
            expected_close_date=row[8],
            health_score=float(row[9]),
            risk_level=str(row[10]),
            stage_velocity_score=float(row[11]),
            engagement_momentum=str(row[12]),
            
            activities_last_7_days=int(row[13]),
            activities_last_30_days=int(row[14]),
            days_since_last_activity=int(row[15]) if row[15] is not None else None,
            
            is_stalled=bool(row[16]),
            is_at_risk=bool(row[17]),
            needs_attention=bool(row[18]),
            has_regressed=bool(row[19]),
            
            stage_duration_days=int(row[20]),
            stage_duration_percentile=float(row[21]) if row[21] is not None else None,
            days_to_expected_close=int(row[22]) if row[22] is not None else None,
            
            total_transacted_amount=float(row[23]),
            transaction_fulfillment_rate=float(row[24]) if row[24] is not None else None,
            transactions_last_30_days=int(row[25]),
            
            data_completeness_score=float(row[26]),
            activity_attribution_confidence=float(row[27]),
            
            calculation_date=row[28]
        ))
    
    logger.info(f"Fetched {len(deal_contexts)} deal contexts for {calculation_date}")
    
    return deal_contexts


# -------------------------------------------------------------------------------------
# TEMPLATE RENDERING
# -------------------------------------------------------------------------------------

def render_template(template: str, context: Dict[str, Any]) -> str:
    """
    Render natural language template with context variables.
    
    Supports:
    - {variable} - Simple substitution
    - {variable:,} - Number with comma formatting
    - {variable:.1f} - Number with decimal formatting
    
    Args:
        template: Template string with {variable} placeholders
        context: Dictionary of variable values
    
    Returns:
        Rendered string
    
    Example:
        >>> render_template(
        ...     "{name} (${amount:,}) shows {score}% health",
        ...     {"name": "Acme", "amount": 50000, "score": 85}
        ... )
        "Acme ($50,000) shows 85% health"
    """
    rendered = template
    
    # Find all {variable} or {variable:format} patterns
    pattern = r'\{([^}:]+)(?::([^}]+))?\}'
    
    def replacer(match):
        var_name = match.group(1)
        format_spec = match.group(2)
        
        if var_name not in context:
            return f"{{{var_name}}}"  # Leave unresolved
        
        value = context[var_name]
        
        if format_spec:
            # Apply formatting
            if format_spec == ',':
                # Comma formatting for numbers
                if isinstance(value, (int, float)):
                    return f"{value:,.0f}" if isinstance(value, int) else f"{value:,.2f}"
            else:
                # Custom format spec
                return f"{value:{format_spec}}"
        
        return str(value)
    
    rendered = re.sub(pattern, replacer, rendered)
    
    return rendered


# -------------------------------------------------------------------------------------
# CONDITION EVALUATION
# -------------------------------------------------------------------------------------

def evaluate_condition(condition: str, context: Dict[str, Any]) -> bool:
    """
    Safely evaluate a condition string against context.
    
    Supports:
    - Comparison: 'value >= 50', 'status == "active"', 'count > 10'
    - In checks: 'status in ["active", "pending"]'
    - Boolean: 'is_active == true', 'is_closed'
    
    Returns:
        True if condition is met, False otherwise
    
    Security: Uses safe evaluation - no arbitrary code execution
    """
    
    # =========================================================================
    #  NORMALIZE CONDITION
    # =========================================================================
    safe_condition = condition
    
    # replace = with == but avoid touching >=, <=, !=, ==
    safe_condition = re.sub(r'(?<![=!><])=(?![=])', '==', safe_condition)
    
    # replace 'true' and 'false' with Python True/False
    safe_condition = safe_condition.replace(' true', ' True')
    safe_condition = safe_condition.replace(' false', ' False')
    

    # =========================================================================
    # VALIDATION: Check if all variables exist in context
    # =========================================================================

    condition_without_strings = re.sub(r'"[^"]*"', '', condition.lower())
    condition_without_strings = re.sub(r"'[^']*'", '', condition_without_strings)
    
    # now extract variables
    variables = re.findall(r'\b([a-z_][a-z0-9_]*)\b', condition_without_strings)
    
    # filter out Python keywords and operators
    keywords = [
        'true', 'false', 'none', 'null',
        'in', 'and', 'or', 'not', 'is',
        'if', 'else', 'elif', 'for', 'while'
    ]
    
    missing = [v for v in variables if v not in context and v not in keywords]
    
    if missing:
        logger.error(
            f"Missing Data Error: Variables {missing} not in context | "
            f"Condition: '{condition}'"
        )
        logger.error(f"  Available keys: {sorted(context.keys())}")
        logger.error(f"  Missing keys: {missing}")
        
        # show a sample of context values for debugging
        sample_context = {k: context[k] for k in list(context.keys())[:10]}
        logger.debug(f"  Context sample: {sample_context}")
        
        return False
    
    # =========================================================================
    #  EVALUATION
    # =========================================================================
    eval_context = context.copy()
    eval_context.update({
        'True': True,
        'False': False,
        'None': None
    })
    

    try:
        result = eval(safe_condition, {"__builtins__": {}}, eval_context)
        return bool(result)
        
    except Exception as e:
        logger.error(f"Evaluation error for condition '{condition}': {e}")
        logger.debug(f"  Original: {condition}")
        logger.debug(f"  Normalized: {safe_condition}")
        logger.debug(f"  Context keys: {list(context.keys())}")
        return False
    




def evaluate_triggers(triggers: List[str], context: Dict[str, Any]) -> bool:
    """
    Evaluate multiple trigger conditions (AND logic).
    
    Args:
        triggers: List of condition strings
        context: Dictionary with variable values
    
    Returns:
        True if ALL triggers are met, False otherwise
    """
    return all(evaluate_condition(trigger, context) for trigger in triggers)


# -------------------------------------------------------------------------------------
# IMPACT CALCULATIONS
# -------------------------------------------------------------------------------------

def calculate_impact(
    formula: str,
    context: Dict[str, Any],
    config: Dict
) -> float:
    """
    Calculate financial impact using formula from config.
    
    Args:
        formula: Formula string (e.g., 'deal_amount * 12 * 0.8')
        context: Deal context with variables
        config: Configuration with multipliers
    
    Returns:
        Calculated impact value (USD)
    
    Example:
        >>> calculate_impact(
        ...     'deal_amount * 12 * 0.8',
        ...     {'deal_amount': 5000},
        ...     {}
        ... )
        48000.0
    """
    # Replace variables with values
    safe_formula = formula
    
    for var_name, value in context.items():
        if isinstance(value, (int, float)):
            safe_formula = safe_formula.replace(var_name, str(value))
    
    # Add config constants
    if 'business_context' in config:
        annual_multiplier = config['business_context'].get('annual_multiplier', 12)
        safe_formula = safe_formula.replace('annual_multiplier', str(annual_multiplier))
    
    try:
        # Evaluate formula safely
        result = eval(safe_formula, {"__builtins__": {}}, {})
        return float(result)
    except Exception as e:
        logger.warning(f"Failed to calculate impact '{formula}': {e}")
        return 0.0


# -------------------------------------------------------------------------------------
# DEAL TIER CLASSIFICATION
# -------------------------------------------------------------------------------------

def classify_deal_tier(deal_amount: float, config: Dict) -> str:
    """
    Classify deal into tier based on amount.
    
    Args:
        deal_amount: Deal value
        config: Configuration with tier definitions
    
    Returns:
        Tier label (e.g., 'Enterprise', 'High-Value', 'Standard')
    """
    tiers = config['business_context']['deal_tiers']
    
    # Sort tiers by min_amount descending
    sorted_tiers = sorted(
        tiers.items(),
        key=lambda x: x[1]['min_amount'],
        reverse=True
    )
    
    # Find first matching tier
    for tier_name, tier_def in sorted_tiers:
        if deal_amount >= tier_def['min_amount']:
            return tier_def['label']
    
    return 'Standard'


# -------------------------------------------------------------------------------------
# STAGE NAME MAPPING
# -------------------------------------------------------------------------------------

def get_stage_name(stage: int) -> str:
    """
    Convert stage number to readable name.
    
    Args:
        stage: Stage number (0-6)
    
    Returns:
        Stage name
    """
    stage_names = {
        0: 'Closed Lost',
        1: 'Stage 1',
        2: 'Stage 2',
        3: 'Stage 3',
        4: 'Stage 4',
        5: 'Stage 5',
        6: 'Closed Won'
    }
    
    return stage_names.get(stage, f'Stage {stage}')


# -------------------------------------------------------------------------------------
# AGGREGATION UTILITIES
# -------------------------------------------------------------------------------------

def aggregate_metrics(deals: List[DealContext], metric: str) -> Dict[str, float]:
    """
    Aggregate a metric across deals.
    
    Args:
        deals: List of deal contexts
        metric: Metric name to aggregate
    
    Returns:
        Dict with sum, avg, min, max, count
    """
    values = [getattr(deal, metric, 0) for deal in deals if getattr(deal, metric, None) is not None]
    
    if not values:
        return {
            'sum': 0.0,
            'avg': 0.0,
            'min': 0.0,
            'max': 0.0,
            'count': 0
        }
    
    return {
        'sum': sum(values),
        'avg': sum(values) / len(values),
        'min': min(values),
        'max': max(values),
        'count': len(values)
    }


def group_by_attribute(deals: List[DealContext], attribute: str) -> Dict[Any, List[DealContext]]:
    """
    Group deals by an attribute value.
    
    Args:
        deals: List of deal contexts
        attribute: Attribute name to group by
    
    Returns:
        Dictionary mapping attribute values to lists of deals
    """
    grouped = {}
    
    for deal in deals:
        value = getattr(deal, attribute, None)
        if value not in grouped:
            grouped[value] = []
        grouped[value].append(deal)
    
    return grouped


# -------------------------------------------------------------------------------------
# UNIQUE ID GENERATION
# -------------------------------------------------------------------------------------

def generate_id(prefix: str, *components) -> str:
    """
    Generate unique ID for insights/recommendations.
    
    Args:
        prefix: ID prefix (e.g., 'insight', 'rec', 'alert')
        *components: Components to include in hash
    
    Returns:
        Unique ID string
    
    Example:
        >>> generate_id('insight', 'opp_123', 'critical_health')
        'insight_abc123def'
    """
    import hashlib
    
    # Combine components
    combined = '_'.join(str(c) for c in components)
    
    # Generate short hash
    hash_obj = hashlib.md5(combined.encode())
    short_hash = hash_obj.hexdigest()[:8]
    
    return f"{prefix}_{short_hash}"


# -------------------------------------------------------------------------------------
# DATE UTILITIES
# -------------------------------------------------------------------------------------

def get_date_range(end_date: date, days_back: int) -> tuple:
    """
    Get start and end date for lookback period.
    
    Args:
        end_date: End date
        days_back: Number of days to look back
    
    Returns:
        Tuple of (start_date, end_date)
    """
    start_date = end_date - timedelta(days=days_back)
    return (start_date, end_date)


def format_timeframe(days: Optional[int]) -> str:
    """
    Convert days to human-readable timeframe.
    
    Args:
        days: Number of days
    
    Returns:
        Readable string (e.g., '2 weeks', '3 months')
    """
    if days is None:
        return 'unknown timeframe'
    
    if days < 0:
        return f"{abs(days)} days overdue"
    elif days == 0:
        return 'today'
    elif days == 1:
        return 'tomorrow'
    elif days <= 7:
        return f"{days} days"
    elif days <= 30:
        weeks = days // 7
        return f"{weeks} week{'s' if weeks > 1 else ''}"
    elif days <= 90:
        months = days // 30
        return f"{months} month{'s' if months > 1 else ''}"
    else:
        quarters = days // 90
        return f"{quarters} quarter{'s' if quarters > 1 else ''}"