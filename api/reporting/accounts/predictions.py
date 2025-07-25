"""
Predictive engine: intelligent rule-based predictions with ml-ready infrastructure

purpose:
    generates predictions about account future behavior using sophisticated
    rule-based models with clear upgrade path to ml models.

philosophy:
    - multi-factor composite scoring (not simple averages)
    - intelligent penalties for red flags
    - realistic probability bounds (never 0% or 100%)
    - transparent, debuggable logic
    - ml-ready with fallback to rules

exports:
    - predict_churn_probability: churn risk prediction
    - forecast_revenue: revenue forecasting
    - predict_expansion_probability: expansion opportunity prediction
"""


from typing import Dict, Any
from decimal import Decimal

from math import exp
from api.database.initialize import logger

from api.reporting.accounts.base import (
    AccountContext,
    Prediction,
    enrich_account_context
)




# =====================================================================================
#  CHURN PREDICTION
# =====================================================================================


def predict_churn_probability(
    account: AccountContext,
    config: Dict[str, Any]
) -> float:
    """
    predict probability of account churning.
    
    uses multi-factor composite scoring with intelligent penalties:
        - health score (most important)
        - engagement score
        - payment reliability
        - activity velocity
        - transaction trend
    
    applies penalties for:
        - ghost accounts (no activity)
        - payment failures
        - velocity collapse
        - revenue decline
    
    args:
        account: enriched account context
        config: full configuration dictionary
    
    returns:
        churn probability (0.0 to 1.0)
    
    methodology:
        1. calculate component scores (weighted)
        2. apply penalty multipliers for red flags
        3. clamp to realistic range (0.05 to 0.95)
    """
    
    try:
        churn_config = config['predictive_engine']['churn_prediction']
        
        # check if ml model enabled
        if _should_use_ml_model(churn_config, config):
            return _predict_churn_with_ml(account, config)
        
        # use rule-based prediction
        return _predict_churn_rule_based(account, churn_config)
    
    except Exception as e:
        logger.error(f"churn prediction failed for account {account.account_id}: {e}")
        return 0.5  # neutral probability on error




def _predict_churn_rule_based(
    account: AccountContext,
    churn_config: Dict[str, Any]
) -> float:
    """
    rule-based churn prediction with intelligent composite scoring.
    
    this is NOT a simple average. it's a sophisticated multi-factor
    model with non-linear penalties.
    """
    
    weights = churn_config['weights']
    penalties = churn_config['penalties']
    
    # component 1: health score (normalized, inverted for churn)
    # low health = high churn risk
    health_component = (1.0 - account.account_health_score / 100) * weights['health_score']
    
    # component 2: engagement score (normalized, inverted for churn)
    engagement_component = (1.0 - account.engagement_score / 100) * weights['engagement_score']
    
    # component 3: payment reliability (inverted)
    # high failure rate = high churn risk
    payment_risk = account.payment_failed_rate
    payment_component = payment_risk * weights['payment_reliability']
    
    # component 4: activity velocity
    # stagnant activity = higher churn risk
    if account.activities_last_30d > 0:
        expected_7d = account.activities_last_30d / 4.0
        if account.activities_last_7d < expected_7d * 0.5:
            velocity_risk = 1.0
        elif account.activities_last_7d < expected_7d * 0.75:
            velocity_risk = 0.6
        else:
            velocity_risk = 0.2
    else:
        velocity_risk = 1.0  # no activity = maximum risk
    
    velocity_component = velocity_risk * weights['activity_velocity']
    
    # component 5: transaction trend
    # declining revenue = higher churn risk
    if account.transaction_trend == 'decreasing':
        trend_risk = 0.8
    elif account.transaction_trend == 'flat' and account.transaction_value_30d == 0:
        trend_risk = 1.0  # no revenue = maximum risk
    elif account.transaction_trend == 'increasing':
        trend_risk = 0.1
    else:
        trend_risk = 0.3
    
    trend_component = trend_risk * weights['transaction_trend']
    
    # base probability (sum of components)
    base_probability = (
        health_component +
        engagement_component +
        payment_component +
        velocity_component +
        trend_component
    )
    
    # apply intelligent penalties (multiplicative, not additive)
    probability = base_probability
    
    # penalty 1: ghost account
    if account.is_ghost_risk or account.days_since_last_activity >= 60:
        probability += penalties['ghost_account']
    
    # penalty 2: payment failures
    if account.payment_failed_rate >= 0.3:
        probability += penalties['payment_failure']
    
    # penalty 3: velocity collapse
    if account.velocity_drop_pct >= 70:
        probability += penalties['velocity_collapse']
    
    # penalty 4: revenue decline
    if account.transaction_drop_pct >= 50:
        probability += penalties['revenue_decline']
    
    # clamp to realistic range (never 0% or 100%)
    probability = max(0.05, min(0.95, probability))
    
    logger.debug(
        f"churn prediction for {account.account_id}: {probability:.2f} "
        f"(base: {base_probability:.2f})"
    )
    
    return round(probability, 3)




