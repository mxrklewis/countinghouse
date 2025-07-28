"""
=====================================================================================
PREDICTIVE ENGINE - WIN PROBABILITY, TIME-TO-CLOSE, REVENUE FORECASTING
=====================================================================================
Purpose: ML-ready predictions with intelligent rule-based fallbacks

Features:
- Win probability prediction (rule-based + ML-ready)
- Time-to-close prediction (velocity-based + ML-ready)
- Revenue forecasting (probability-weighted + ML-ready)
=====================================================================================
"""

from datetime import date, timedelta
from typing import Dict, List, Any
from dataclasses import dataclass

from api.database.initialize import logger
from api.reporting.opportunities.base import DealContext


@dataclass
class WinProbabilityPrediction:
    """Win probability prediction for a deal"""
    opportunity_id: str
    win_probability: float
    confidence: float
    key_factors: List[str]
    model_version: str


@dataclass
class TimeToClosePrediction:
    """Time-to-close prediction"""
    opportunity_id: str
    predicted_close_date: date
    predicted_days_remaining: int
    confidence: float
    model_version: str


# -------------------------------------------------------------------------------------
# WIN PROBABILITY PREDICTION
# -------------------------------------------------------------------------------------

def predict_win_probability_batch(
    deals: List[DealContext],
    config: Dict
) -> List[WinProbabilityPrediction]:
    """
    Predict win probability for deals.
    
    Uses ML model if available, otherwise intelligent rule-based scoring.
    
    Args:
        deals: List of deal contexts
        config: Configuration with model settings
    
    Returns:
        List of win probability predictions
    """
    
    model_config = config['predictive_engine']['win_probability']
    
    # Try to use ML model if enabled
    if model_config['model_type'] == 'ml_model' and model_config['ml_model']['enabled']:
        try:
            return _predict_with_ml_model(deals, model_config)
        except Exception as e:
            logger.warning(f"ML model failed, falling back to rule-based: {e}")
    
    # Rule-based predictions (INTELLIGENT FALLBACK)
    return _predict_win_probability_rule_based(deals, model_config)


def _predict_with_ml_model(
    deals: List[DealContext],
    model_config: Dict
) -> List[WinProbabilityPrediction]:
    """
    Use trained ML model for predictions.
    
    To implement:
    1. Load model from model_config['ml_model']['model_path']
    2. Extract features using feature engineering pipeline
    3. Generate predictions
    """
    # TODO: Implement ML model prediction
    # import joblib
    # model = joblib.load(model_config['ml_model']['model_path'])
    # features = extract_features(deals)
    # predictions = model.predict_proba(features)
    
    raise NotImplementedError("ML model not yet implemented")


