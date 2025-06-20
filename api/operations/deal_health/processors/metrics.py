"""
=====================================================================================
DEAL HEALTH METRICS DERIVATION LAYER
=====================================================================================
Purpose: Calculate all health metrics from snapshot data
Version: 2.1.0 (Smart Attribution - Temporal Proximity + Multi-Deal Awareness)

KEY CHANGES:
- Activities/transactions now weighted by temporal proximity
- Multi-deal accounts handled intelligently
- Closed deals (stage 0/6) get minimal weight
- Direct links (opportunity_id match) get maximum weight


Organized into three logical phases:
1. Base Metrics - Attribution-aware calculations
2. Scoring & Classification - Normalized scores and risk levels
3. Advanced Metrics - Composite insights and predictions
=====================================================================================
"""

from datetime import date, datetime, timedelta
from typing import Dict, List, Any, Optional

from api.database.initialize import execute_query



# =====================================================================================
# PHASE 1: BASE METRICS - SMART ATTRIBUTION
# =====================================================================================

# -------------------------------------------------------------------------------------
# HELPER: Calculate Temporal Proximity Score
# -------------------------------------------------------------------------------------

def calculate_temporal_proximity(
    activity_date: datetime,
    opportunity_created_date: datetime,
    opportunity_updated_date: datetime,
    opportunity_stage: int,
    config: Dict
) -> float:
    """
    Calculate confidence score (0.0-1.0) that activity is for this opportunity.
    
    Rules:
    1. Closed deals (stage 0 or 6) → 5% weight
    2. Activities before deal existed → 10% weight
    3. Activities near last update → high weight (decay over time)
    """
    
    activity_date_only = activity_date.date()
    created_date_only = opportunity_created_date.date()
    updated_date_only = opportunity_updated_date.date()
    
    # Rule 1: Closed deals get minimal weight
    if opportunity_stage in [0, 6]:
        return 0.05
    
    # Rule 2: Activity before deal existed
    if activity_date_only < created_date_only:
        return 0.1
    
    # Rule 3: Decay based on distance from last update
    days_from_update = abs((activity_date_only - updated_date_only).days)
    
    proximity_cfg = config['activity_attribution']['temporal_proximity']
    thresholds = proximity_cfg['decay_thresholds']
    
    if days_from_update <= thresholds['excellent']['days']:
        return thresholds['excellent']['confidence']
    elif days_from_update <= thresholds['good']['days']:
        return thresholds['good']['confidence']
    elif days_from_update <= thresholds['moderate']['days']:
        return thresholds['moderate']['confidence']
    elif days_from_update <= thresholds['poor']['days']:
        return thresholds['poor']['confidence']
    else:
        return thresholds['minimal']['confidence']


# -------------------------------------------------------------------------------------
# HELPER: Get Competing Deals
# -------------------------------------------------------------------------------------

def get_competing_deals(
    account_id: str,
    current_opportunity_id: str,
    calculation_date: date
) -> List[Dict]:
    """Get all OTHER opportunities for this account."""
    
    query = """
        SELECT 
            id,
            stage,
            created_date,
            updated_date
        FROM opportunities
        WHERE account_id = :account_id
          AND id != :current_opportunity_id
          AND created_date::date <= :calculation_date
        ORDER BY updated_date DESC
    """
    
    result = execute_query(query, {
        "account_id": account_id,
        "current_opportunity_id": current_opportunity_id,
        "calculation_date": calculation_date
    })
    
    deals = []
    for row in result:
        deals.append({
            'opportunity_id': str(row[0]),
            'stage': int(row[1]),
            'created_date': row[2],
            'updated_date': row[3]
        })
    
    return deals


# -------------------------------------------------------------------------------------
# BASE METRIC 1: Activity Metrics (FIXED - Hybrid Approach)
# -------------------------------------------------------------------------------------