def _predict_churn_with_ml(
    account: AccountContext,
    config: Dict[str, Any]
) -> float:
    """
    ml-based churn prediction (placeholder for future ml model).
    
    when ml model is available:
        1. extract features
        2. load model
        3. predict
        4. return probability
    
    for now: fallback to rule-based.
    """
    
    logger.info(f"ml model requested but not implemented, using rule-based fallback")
    churn_config = config['predictive_engine']['churn_prediction']
    return _predict_churn_rule_based(account, churn_config)




# =====================================================================================
#  REVENUE FORECASTING
# =====================================================================================


def forecast_revenue(
    account: AccountContext,
    config: Dict[str, Any],
    forecast_days: int = 30
) -> Dict[str, Any]:
    """
    forecast future revenue based on trends and consistency.
    
    uses:
        - recent transaction values
        - trend direction (increasing/decreasing/flat)
        - consistency (variance in transaction amounts)
    
    args:
        account: enriched account context
        config: full configuration dictionary
        forecast_days: days to forecast (default: 30)
    
    returns:
        dictionary with forecast and confidence
    """
    
    try:
        forecast_config = config['predictive_engine']['revenue_forecast']
        
        # base forecast from recent activity
        if forecast_days <= 30:
            base_value = account.transaction_value_30d
        elif forecast_days <= 90:
            # scale 30d to 90d proportionally
            base_value = account.transaction_value_30d * Decimal(str(forecast_days / 30))
        else:
            # for longer periods, use 90d as baseline
            base_value = account.transaction_value_90d * Decimal(str(forecast_days / 90))
        
        # apply trend multiplier
        trend_multipliers = forecast_config['trend_multipliers']
        trend = account.transaction_trend
        
        if trend == 'increasing':
            forecast_value = base_value * Decimal(str(trend_multipliers['increasing']))
        elif trend == 'decreasing':
            forecast_value = base_value * Decimal(str(trend_multipliers['decreasing']))
        else:
            forecast_value = base_value * Decimal(str(trend_multipliers['flat']))
        
        # calculate confidence based on consistency
        confidence = _calculate_forecast_confidence(account, forecast_config)
        
        logger.debug(
            f"revenue forecast for {account.account_id}: "
            f"${forecast_value:.2f} (confidence: {confidence:.2f})"
        )
        
        return {
            'forecast_value': forecast_value,
            'confidence': confidence,
            'trend': trend,
            'base_value': base_value
        }
    
    except Exception as e:
        logger.error(f"revenue forecast failed for account {account.account_id}: {e}")
        return {
            'forecast_value': Decimal('0.0'),
            'confidence': 0.0,
            'trend': 'unknown',
            'base_value': Decimal('0.0')
        }