def _predict_win_probability_rule_based(
    deals: List[DealContext],
    model_config: Dict
) -> List[WinProbabilityPrediction]:
    """
    Intelligent rule-based win probability prediction.
    
    Factors considered (in order of importance):
    1. Health score (35%) - Overall deal health
    2. Stage velocity (20%) - Progression speed
    3. Engagement momentum (15%) - Activity trend
    4. Stage progression (15%) - How far along
    5. Activity recency (10%) - Recent engagement
    6. Close date proximity (5%) - Urgency factor
    """

    predictions = []
    
    weights = model_config['rule_based_weights']
    engagement_scores = model_config['engagement_scores']
    
    for deal in deals:
        # Skip closed deals
        if deal.current_stage in [0, 6]:
            if deal.current_stage == 6:
                # Already won
                predictions.append(WinProbabilityPrediction(
                    opportunity_id=deal.opportunity_id,
                    win_probability=1.0,
                    confidence=1.0,
                    key_factors=['already_closed_won'],
                    model_version='rule_based_v2'
                ))
            else:
                # Already lost
                predictions.append(WinProbabilityPrediction(
                    opportunity_id=deal.opportunity_id,
                    win_probability=0.0,
                    confidence=1.0,
                    key_factors=['already_closed_lost'],
                    model_version='rule_based_v2'
                ))
            continue
        
        # === COMPONENT 1: HEALTH SCORE (35% weight) ===
        health_component = (deal.health_score / 100) * weights['health_score']
        
        # === COMPONENT 2: STAGE VELOCITY (20% weight) ===
        velocity_component = (deal.stage_velocity_score / 100) * weights['stage_velocity_score']
        
        # === COMPONENT 3: ENGAGEMENT MOMENTUM (15% weight) ===
        engagement_score = engagement_scores.get(deal.engagement_momentum, 50) / 100
        engagement_component = engagement_score * weights['engagement_momentum_score']
        
        # === COMPONENT 4: STAGE PROGRESSION (15% weight) ===
        # Later stages have higher base probability
        if deal.current_stage >= 5:
            stage_progress = 0.95
        elif deal.current_stage >= 4:
            stage_progress = 0.80
        elif deal.current_stage >= 3:
            stage_progress = 0.60
        elif deal.current_stage >= 2:
            stage_progress = 0.40
        else:
            stage_progress = 0.20
        
        stage_component = stage_progress * weights['stage_progression']
        
        # === COMPONENT 5: ACTIVITY RECENCY (10% weight) ===
        # More recent activity = higher probability
        if deal.activities_last_30_days >= 20:
            activity_score = 1.0
        elif deal.activities_last_30_days >= 10:
            activity_score = 0.8
        elif deal.activities_last_30_days >= 5:
            activity_score = 0.6
        elif deal.activities_last_30_days >= 2:
            activity_score = 0.4
        else:
            activity_score = 0.2
        
        activity_component = activity_score * weights['activity_recency']
        
        # === COMPONENT 6: CLOSE DATE PROXIMITY (5% weight) ===
        # Deals closing soon get slight boost (implies commitment)
        if deal.days_to_expected_close and deal.days_to_expected_close > 0:
            if deal.days_to_expected_close <= 7:
                close_proximity_score = 1.0
            elif deal.days_to_expected_close <= 30:
                close_proximity_score = 0.8
            elif deal.days_to_expected_close <= 90:
                close_proximity_score = 0.6
            else:
                close_proximity_score = 0.4
        else:
            close_proximity_score = 0.3  # Overdue or no date
        
        close_proximity_component = close_proximity_score * weights.get('close_date_proximity', 0.05)
        
        # === TOTAL WIN PROBABILITY ===
        win_prob = (
            health_component +
            velocity_component +
            engagement_component +
            stage_component +
            activity_component +
            close_proximity_component
        )
        
        # === PENALTIES & ADJUSTMENTS ===
        
        # Regression penalty (deal moved backwards)
        if deal.has_regressed:
            win_prob *= 0.7  # 30% penalty
        
        # Stalled penalty
        if deal.is_stalled:
            win_prob *= 0.75  # 25% penalty
        
        # Overdue penalty
        if deal.days_to_expected_close and deal.days_to_expected_close < -30:
            win_prob *= 0.6  # 40% penalty for significantly overdue
        
        # Clamp to realistic range
        win_prob = max(0.05, min(0.95, win_prob))
        
        # === IDENTIFY KEY FACTORS ===
        factors = []
        
        if deal.health_score >= 70:
            factors.append("strong_health")
        elif deal.health_score < 40:
            factors.append("poor_health")
        
        if deal.stage_velocity_score >= 75:
            factors.append("high_velocity")
        elif deal.stage_velocity_score < 40:
            factors.append("slow_velocity")
        
        if deal.engagement_momentum == 'accelerating':
            factors.append("accelerating_engagement")
        elif deal.engagement_momentum == 'stalled':
            factors.append("stalled_engagement")
        
        if deal.current_stage >= 4:
            factors.append("advanced_stage")
        elif deal.current_stage <= 2:
            factors.append("early_stage")
        
        if deal.has_regressed:
            factors.append("regressed")
        
        if deal.is_stalled:
            factors.append("stalled_deal")
        
        if not factors:
            factors = ["mid_stage", "average_indicators"]
        
        # Confidence based on data quality
        if deal.activities_last_30_days >= 5 and deal.stage_duration_days >= 7:
            confidence = 0.75
        elif deal.activities_last_30_days >= 2:
            confidence = 0.65
        else:
            confidence = 0.50
        
        predictions.append(WinProbabilityPrediction(
            opportunity_id=deal.opportunity_id,
            win_probability=round(win_prob, 3),
            confidence=round(confidence, 2),
            key_factors=factors,
            model_version='rule_based_v2'
        ))
    
    logger.info(f"Generated {len(predictions)} win probability predictions")
    return predictions


# -------------------------------------------------------------------------------------
# TIME-TO-CLOSE PREDICTION
# -------------------------------------------------------------------------------------

def predict_time_to_close_batch(
    deals: List[DealContext],
    config: Dict
) -> List[TimeToClosePrediction]:
    """
    Predict realistic time-to-close for deals.
    
    Uses velocity-based calculation with stage-specific benchmarks.
    """
    
    model_config = config['predictive_engine']['time_to_close']
    
    # Try ML model if available
    if model_config['model_type'] == 'ml_model' and model_config['ml_model']['enabled']:
        try:
            return _predict_time_to_close_ml(deals, model_config, config)
        except Exception as e:
            logger.warning(f"ML model failed, using rule-based: {e}")
    
    # Rule-based prediction
    return _predict_time_to_close_rule_based(deals, model_config, config)


