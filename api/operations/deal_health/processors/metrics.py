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

