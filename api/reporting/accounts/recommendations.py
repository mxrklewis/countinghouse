"""
Recommendation engine: actionable recommendations with impact quantification

purpose:
    generates specific, actionable recommendations with concrete steps,
    response times, and quantified financial impact.

philosophy:
    - every recommendation specifies WHO, WHAT, WHEN, WHY
    - impact quantified in dollars
    - specific steps, not vague advice
    - priority-driven with response time requirements

exports:
    - generate_recommendations_for_account: generate recommendations for single account
    - prioritize_recommendations: sort recommendations by urgency/impact
"""


from typing import List, Dict, Any
from api.database.initialize import logger

from api.reporting.accounts.base import (
    AccountContext,
    Insight,
    Recommendation,
    enrich_account_context,
    evaluate_triggers,
    generate_id,
    calculate_impact
)




# =====================================================================================
#  RECOMMENDATION GENERATION
# =====================================================================================


def generate_recommendations_for_account(
    account: AccountContext,
    insights: List[Insight],
    config: Dict[str, Any]
) -> List[Recommendation]:
    """
    generate actionable recommendations for a single account.
    
    evaluates recommendation rules and generates specific action items
    with quantified impact and concrete steps.
    
    args:
        account: account context with metrics
        insights: generated insights for this account
        config: full configuration dictionary
    
    returns:
        list of prioritized recommendations
    """
    
    recommendations = []
    
    try:
        # enrich account with derived metrics
        account = enrich_account_context(account, config)
        
        # get recommendation rules
        rules = config['recommendation_engine']['rules']
        impact_multipliers = config['recommendation_engine'].get('impact_multipliers', {})
        
        # build evaluation context
        context = _build_recommendation_context(account, insights)
        
        # evaluate each rule
        for rule_name, rule_config in rules.items():
            
            # check if triggers match
            if evaluate_triggers(rule_config['triggers'], context):
                
                # calculate impact
                impact_usd = calculate_impact(
                    rule_config['impact_formula'],
                    context,
                    impact_multipliers
                )
                
                # create recommendation
                recommendation = Recommendation(
                    recommendation_id=generate_id('rec', account.account_id, rule_name),
                    account_id=account.account_id,
                    account_name=account.account_name or account.account_id,
                    priority=rule_config['priority'],
                    response_hours=rule_config['response_hours'],
                    category=rule_config['category'],
                    action=rule_config['action'],
                    steps=rule_config['steps'],
                    impact_usd=impact_usd,
                    impact_description=rule_config['impact_description']
                )
                
                recommendations.append(recommendation)
                
                logger.debug(
                    f"generated recommendation '{rule_name}' for account {account.account_id}"
                )
        
        # sort by priority (lower number = higher priority)
        recommendations.sort(key=lambda r: (r.priority, -float(r.impact_usd)))
        
        # limit to top N recommendations per account
        max_recs = config.get('output', {}).get('entity_intelligence', {}).get('max_recommendations_per_account', 3)
        recommendations = recommendations[:max_recs]
        
        logger.info(
            f"generated {len(recommendations)} recommendations for account {account.account_id}"
        )
        
        return recommendations
    
    except Exception as e:
        logger.error(f"recommendation generation failed for account {account.account_id}: {e}")
        return []




def _build_recommendation_context(
    account: AccountContext,
    insights: List[Insight]
) -> Dict[str, Any]:
    """
    build evaluation context for recommendation rules.
    
    includes account metrics plus insight-derived context.
    
    args:
        account: enriched account context
        insights: generated insights for account
    
    returns:
        dictionary suitable for rule evaluation
    """
    
    # start with account metrics
    context = {
        'account_id': account.account_id,
        'engagement_score': account.engagement_score,
        'health_score': account.account_health_score,
        'account_status': account.account_status,
        'avg_transaction_size': account.avg_transaction_size,
        'transaction_value_30d': account.transaction_value_30d,
        'transaction_value_90d': account.transaction_value_90d,
        'days_since_first_transaction': account.days_since_first_transaction,
        'activities_last_30d': account.activities_last_30d,
        'velocity_drop_pct': account.velocity_drop_pct,
        'transaction_drop_pct': account.transaction_drop_pct,
        'payment_failed_rate': account.payment_failed_rate,
        'payment_pending_rate': account.payment_pending_rate,
        'engagement_trend': account.engagement_trend,
    }
    
    # add insight-derived context
    if insights:
        # get highest severity
        severity_order = {'critical': 1, 'high': 2, 'medium': 3, 'low': 4}
        highest_severity = min(insights, key=lambda i: severity_order.get(i.severity, 5)).severity
        context['severity'] = highest_severity
        
        # get primary category
        categories = [i.category for i in insights]
        if categories:
            # most common category
            context['category'] = max(set(categories), key=categories.count)
        else:
            context['category'] = 'unknown'
    else:
        context['severity'] = 'low'
        context['category'] = 'healthy'
    
    return context