def _predict_time_to_close_ml(
    deals: List[DealContext],
    model_config: Dict,
    config: Dict
) -> List[TimeToClosePrediction]:
    """ML-based time-to-close prediction (placeholder)"""
    # TODO: Implement ML model
    raise NotImplementedError("ML model not yet implemented")


def _predict_time_to_close_rule_based(
    deals: List[DealContext],
    model_config: Dict,
    config: Dict
) -> List[TimeToClosePrediction]:
    """
    Intelligent rule-based time-to-close prediction.
    
    Calculation:
    1. Estimate days needed for remaining stages (from benchmarks)
    2. Apply velocity multiplier based on deal speed
    3. Adjust for health and momentum
    """

    predictions = []
    
    velocity_multipliers = model_config['velocity_multipliers']
    sales_cycle = config['business_context']['typical_sales_cycle_days']
    
    for deal in deals:
        # Skip closed deals
        if deal.current_stage in [0, 6]:
            continue
        
        # === STEP 1: ESTIMATE BASE DAYS ===
        # Sum of typical days for remaining stages
        remaining_stages = list(range(deal.current_stage + 1, 6))
        base_days = sum(sales_cycle.get(f'stage_{i}', 21) for i in remaining_stages)
        
        if base_days == 0:
            base_days = 14  # Default if in stage 5
        
        # === STEP 2: APPLY VELOCITY MULTIPLIER ===
        if deal.stage_velocity_score >= 70:
            multiplier = velocity_multipliers['stage_velocity_high']
        elif deal.stage_velocity_score >= 40:
            multiplier = velocity_multipliers['stage_velocity_medium']
        else:
            multiplier = velocity_multipliers['stage_velocity_low']
        
        predicted_days = base_days * multiplier
        
        # === STEP 3: HEALTH & MOMENTUM ADJUSTMENTS ===
        
        # Poor health = takes longer
        if deal.health_score < 40:
            predicted_days *= 1.3
        elif deal.health_score >= 70:
            predicted_days *= 0.9
        
        # Stalled = significant delay
        if deal.is_stalled:
            predicted_days *= 1.5
        
        # Accelerating momentum = faster
        if deal.engagement_momentum == 'accelerating':
            predicted_days *= 0.85
        elif deal.engagement_momentum == 'declining':
            predicted_days *= 1.2
        
        # Regressed = major delay
        if deal.has_regressed:
            predicted_days *= 1.4
        
        # Floor at 7 days (minimum realistic close time)
        predicted_days = max(7, int(predicted_days))
        
        # Calculate predicted close date
        predicted_close = deal.calculation_date + timedelta(days=predicted_days)
        
        # Confidence based on data quality and stage
        if deal.current_stage >= 4 and deal.activities_last_30_days >= 5:
            confidence = 0.70
        elif deal.current_stage >= 3:
            confidence = 0.60
        else:
            confidence = 0.50
        
        predictions.append(TimeToClosePrediction(
            opportunity_id=deal.opportunity_id,
            predicted_close_date=predicted_close,
            predicted_days_remaining=predicted_days,
            confidence=round(confidence, 2),
            model_version='rule_based_v2'
        ))
    
    logger.info(f"Generated {len(predictions)} time-to-close predictions")
    return predictions


# -------------------------------------------------------------------------------------
# REVENUE FORECASTING
# -------------------------------------------------------------------------------------