def _calculate_forecast_confidence(
    account: AccountContext,
    forecast_config: Dict[str, Any]
) -> float:
    """
    calculate confidence in revenue forecast based on consistency.
    
    high consistency = low variance in transaction amounts = high confidence
    """
    
    # check transaction consistency
    if account.transaction_count_90d == 0:
        return 0.0  # no data = no confidence
    
    # simple heuristic: more transactions = higher confidence
    if account.transaction_count_90d >= 10:
        consistency = 'high_consistency'
    elif account.transaction_count_90d >= 5:
        consistency = 'medium_consistency'
    else:
        consistency = 'low_consistency'
    
    confidence_factors = forecast_config['confidence_factors']
    base_confidence = confidence_factors.get(consistency, 0.5)
    
    # reduce confidence if declining
    if account.transaction_trend == 'decreasing':
        base_confidence *= 0.8
    
    return round(base_confidence, 2)




# =====================================================================================
#  EXPANSION PREDICTION
# =====================================================================================


def predict_expansion_probability(
    account: AccountContext,
    config: Dict[str, Any]
) -> Dict[str, Any]:
    """
    predict probability of successful expansion/upsell.
    
    uses:
        - engagement score (highly engaged = ready for upsell)
        - activity momentum (increasing activity = good timing)
        - current spend ratio (low spend relative to engagement = opportunity)
        - account tenure (established accounts expand more)
    
    args:
        account: enriched account context
        config: full configuration dictionary
    
    returns:
        dictionary with expansion probability and potential value
    """
    
    try:
        expansion_config = config['predictive_engine']['expansion_prediction']
        weights = expansion_config['weights']
        
        # component 1: engagement score
        # high engagement = more likely to expand
        engagement_component = (account.engagement_score / 100) * weights['engagement_score']
        
        # component 2: activity momentum
        # increasing activity = good timing for expansion
        if account.engagement_trend == 'increasing':
            momentum_score = 0.9
        elif account.velocity_gain_pct >= 30:
            momentum_score = 0.8
        else:
            momentum_score = 0.3
        
        momentum_component = momentum_score * weights['activity_momentum']
        
        # component 3: current spend ratio
        # engaged but low-spending = expansion opportunity
        if account.engagement_score >= 60 and account.transaction_value_30d > 0:
            # they're engaged, assume they could spend more
            spend_ratio_score = 0.8
        elif account.engagement_score >= 40:
            spend_ratio_score = 0.5
        else:
            spend_ratio_score = 0.2
        
        spend_component = spend_ratio_score * weights['current_spend_ratio']
        
        # component 4: account tenure
        # established accounts are more likely to expand
        if account.days_since_first_transaction >= 365:
            tenure_score = 0.9
        elif account.days_since_first_transaction >= 180:
            tenure_score = 0.7
        elif account.days_since_first_transaction >= 90:
            tenure_score = 0.5
        else:
            tenure_score = 0.3  # new accounts less likely
        
        tenure_component = tenure_score * weights['account_tenure']
        
        # base probability
        expansion_probability = (
            engagement_component +
            momentum_component +
            spend_component +
            tenure_component
        )
        
        # clamp to realistic range
        expansion_probability = max(0.05, min(0.95, expansion_probability))
        
        # calculate expansion potential (50% revenue increase as baseline)
        if account.transaction_value_30d > 0:
            expansion_potential = account.transaction_value_30d * Decimal('12.0') * Decimal('0.5')
        else:
            expansion_potential = Decimal('0.0')
        
        logger.debug(
            f"expansion prediction for {account.account_id}: {expansion_probability:.2f}"
        )
        
        return {
            'expansion_probability': round(expansion_probability, 3),
            'expansion_potential_usd': expansion_potential,
            'expansion_timing': 'good' if momentum_score >= 0.7 else 'fair'
        }
    
    except Exception as e:
        logger.error(f"expansion prediction failed for account {account.account_id}: {e}")
        return {
            'expansion_probability': 0.0,
            'expansion_potential_usd': Decimal('0.0'),
            'expansion_timing': 'unknown'
        }




# =====================================================================================
#  PREDICTION ASSEMBLY
# =====================================================================================