# =====================================================================================
#  RECOMMENDATION PRIORITIZATION
# =====================================================================================


def prioritize_recommendations(
    all_recommendations: List[Recommendation]
) -> List[Recommendation]:
    """
    prioritize recommendations across all accounts.
    
    sorts by:
        1. priority (1=critical, 5=low)
        2. impact (higher $ first)
        3. response time (more urgent first)
    
    args:
        all_recommendations: all recommendations across portfolio
    
    returns:
        sorted list of recommendations
    """
    
    return sorted(
        all_recommendations,
        key=lambda r: (
            r.priority,
            -float(r.impact_usd),
            r.response_hours
        )
    )




def generate_action_plan(
    recommendations: List[Recommendation],
    config: Dict[str, Any]
) -> Dict[str, Any]:
    """
    generate comprehensive action plan from recommendations.
    
    groups recommendations by time urgency and provides execution roadmap.
    
    args:
        recommendations: all recommendations (already prioritized)
        config: full configuration dictionary
    
    returns:
        action plan dictionary
    """
    
    try:
        # group by urgency
        immediate = [r for r in recommendations if r.response_hours <= 4]
        urgent = [r for r in recommendations if 4 < r.response_hours <= 24]
        important = [r for r in recommendations if 24 < r.response_hours <= 72]
        planned = [r for r in recommendations if r.response_hours > 72]
        
        # calculate total impact
        total_impact = sum(float(r.impact_usd) for r in recommendations)
        
        action_plan = {
            'total_recommendations': len(recommendations),
            'total_impact_usd': total_impact,
            
            'by_urgency': {
                'immediate_action_needed': {
                    'count': len(immediate),
                    'response_time': '4 hours',
                    'recommendations': [_serialize_recommendation(r) for r in immediate[:10]]
                },
                'urgent_today': {
                    'count': len(urgent),
                    'response_time': '24 hours',
                    'recommendations': [_serialize_recommendation(r) for r in urgent[:10]]
                },
                'important_this_week': {
                    'count': len(important),
                    'response_time': '72 hours',
                    'recommendations': [_serialize_recommendation(r) for r in important[:10]]
                },
                'planned': {
                    'count': len(planned),
                    'response_time': '1 week+',
                    'recommendations': [_serialize_recommendation(r) for r in planned[:10]]
                }
            },
            
            'by_category': _group_by_category(recommendations),
            
            'execution_summary': _generate_execution_summary(immediate, urgent, important)
        }
        
        logger.info(f"action plan generated with {len(recommendations)} total recommendations")
        return action_plan
    
    except Exception as e:
        logger.error(f"action plan generation failed: {e}")
        return {}




def _serialize_recommendation(rec: Recommendation) -> Dict[str, Any]:
    """serialize recommendation to dictionary."""
    return {
        'recommendation_id': rec.recommendation_id,
        'account_id': rec.account_id,
        'account_name': rec.account_name,
        'priority': rec.priority,
        'action': rec.action,
        'steps': rec.steps,
        'impact_usd': float(rec.impact_usd),
        'response_hours': rec.response_hours
    }




def _group_by_category(recommendations: List[Recommendation]) -> Dict[str, Any]:
    """group recommendations by category with counts and impact."""
    
    categories = {}
    
    for rec in recommendations:
        if rec.category not in categories:
            categories[rec.category] = {
                'count': 0,
                'total_impact': 0.0,
                'accounts': []
            }
        
        categories[rec.category]['count'] += 1
        categories[rec.category]['total_impact'] += float(rec.impact_usd)
        categories[rec.category]['accounts'].append(rec.account_name)
    
    return categories




def _generate_execution_summary(
    immediate: List[Recommendation],
    urgent: List[Recommendation],
    important: List[Recommendation]
) -> str:
    """generate natural language execution summary."""
    
    if immediate:
        summary = f"IMMEDIATE ACTION REQUIRED: {len(immediate)} critical recommendations need response within 4 hours. "
    elif urgent:
        summary = f"URGENT: {len(urgent)} recommendations need response today. "
    elif important:
        summary = f"{len(important)} important actions needed this week. "
    else:
        summary = "No urgent actions. Continue with planned activities. "
    
    total_accounts = len(set(
        r.account_id for r in (immediate + urgent + important)
    ))
    
    summary += f"Total {total_accounts} accounts require attention."
    
    return summary