def forecast_revenue(
    deals: List[DealContext],
    config: Dict,
    forecast_days: int = 90
) -> Dict[str, Any]:
    """
    Forecast probability-weighted revenue for next N days.
    
    Calculation:
    1. Filter to deals expected to close within forecast window
    2. Apply stage-based probability
    3. Adjust for health/risk level
    4. Sum probability-weighted values
    """
    
    model_config = config['predictive_engine']['revenue_forecast']
    stage_probs = model_config['stage_probabilities']
    health_adjustments = model_config['health_adjustments']
    
    # Determine forecast end date
    if deals:
        target_date = deals[0].calculation_date + timedelta(days=forecast_days)
    else:
        target_date = date.today() + timedelta(days=forecast_days)
    
    # Filter to active deals expected to close within window
    forecast_deals = [
        d for d in deals
        if d.expected_close_date 
        and d.expected_close_date <= target_date 
        and d.current_stage not in [0, 6]
    ]
    
    if not forecast_deals:
        return {
            'forecast_period_days': forecast_days,
            'deals_in_forecast': 0,
            'total_pipeline_value': 0.0,
            'probability_weighted_forecast': 0.0,
            'confidence_level': 0.0
        }
    
    # Calculate weighted forecast
    total_pipeline = 0.0
    weighted_pipeline = 0.0
    
    by_stage = {}
    
    for deal in forecast_deals:
        # Base probability from stage
        base_prob = stage_probs.get(deal.current_stage, 0.5)
        
        # Health adjustment
        health_multiplier = health_adjustments.get(deal.risk_level, 1.0)
        
        # Additional intelligent adjustments
        
        # Velocity adjustment
        if deal.stage_velocity_score >= 75:
            velocity_multiplier = 1.1
        elif deal.stage_velocity_score < 40:
            velocity_multiplier = 0.8
        else:
            velocity_multiplier = 1.0
        
        # Momentum adjustment
        if deal.engagement_momentum == 'accelerating':
            momentum_multiplier = 1.1
        elif deal.engagement_momentum in ['declining', 'stalled']:
            momentum_multiplier = 0.85
        else:
            momentum_multiplier = 1.0
        
        # Regression penalty
        if deal.has_regressed:
            regression_multiplier = 0.7
        else:
            regression_multiplier = 1.0
        
        # Overdue penalty
        if deal.days_to_expected_close and deal.days_to_expected_close < 0:
            overdue_multiplier = 0.75
        else:
            overdue_multiplier = 1.0
        
        # Final adjusted probability
        adjusted_prob = (
            base_prob * 
            health_multiplier * 
            velocity_multiplier * 
            momentum_multiplier *
            regression_multiplier *
            overdue_multiplier
        )
        
        # Clamp to 0-1
        adjusted_prob = max(0.0, min(1.0, adjusted_prob))
        
        # Add to totals
        total_pipeline += deal.deal_amount
        weighted_pipeline += deal.deal_amount * adjusted_prob
        
        # Track by stage
        stage = deal.current_stage
        if stage not in by_stage:
            by_stage[stage] = {
                'count': 0,
                'total_value': 0.0,
                'weighted_value': 0.0
            }
        
        by_stage[stage]['count'] += 1
        by_stage[stage]['total_value'] += deal.deal_amount
        by_stage[stage]['weighted_value'] += deal.deal_amount * adjusted_prob
    
    # Calculate confidence level
    # Higher confidence if more deals, later stages, shorter forecast window
    avg_stage = sum(d.current_stage for d in forecast_deals) / len(forecast_deals)
    
    if avg_stage >= 4 and len(forecast_deals) >= 10:
        confidence = 0.75
    elif avg_stage >= 3 and len(forecast_deals) >= 5:
        confidence = 0.65
    else:
        confidence = 0.55
    
    return {
        'forecast_period_days': forecast_days,
        'target_date': target_date.isoformat(),
        'deals_in_forecast': len(forecast_deals),
        'total_pipeline_value': round(total_pipeline, 2),
        'probability_weighted_forecast': round(weighted_pipeline, 2),
        'upside_potential': round(total_pipeline - weighted_pipeline, 2),
        'confidence_level': round(confidence, 2),
        'by_stage': {
            f'stage_{k}': {
                'count': v['count'],
                'total_value': round(v['total_value'], 2),
                'weighted_value': round(v['weighted_value'], 2)
            }
            for k, v in by_stage.items()
        }
    }


# -------------------------------------------------------------------------------------
# HELPER: EXTRACT FEATURES FOR ML MODEL
# -------------------------------------------------------------------------------------

def extract_features_for_ml(deal: DealContext) -> Dict[str, float]:
    """
    Extract features from deal context for ML model.
    
    This is used when ML model is enabled. Returns normalized features.
    """
    return {
        'health_score_norm': deal.health_score / 100,
        'stage_velocity_norm': deal.stage_velocity_score / 100,
        'stage_normalized': deal.current_stage / 5,
        'activities_last_30_norm': min(1.0, deal.activities_last_30_days / 20),
        'stage_duration_norm': min(1.0, deal.stage_duration_days / 90),
        'has_regressed': 1.0 if deal.has_regressed else 0.0,
        'is_stalled': 1.0 if deal.is_stalled else 0.0,
        'momentum_accelerating': 1.0 if deal.engagement_momentum == 'accelerating' else 0.0,
        'momentum_declining': 1.0 if deal.engagement_momentum == 'declining' else 0.0
    }