def generate_predictions_for_account(
    account: AccountContext,
    config: Dict[str, Any]
) -> Prediction:
    """
    generate comprehensive predictions for a single account.
    
    combines churn, revenue, and expansion predictions into single object.
    
    args:
        account: enriched account context
        config: full configuration dictionary
    
    returns:
        prediction object with all forecasts
    """
    
    try:
        # enrich account
        account = enrich_account_context(account, config)
        
        # churn prediction
        churn_prob = predict_churn_probability(account, config)
        churn_thresholds = config['predictive_engine']['churn_prediction']['thresholds']
        
        if churn_prob >= churn_thresholds['high_risk']:
            churn_risk_level = 'high'
        elif churn_prob >= churn_thresholds['medium_risk']:
            churn_risk_level = 'medium'
        else:
            churn_risk_level = 'low'
        
        # revenue forecast
        revenue_30d = forecast_revenue(account, config, forecast_days=30)
        revenue_90d = forecast_revenue(account, config, forecast_days=90)
        
        # expansion prediction
        expansion = predict_expansion_probability(account, config)
        
        prediction = Prediction(
            account_id=account.account_id,
            account_name=account.account_name or account.account_id,
            churn_probability=churn_prob,
            churn_risk_level=churn_risk_level,
            revenue_forecast_30d=revenue_30d['forecast_value'],
            revenue_forecast_90d=revenue_90d['forecast_value'],
            forecast_confidence=revenue_30d['confidence'],
            expansion_probability=expansion['expansion_probability'],
            expansion_potential_usd=expansion['expansion_potential_usd'],
            prediction_method='rule_based'
        )
        
        logger.debug(f"predictions generated for account {account.account_id}")
        return prediction
    
    except Exception as e:
        logger.error(f"prediction generation failed for account {account.account_id}: {e}")
        
        # return safe defaults
        return Prediction(
            account_id=account.account_id,
            account_name=account.account_name or account.account_id,
            churn_probability=0.5,
            churn_risk_level='medium',
            revenue_forecast_30d=Decimal('0.0'),
            revenue_forecast_90d=Decimal('0.0'),
            forecast_confidence=0.0,
            expansion_probability=0.0,
            expansion_potential_usd=Decimal('0.0'),
            prediction_method='fallback'
        )




# =====================================================================================
#  ML MODEL UTILITIES
# =====================================================================================


def _should_use_ml_model(
    prediction_config: Dict[str, Any],
    full_config: Dict[str, Any]
) -> bool:
    """determine if ml model should be used."""
    ml_config = full_config['predictive_engine']['ml_model']
    return ml_config.get('enabled', False) and ml_config.get('model_path') is not None




def extract_features_for_ml(account: AccountContext) -> Dict[str, float]:
    """
    extract normalized features for ml model.
    
    when ml model is implemented, use these features for prediction.
    all features normalized to 0-1 range.
    """
    
    return {
        # normalized scores
        'health_norm': account.account_health_score / 100,
        'engagement_norm': account.engagement_score / 100,
        'composite_norm': account.composite_score / 100,
        
        # activity features
        'activities_7d_norm': min(account.activities_last_7d / 50, 1.0),
        'activities_30d_norm': min(account.activities_last_30d / 200, 1.0),
        'activity_recency_norm': 1.0 - min(account.days_since_last_activity / 90, 1.0),
        
        # transaction features
        'transaction_count_norm': min(account.transaction_count_30d / 20, 1.0),
        'transaction_value_norm': min(float(account.transaction_value_30d) / 10000, 1.0),
        'payment_success_norm': account.payment_success_rate,
        'transaction_recency_norm': 1.0 - min(account.days_since_last_transaction / 90, 1.0),
        
        # trend features (one-hot encoded)
        'trend_increasing': 1.0 if account.engagement_trend == 'increasing' else 0.0,
        'trend_decreasing': 1.0 if account.engagement_trend == 'decreasing' else 0.0,
        'trend_flat': 1.0 if account.engagement_trend == 'flat' else 0.0,
        
        # risk flags (binary)
        'is_ghost': 1.0 if account.is_ghost_risk else 0.0,
        'is_health_risk': 1.0 if account.is_health_risk else 0.0,
        
        # derived features
        'velocity_drop_norm': min(account.velocity_drop_pct / 100, 1.0),
        'velocity_gain_norm': min(account.velocity_gain_pct / 100, 1.0),
    }