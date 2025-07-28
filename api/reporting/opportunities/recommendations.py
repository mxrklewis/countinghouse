"""
=====================================================================================
RECOMMENDATION ENGINE - ACTIONABLE STEPS WITH IMPACT
=====================================================================================
Purpose: Generate specific, prioritized actions tied to individual deals

Focus: "What should we DO about this deal RIGHT NOW?"
=====================================================================================
"""

from datetime import date, datetime, timezone
from typing import Dict, List, Any
from dataclasses import dataclass, asdict

from api.database.initialize import logger
from api.reporting.opportunities.base import DealContext, evaluate_triggers, calculate_impact, generate_id


@dataclass
class Recommendation:
    """Single recommendation with action steps"""
    recommendation_id: str
    priority: int  # 1=critical, 2=high, 3=medium
    response_hours: int
    category: str
    
    opportunity_id: str
    opportunity_name: str
    deal_amount: float
    
    action: str  # what to do
    steps: List[str]  # how to do it
    
    impact_usd: float
    impact_description: str
    
    generated_at: datetime


def generate_recommendations_for_deal(
    deal: DealContext,
    predicted_days: int,
    config: Dict
) -> List[Recommendation]:
    """Generate recommendations for single deal"""

    # SKIP CLOSED DEALS
    if deal.current_stage in [0, 6]:
        return []  


    recommendations = []
    
    rules = config['recommendation_engine']['rules']
    
    # build context
    context = {
        'opportunity_id': deal.opportunity_id,
        'deal_amount': deal.deal_amount,
        'health_score': deal.health_score,
        'stage_velocity_score': deal.stage_velocity_score,
        'stage_duration_days': deal.stage_duration_days,
        'days_to_expected_close': deal.days_to_expected_close or 999,
        'predicted_days': predicted_days,
        'has_regressed': deal.has_regressed,
        'is_stalled': deal.is_stalled,
        'current_stage': deal.current_stage
    }
    
    # evaluate rules
    for rule_name, rule_config in rules.items():
        triggers = rule_config.get('triggers', [])
        
        if evaluate_triggers(triggers, context):
            # calculate impact
            impact = calculate_impact(
                rule_config['impact_formula'],
                context,
                config
            )
            
            # render steps with context
            steps = []
            for step_template in rule_config['steps']:
                step = step_template.format(**context)
                steps.append(step)
            
            recommendation = Recommendation(
                recommendation_id=generate_id('rec', deal.opportunity_id, rule_name),
                priority=rule_config['priority'],
                response_hours=rule_config['response_hours'],
                category=rule_config['category'],
                
                opportunity_id=deal.opportunity_id,
                opportunity_name=deal.opportunity_name,
                deal_amount=deal.deal_amount,
                
                action=rule_config['action'],
                steps=steps,
                
                impact_usd=round(impact, 2),
                impact_description=rule_config['impact_description'],
                
                generated_at=datetime.now(timezone.utc).isoformat()
            )
            
            recommendations.append(recommendation)
    
    return recommendations


def generate_recommendations_batch(
    deals: List[DealContext],
    predictions: Dict[str, Dict],
    config: Dict
) -> List[Recommendation]:
    """Generate recommendations for all deals"""

    all_recommendations = []
    
    for deal in deals:
        try:
            pred = predictions.get(deal.opportunity_id, {})
            predicted_days = pred.get('predicted_days', 90)
            
            recs = generate_recommendations_for_deal(deal, predicted_days, config)
            all_recommendations.extend(recs)
        except Exception as e:
            logger.error(f"Error generating recommendations for {deal.opportunity_id}: {e}")
    
    logger.info(f"Generated {len(all_recommendations)} recommendations")
    return all_recommendations


def prioritize_recommendations(recommendations: List[Recommendation]) -> List[Recommendation]:
    """Sort by priority and impact"""
    return sorted(
        recommendations,
        key=lambda r: (r.priority, -r.impact_usd)
    )


def get_immediate_actions(recommendations: List[Recommendation]) -> List[Recommendation]:
    """Get recommendations requiring action within 24 hours"""
    return [r for r in recommendations if r.response_hours <= 24]


def aggregate_impact(recommendations: List[Recommendation]) -> Dict[str, Any]:
    """Calculate total impact"""
    total_impact = sum(r.impact_usd for r in recommendations)
    
    by_category = {}
    for rec in recommendations:
        cat = rec.category
        if cat not in by_category:
            by_category[cat] = {'count': 0, 'total_impact': 0.0}
        by_category[cat]['count'] += 1
        by_category[cat]['total_impact'] += rec.impact_usd
    
    return {
        'total_potential_impact': round(total_impact, 2),
        'recommendation_count': len(recommendations),
        'by_category': by_category
    }


def recommendations_to_dict(recommendations: List[Recommendation]) -> List[Dict]:
    """Convert to dict for JSON export"""
    return [asdict(rec) for rec in recommendations]