def calculate_activity_metrics_smart(
    activities: List[Dict],
    opportunity_id: str,
    opportunity_created_date: datetime,
    opportunity_updated_date: datetime,
    opportunity_stage: int,
    account_id: str,
    calculation_date: date,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate activity metrics with HYBRID approach:
    
    FOR DISPLAY (what users see):
    - activities_last_7_days: RAW count of ALL activities
    - activities_last_30_days: RAW count of ALL activities
    - days_since_last_activity: Days since ANY activity happened
    
    FOR HEALTH CALCULATION (internal):
    - weighted_activity_score: Smart weighted value for health
    - direct_activity_count: Count of explicitly linked activities
    
    Returns:
        Dict with both display metrics AND internal health metrics
    """
    
    windows = config['activity_windows']
    seven_days_ago = calculation_date - timedelta(days=windows['short_term_days'])
    thirty_days_ago = calculation_date - timedelta(days=windows['medium_term_days'])
    
    # DISPLAY METRICS (raw counts)
    raw_activities_7d = 0
    raw_activities_30d = 0
    last_activity_date = None
    
    # HEALTH METRICS (weighted)
    weighted_score_7d = 0.0
    weighted_score_30d = 0.0
    direct_count = 0
    total_confidence = 0.0
    
    # Get competing deals for weight distribution
    competing_deals = get_competing_deals(account_id, opportunity_id, calculation_date)
    
    for activity in activities:
        activity_datetime = activity['activity_date']
        activity_date = activity_datetime.date()
        activity_opp_id = activity['opportunity_id']
        
        # Track last activity (for ANY activity)
        if last_activity_date is None or activity_datetime > last_activity_date:
            last_activity_date = activity_datetime
        
        # COUNT RAW ACTIVITIES (no weighting)
        if activity_date >= seven_days_ago:
            raw_activities_7d += 1
        
        if activity_date >= thirty_days_ago:
            raw_activities_30d += 1
        
        # CALCULATE WEIGHT (for health score)
        if activity_opp_id == opportunity_id:
            # Direct match - full weight
            weight = 1.0
            direct_count += 1
        
        elif activity_opp_id is None:
            # Account-level - calculate proximity
            proximity = calculate_temporal_proximity(
                activity_datetime,
                opportunity_created_date,
                opportunity_updated_date,
                opportunity_stage,
                config
            )
            
            # Multi-deal distribution
            if competing_deals:
                competing_proximities = []
                for competing_deal in competing_deals:
                    comp_proximity = calculate_temporal_proximity(
                        activity_datetime,
                        competing_deal['created_date'],
                        competing_deal['updated_date'],
                        competing_deal['stage'],
                        config
                    )
                    competing_proximities.append(comp_proximity)
                
                total_proximity = proximity + sum(competing_proximities)
                weight = proximity / total_proximity if total_proximity > 0 else proximity
            else:
                weight = proximity
        
        else:
            # Linked to different opportunity
            weight = 0.0
        
        # Apply weight to health score calculation
        if activity_date >= seven_days_ago:
            weighted_score_7d += weight
        
        if activity_date >= thirty_days_ago:
            weighted_score_30d += weight
            total_confidence += weight
    
    # Calculate attribution confidence
    if raw_activities_30d > 0:
        direct_boost = min(1.0, direct_count * 0.2)
        base_confidence = total_confidence / raw_activities_30d
        attribution_confidence = min(1.0, base_confidence + direct_boost)
    else:
        attribution_confidence = 0.0
    
    # Days since last activity
    if last_activity_date:
        days_since_last = (datetime.now(last_activity_date.tzinfo) - last_activity_date).days
    else:
        days_since_last = None
    
    return {
        # DISPLAY METRICS (what users see)
        'activities_last_7_days': raw_activities_7d,         # INTEGER
        'activities_last_30_days': raw_activities_30d,       # INTEGER
        'days_since_last_activity': days_since_last,         # INTEGER or None
        'last_activity_date': last_activity_date,
        
        # HEALTH METRICS (internal - for scoring)
        'weighted_activity_score_7d': round(weighted_score_7d, 2),
        'weighted_activity_score_30d': round(weighted_score_30d, 2),
        'opp_specific_activity_count': direct_count,         # INTEGER
        'activity_attribution_confidence': round(attribution_confidence, 3)
    }


# -------------------------------------------------------------------------------------
# BASE METRIC 2: Transaction Metrics (TRACKING ONLY - NO HEALTH IMPACT)
# -------------------------------------------------------------------------------------

def calculate_transaction_metrics_simple(
    transactions: List[Dict],
    opportunity_id: str,
    deal_amount: float,
    calculation_date: date
) -> Dict[str, Any]:
    """
    Calculate transaction metrics for TRACKING ONLY.
    
    CRITICAL: Transactions DO NOT affect health score.
    They're tracked for reference and revenue analytics.
    
    Returns:
        - total_transacted_amount (float)
        - transaction_fulfillment_rate (float or None)
        - transactions_last_30_days (int)
    """
    
    thirty_days_ago = calculation_date - timedelta(days=30)
    
    # Only count direct transactions (explicitly linked to this opp)
    direct_transactions = [
        t for t in transactions 
        if t['opportunity_id'] == opportunity_id
    ]
    
    if not direct_transactions:
        return {
            'total_transacted_amount': 0.0,
            'transaction_fulfillment_rate': None,
            'transactions_last_30_days': 0
        }
    
    # Calculate totals
    total_amount = sum(t['transaction_amount'] for t in direct_transactions)
    
    recent_transactions = [
        t for t in direct_transactions 
        if t['transaction_date'] >= thirty_days_ago
    ]
    transactions_30d = len(recent_transactions)
    
    # Fulfillment rate
    if deal_amount and deal_amount > 0:
        fulfillment_rate = total_amount / deal_amount
    else:
        fulfillment_rate = None
    
    return {
        'total_transacted_amount': round(total_amount, 2),
        'transaction_fulfillment_rate': round(fulfillment_rate, 3) if fulfillment_rate is not None else None,
        'transactions_last_30_days': transactions_30d
    }


# -------------------------------------------------------------------------------------
# BASE METRIC 3: Stage Performance (Unchanged)
# -------------------------------------------------------------------------------------

def calculate_stage_performance(
    stage_history: List[Dict],
    current_stage: int,
    stage_duration_days: int,
    benchmarks: Dict[str, float],
    config: Dict
) -> Dict[str, Any]:
    """Calculate stage-specific performance metrics."""
    
    # Calculate percentile
    if benchmarks and stage_duration_days > 0:
        if stage_duration_days <= benchmarks['p25']:
            percentile = 25.0 * (stage_duration_days / benchmarks['p25']) if benchmarks['p25'] > 0 else 0
        elif stage_duration_days <= benchmarks['p50']:
            percentile = 25.0 + 25.0 * ((stage_duration_days - benchmarks['p25']) / 
                                        (benchmarks['p50'] - benchmarks['p25']))
        elif stage_duration_days <= benchmarks['p75']:
            percentile = 50.0 + 25.0 * ((stage_duration_days - benchmarks['p50']) / 
                                        (benchmarks['p75'] - benchmarks['p50']))
        elif stage_duration_days <= benchmarks['p90']:
            percentile = 75.0 + 15.0 * ((stage_duration_days - benchmarks['p75']) / 
                                        (benchmarks['p90'] - benchmarks['p75']))
        else:
            percentile = 90.0 + min(10.0, (stage_duration_days - benchmarks['p90']) / benchmarks['p90'] * 10)
    else:
        percentile = None
    
    # Check for regression
    has_regressed = False
    if len(stage_history) >= 2:
        for i in range(len(stage_history) - 1):
            current_entry = stage_history[i]
            next_entry = stage_history[i + 1]
            
            if next_entry['stage'] < current_entry['stage'] and next_entry['stage'] != 0:
                has_regressed = True
                break
    
    # Detect skipped stages
    stages_skipped = []
    if len(stage_history) >= 2:
        for i in range(len(stage_history) - 1):
            current_entry = stage_history[i]
            next_entry = stage_history[i + 1]
            
            if next_entry['stage'] > current_entry['stage'] + 1 and next_entry['stage'] != 6:
                for skipped_stage in range(current_entry['stage'] + 1, next_entry['stage']):
                    stages_skipped.append(skipped_stage)
    
    # Progression velocity
    if stage_history and len(stage_history) > 1:
        total_days = sum(s['days_in_stage'] for s in stage_history)
        stages_progressed = len(stage_history) - 1
        progression_velocity = stages_progressed / total_days if total_days > 0 else 0.0
    else:
        progression_velocity = 0.0
    
    return {
        'stage_duration_days': stage_duration_days,
        'stage_duration_percentile': round(percentile, 1) if percentile is not None else None,
        'has_regressed': has_regressed,
        'stages_skipped': stages_skipped,
        'progression_velocity': round(progression_velocity, 4)
    }


# -------------------------------------------------------------------------------------
# BASE METRIC 4: Forecast Reliability (Placeholder)
# -------------------------------------------------------------------------------------

def calculate_forecast_reliability(
    opportunity_id: str,
    expected_close_date: Optional[date],
    config: Dict
) -> Dict[str, Any]:
    """Placeholder for forecast reliability metrics."""
    return {
        'forecast_stability_score': None,
        'close_date_slip_days': None,
        'close_date_change_count': 0
    }


# =====================================================================================
# PHASE 2: SCORING & CLASSIFICATION
# =====================================================================================

# -------------------------------------------------------------------------------------
# SCORE 1: Health Score (FIXED - No Transaction Influence)
# -------------------------------------------------------------------------------------

def calculate_health_score(
    deal_basics: Dict,
    activity_metrics: Dict,
    stage_performance: Dict,
    config: Dict
) -> float:
    """
    Calculate composite health score (0-100).
    
    FORMULA (SIMPLIFIED):
    = base_score (60)
    + weighted_activity_contribution (0-40 points)
    + direct_activity_boost (0-20 points)
    - stage_duration_penalty (0-25 points)
    + close_date_factor (-20 to +5 points)
    - regression_penalty (0-15 points)
    
    REMOVED: All transaction influence
    
    Returns:
        Float between 0-100
    """
    
    health_cfg = config['health_scoring']
    score = float(health_cfg['base_score'])
    
    # Activity Factor - Uses WEIGHTED score (not raw count)
    weighted_activities = activity_metrics['weighted_activity_score_30d']
    activity_points = min(
        health_cfg['max_activity_points'],
        weighted_activities * health_cfg['activity_points_multiplier']
    )
    score += activity_points
    
    # Direct Activity Boost (explicit linkage bonus)
    direct_count = activity_metrics['opp_specific_activity_count']
    direct_boost = min(
        health_cfg['max_direct_activity_boost'],
        direct_count * health_cfg['direct_activity_boost_multiplier']
    )
    score += direct_boost
    
    # Stage Duration Penalty
    stage_penalties = health_cfg['stage_time_penalties']
    if stage_performance['stage_duration_days'] > stage_penalties['severe_days']:
        score -= stage_penalties['severe_penalty']
    elif stage_performance['stage_duration_days'] > stage_penalties['moderate_days']:
        score -= stage_penalties['moderate_penalty']
    
    # Close Date Factor
    close_adjustments = health_cfg['close_date_adjustments']
    days_to_close = deal_basics['days_to_expected_close']
    
    if days_to_close is not None:
        if days_to_close < 0:
            score -= close_adjustments['past_due_penalty']
        elif 0 <= days_to_close <= close_adjustments['closing_soon_days']:
            score += close_adjustments['closing_soon_bonus']
    
    # Regression Penalty
    if stage_performance['has_regressed']:
        score -= 15.0
    
    # Clamp to 0-100
    score = max(0.0, min(100.0, score))
    
    return round(score, 2)


# -------------------------------------------------------------------------------------
# SCORE 2: Risk Level Classification (Unchanged)
# -------------------------------------------------------------------------------------

def classify_risk_level(health_score: float, config: Dict) -> str:
    """Classify deal risk level based on health score."""
    risk_cfg = config['health_scoring']['risk_levels']
    
    if health_score >= risk_cfg['low_threshold']:
        return 'low'
    elif health_score >= risk_cfg['medium_threshold']:
        return 'medium'
    elif health_score >= risk_cfg['critical_threshold']:
        return 'high'
    else:
        return 'critical'


# -------------------------------------------------------------------------------------
# SCORE 3: Stage Velocity Score
# -------------------------------------------------------------------------------------

def calculate_stage_velocity_score(
    stage_performance: Dict,
    activity_metrics: Dict,
    config: Dict
) -> float:
    """Calculate how quickly the deal is moving (0-100)."""
    
    velocity_cfg = config['velocity_scoring']
    stage_velocity_cfg = config['stage_velocity']
    
    stage_days = stage_performance['stage_duration_days']
    
    # Use WEIGHTED activities for velocity (more accurate)
    if stage_days > 0:
        activity_rate = activity_metrics['weighted_activity_score_30d'] / stage_days
    else:
        activity_rate = activity_metrics['weighted_activity_score_7d'] * 2
    
    if activity_rate >= velocity_cfg['excellent_velocity']:
        base_score = 100.0
    elif activity_rate >= velocity_cfg['good_velocity']:
        ratio = (activity_rate - velocity_cfg['good_velocity']) / \
                (velocity_cfg['excellent_velocity'] - velocity_cfg['good_velocity'])
        base_score = 75.0 + (25.0 * ratio)
    elif activity_rate >= velocity_cfg['moderate_velocity']:
        ratio = (activity_rate - velocity_cfg['moderate_velocity']) / \
                (velocity_cfg['good_velocity'] - velocity_cfg['moderate_velocity'])
        base_score = 50.0 + (25.0 * ratio)
    elif activity_rate >= velocity_cfg['poor_velocity']:
        ratio = (activity_rate - velocity_cfg['poor_velocity']) / \
                (velocity_cfg['moderate_velocity'] - velocity_cfg['poor_velocity'])
        base_score = 25.0 + (25.0 * ratio)
    else:
        base_score = 25.0 * (activity_rate / velocity_cfg['poor_velocity']) if velocity_cfg['poor_velocity'] > 0 else 0
    
    percentile = stage_performance['stage_duration_percentile']
    if percentile is not None:
        if percentile <= 25:
            percentile_adjustment = 10.0
        elif percentile <= 50:
            percentile_adjustment = 5.0
        elif percentile <= 75:
            percentile_adjustment = 0.0
        else:
            percentile_adjustment = -10.0
        base_score += percentile_adjustment
    
    if stage_performance['has_regressed']:
        base_score -= stage_velocity_cfg['regression_penalty']
    
    score = max(0.0, min(100.0, base_score))
    return round(score, 2)


# -------------------------------------------------------------------------------------
# SCORE 4: Engagement Momentum
# -------------------------------------------------------------------------------------

def classify_engagement_momentum(
    activity_metrics: Dict,
    config: Dict
) -> str:
    """Classify engagement trend."""
    
    momentum_cfg = config['engagement_momentum']
    
    # Use RAW counts for momentum (easier to understand)
    recent_activities = activity_metrics['activities_last_7_days']
    total_30d = activity_metrics['activities_last_30_days']
    
    baseline_activities = total_30d - recent_activities
    recent_rate = recent_activities / 7.0
    baseline_rate = baseline_activities / 23.0 if baseline_activities > 0 else 0.0
    
    if baseline_rate > 0:
        momentum_ratio = recent_rate / baseline_rate
    else:
        if recent_activities >= 5:
            return 'accelerating'
        elif recent_activities >= 2:
            return 'stable'
        elif recent_activities >= 1:
            return 'declining'
        else:
            return 'stalled'
    
    if momentum_ratio >= momentum_cfg['classification']['accelerating_threshold']:
        return 'accelerating'
    elif momentum_ratio >= 1.0:
        return 'stable'
    elif momentum_ratio >= momentum_cfg['classification']['declining_threshold']:
        return 'declining'
    else:
        return 'stalled'


# =====================================================================================
# PHASE 3: ADVANCED METRICS & FLAGS
# =====================================================================================

def is_deal_stalled(activity_metrics: Dict, stage_performance: Dict, config: Dict) -> bool:
    """Determine if deal is stalled."""
    flags_cfg = config['deal_flags']['is_stalled']
    
    days_since_activity = activity_metrics['days_since_last_activity']
    if days_since_activity is not None and days_since_activity > flags_cfg['no_activity_days']:
        return True
    
    if stage_performance['stage_duration_days'] > flags_cfg['stuck_in_stage_days']:
        return True
    
    return False


def is_deal_at_risk(health_score: float, risk_level: str, deal_basics: Dict, 
                    stage_performance: Dict, config: Dict) -> bool:
    """Determine if deal is at risk."""
    flags_cfg = config['deal_flags']['is_at_risk']
    
    if health_score < flags_cfg['health_score_threshold']:
        return True
    
    if risk_level in ['high', 'critical']:
        return True
    
    days_to_close = deal_basics['days_to_expected_close']
    if days_to_close is not None and days_to_close < 0:
        return True
    
    if stage_performance['has_regressed']:
        return True
    
    return False


def needs_attention(is_stalled: bool, is_at_risk: bool, 
                   data_completeness_score: float, config: Dict) -> bool:
    """Determine if deal needs immediate attention."""
    flags_cfg = config['deal_flags']['needs_attention']
    
    if is_stalled or is_at_risk:
        return True
    
    completeness_threshold = flags_cfg['low_data_completeness_threshold']
    if data_completeness_score < completeness_threshold:
        return True
    
    return False


def calculate_data_completeness_score(all_metrics: Dict, config: Dict) -> float:
    """Calculate data completeness score (0-100)."""
    
    weights = config['data_completeness']['field_weights']
    zero_treatment = config['data_completeness']['zero_value_treatment']
    
    total_weight = sum(weights.values())
    achieved_weight = 0.0
    
    for field, weight in weights.items():
        value = all_metrics.get(field)
        
        if value is None:
            continue
        
        if field in zero_treatment:
            treatment = zero_treatment[field]
            
            if treatment == 'incomplete' and value == 0:
                continue
            elif treatment == 'complete':
                achieved_weight += weight
        else:
            achieved_weight += weight
    
    if total_weight > 0:
        completeness = (achieved_weight / total_weight) * 100.0
    else:
        completeness = 100.0
    
    return round(completeness, 2)