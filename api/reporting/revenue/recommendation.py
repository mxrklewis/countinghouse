"""
=====================================================================================
RECOMMENDATION ENGINE
=====================================================================================
Purpose: Generate specific, prioritized, actionable recommendations
Version: 1.0.0
Last Updated: 2025-12-20

Provides concrete actions with expected impact and priority.
=====================================================================================
"""

from datetime import date
from typing import Dict, List, Any, Optional
from api.database.initialize import logger


# -------------------------------------------------------------------------------------
# RECOMMENDATION 1: HIGH-VALUE CHURN RISK
# -------------------------------------------------------------------------------------

def recommend_high_value_churn_intervention(
    customer_data: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Generate recommendation for high-value customer at churn risk.
    
    Returns:
        Recommendation dict with action, priority, steps, impact
    """
    customer_id = customer_data['customer_id']
    mrr_usd = customer_data.get('mrr_usd', 0)
    churn_score = customer_data.get('churn_risk_score', 0)
    
    # Get rule from config
    rule = config['recommendation_rules']['high_value_churn_risk']
    action_config = rule['actions']['immediate_outreach']
    
    # Calculate impact
    annual_revenue = mrr_usd * 12
    expected_impact = eval(config['recommendation_rules']['high_value_churn_risk']['actions']['immediate_outreach']['impact_calculation'], {'mrr_usd': mrr_usd})
    
    # Customize steps based on specific risk factors
    steps = action_config['suggested_steps'].copy()
    
    if customer_data.get('consecutive_payment_failures', 0) >= 2:
        steps.insert(2, 'Verify payment method is valid')
        steps.insert(3, 'Process manual payment if needed')
    
    if customer_data.get('has_cancellation_pending'):
        steps.insert(1, 'Understand cancellation reason')
        steps.insert(2, 'Present retention offer')
    
    return {
        'recommendation_id': f'rec_churn_{customer_id}_{date.today().isoformat()}',
        'action': 'immediate_outreach',
        'priority': action_config['priority'],
        'response_time_hours': action_config['response_time_hours'],
        'category': 'retention',
        'suggested_steps': steps,
        'expected_impact': {
            'revenue_usd': expected_impact,
            'timeframe': 'annual',
            'probability': 0.8,  # 80% retention probability with intervention
            'description': f"Prevent ${expected_impact:,.0f} annual revenue loss"
        },
        'urgency_reason': f"Churn risk score: {churn_score:.0f}/100",
        'customer_context': {
            'customer_id': customer_id,
            'mrr_usd': mrr_usd,
            'churn_risk_score': churn_score
        }
    }


# -------------------------------------------------------------------------------------
# RECOMMENDATION 2: PAYMENT FAILURE INTERVENTION
# -------------------------------------------------------------------------------------

def recommend_payment_failure_intervention(
    customer_data: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Generate recommendation for payment failure intervention.
    """
    consecutive_failures = customer_data.get('consecutive_payment_failures', 0)
    
    if consecutive_failures < 2:
        return None
    
    customer_id = customer_data['customer_id']
    mrr_usd = customer_data.get('mrr_usd', 0)
    
    rule = config['recommendation_rules']['payment_failure']
    action_config = rule['actions']['update_payment_method']
    
    # Calculate impact (80% recovery probability)
    expected_impact = eval(action_config['impact_calculation'], {'mrr_usd': mrr_usd})
    
    steps = action_config['suggested_steps'].copy()
    
    # Add specific steps based on failure code
    failure_code = customer_data.get('most_common_failure_code')
    if failure_code == 'card_declined':
        steps.insert(1, 'Card declined - likely insufficient funds')
        steps.append('Offer payment plan if appropriate')
    elif failure_code == 'expired_card':
        steps.insert(1, 'Card expired - request updated card')
    
    return {
        'recommendation_id': f'rec_payment_{customer_id}_{date.today().isoformat()}',
        'action': 'update_payment_method',
        'priority': action_config['priority'],
        'response_time_hours': action_config['response_time_hours'],
        'category': 'payment_recovery',
        'suggested_steps': steps,
        'expected_impact': {
            'revenue_usd': expected_impact,
            'timeframe': 'annual',
            'probability': 0.8,
            'description': f"Recover ${expected_impact:,.0f} in annual revenue"
        },
        'urgency_reason': f"{consecutive_failures} consecutive failures",
        'customer_context': {
            'customer_id': customer_id,
            'mrr_usd': mrr_usd,
            'consecutive_failures': consecutive_failures,
            'failure_code': failure_code
        }
    }


# -------------------------------------------------------------------------------------
# RECOMMENDATION 3: CARD EXPIRY PROACTIVE UPDATE
# -------------------------------------------------------------------------------------

def recommend_card_expiry_update(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate recommendation for proactive card update.
    """
    days_until_expiry = customer_data.get('days_until_card_expiry')
    
    if days_until_expiry is None or days_until_expiry > 30 or days_until_expiry <= 0:
        return None
    
    customer_id = customer_data['customer_id']
    mrr_usd = customer_data.get('mrr_usd', 0)
    
    rule = config['recommendation_rules']['card_expiry_soon']
    action_config = rule['actions']['proactive_card_update']
    
    # 95% retention with proactive update
    expected_impact = eval(action_config['impact_calculation'], {'mrr_usd': mrr_usd})
    
    return {
        'recommendation_id': f'rec_card_expiry_{customer_id}_{date.today().isoformat()}',
        'action': 'proactive_card_update',
        'priority': action_config['priority'],
        'response_time_hours': action_config['response_time_hours'],
        'category': 'preventive_retention',
        'suggested_steps': action_config['suggested_steps'],
        'expected_impact': {
            'revenue_usd': expected_impact,
            'timeframe': 'annual',
            'probability': 0.95,
            'description': f"Prevent ${expected_impact:,.0f} churn from expired card"
        },
        'urgency_reason': f"Card expires in {days_until_expiry} days",
        'customer_context': {
            'customer_id': customer_id,
            'mrr_usd': mrr_usd,
            'days_until_expiry': days_until_expiry
        }
    }


# -------------------------------------------------------------------------------------
# RECOMMENDATION 4: SILENT CHURN WIN-BACK
# -------------------------------------------------------------------------------------

def recommend_silent_churn_winback(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate recommendation for silent churn win-back.
    """
    if not customer_data.get('is_silent_churn'):
        return None
    
    days_remaining = customer_data.get('silent_churn_days_remaining', 0)
    
    if days_remaining > 14:  # Only urgent window
        return None
    
    customer_id = customer_data['customer_id']
    mrr_usd = customer_data.get('mrr_usd', 0)
    
    rule = config['recommendation_rules']['silent_churn']
    action_config = rule['actions']['win_back_campaign']
    
    # 30% win-back rate
    expected_impact = eval(action_config['impact_calculation'], {'mrr_usd': mrr_usd})
    
    return {
        'recommendation_id': f'rec_winback_{customer_id}_{date.today().isoformat()}',
        'action': 'win_back_campaign',
        'priority': action_config['priority'],
        'response_time_hours': action_config['response_time_hours'],
        'category': 'win_back',
        'suggested_steps': action_config['suggested_steps'],
        'expected_impact': {
            'revenue_usd': expected_impact,
            'timeframe': 'annual',
            'probability': 0.3,
            'description': f"Potential to save ${expected_impact:,.0f} annually (30% win-back rate)"
        },
        'urgency_reason': f"{days_remaining} days until subscription ends",
        'customer_context': {
            'customer_id': customer_id,
            'mrr_usd': mrr_usd,
            'days_remaining': days_remaining
        }
    }


# -------------------------------------------------------------------------------------
# RECOMMENDATION 5: TRIAL CONVERSION ASSISTANCE
# -------------------------------------------------------------------------------------

def recommend_trial_conversion_assist(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate recommendation for trial conversion assistance.
    """
    if not customer_data.get('is_in_trial'):
        return None
    
    risk_score = customer_data.get('trial_conversion_risk_score', 0)
    days_until_end = customer_data.get('days_until_trial_end', 999)
    
    if risk_score < 50 or days_until_end > 3:
        return None
    
    customer_id = customer_data['customer_id']
    estimated_mrr = 99.0  # Estimate if not available
    
    rule = config['recommendation_rules']['trial_conversion_risk']
    action_config = rule['actions']['conversion_assist']
    
    # 60% conversion with assistance
    expected_impact = eval(action_config['impact_calculation'], {'estimated_mrr': estimated_mrr})
    
    return {
        'recommendation_id': f'rec_trial_{customer_id}_{date.today().isoformat()}',
        'action': 'conversion_assist',
        'priority': action_config['priority'],
        'response_time_hours': action_config['response_time_hours'],
        'category': 'conversion',
        'suggested_steps': action_config['suggested_steps'],
        'expected_impact': {
            'revenue_usd': expected_impact,
            'timeframe': 'annual',
            'probability': 0.6,
            'description': f"Increase conversion probability by 60% (${expected_impact:,.0f} potential annual revenue)"
        },
        'urgency_reason': f"Trial ends in {days_until_end} days, {risk_score:.0f}% risk",
        'customer_context': {
            'customer_id': customer_id,
            'risk_score': risk_score,
            'days_until_end': days_until_end,
            'has_payment_method': customer_data.get('has_card_on_file', False)
        }
    }


# -------------------------------------------------------------------------------------
# RECOMMENDATION 6: UPSELL CONVERSATION
# -------------------------------------------------------------------------------------

def recommend_upsell_conversation(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate recommendation for upsell opportunity.
    """
    health_score = customer_data.get('revenue_health_score', 0)
    tenure_days = customer_data.get('subscription_tenure_days', 0)
    
    if health_score < 80 or tenure_days < 180:
        return None
    
    customer_id = customer_data['customer_id']
    current_mrr = customer_data.get('current_mrr_usd', 0)
    
    rule = config['recommendation_rules']['upsell_opportunity']
    action_config = rule['actions']['expansion_conversation']
    
    # 30% upsell potential
    expected_impact = eval(action_config['impact_calculation'], {'current_mrr_usd': current_mrr})
    
    return {
        'recommendation_id': f'rec_upsell_{customer_id}_{date.today().isoformat()}',
        'action': 'expansion_conversation',
        'priority': action_config['priority'],
        'response_time_hours': action_config['response_time_hours'],
        'category': 'expansion',
        'suggested_steps': action_config['suggested_steps'],
        'expected_impact': {
            'revenue_usd': expected_impact,
            'timeframe': 'annual',
            'probability': 0.3,
            'description': f"Potential ${expected_impact:,.0f} in additional annual revenue"
        },
        'urgency_reason': f"Healthy customer (score: {health_score:.0f}/100) ready for growth discussion",
        'customer_context': {
            'customer_id': customer_id,
            'current_mrr_usd': current_mrr,
            'health_score': health_score,
            'tenure_months': tenure_days // 30
        }
    }


# -------------------------------------------------------------------------------------
# RECOMMENDATION AGGREGATOR
# -------------------------------------------------------------------------------------

def generate_all_recommendations(
    customer_data: Dict,
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Generate all applicable recommendations for a customer.
    
    Returns:
        List of recommendation dictionaries, sorted by priority
    """
    recommendations = []
    
    # Check each recommendation type
    recommenders = [
        recommend_high_value_churn_intervention,
        recommend_payment_failure_intervention,
        recommend_card_expiry_update,
        recommend_silent_churn_winback,
        recommend_trial_conversion_assist,
        recommend_upsell_conversation
    ]
    
    for recommender in recommenders:
        try:
            # Check if triggers are met
            rec = recommender(customer_data, config)
            if rec:
                recommendations.append(rec)
                
        except Exception as e:
            logger.warning(f"Failed to generate recommendation: {recommender.__name__} - {str(e)}")
    
    # Sort by priority (lower number = higher priority)
    recommendations.sort(key=lambda x: x['priority'])
    
    return recommendations


# -------------------------------------------------------------------------------------
# IMPACT CALCULATOR
# -------------------------------------------------------------------------------------

def calculate_total_impact(
    recommendations: List[Dict],
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate aggregate impact across all recommendations.
    
    Returns:
        Dict with total expected impact by category
    """
    impact_by_category = {
        'retention': 0.0,
        'payment_recovery': 0.0,
        'preventive_retention': 0.0,
        'win_back': 0.0,
        'conversion': 0.0,
        'expansion': 0.0
    }
    
    total_revenue_at_risk = 0.0
    total_revenue_opportunity = 0.0
    
    for rec in recommendations:
        category = rec['category']
        impact = rec['expected_impact']['revenue_usd']
        probability = rec['expected_impact']['probability']
        
        # Probability-weighted impact
        weighted_impact = impact * probability
        
        impact_by_category[category] += weighted_impact
        
        if category in ['retention', 'payment_recovery', 'preventive_retention', 'win_back']:
            total_revenue_at_risk += impact
        else:
            total_revenue_opportunity += impact
    
    return {
        'total_revenue_at_risk_usd': round(total_revenue_at_risk, 2),
        'total_revenue_opportunity_usd': round(total_revenue_opportunity, 2),
        'probability_weighted_impact_usd': round(sum(impact_by_category.values()), 2),
        'impact_by_category': {k: round(v, 2) for k, v in impact_by_category.items()}
    }