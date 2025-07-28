"""
=====================================================================================
INSIGHT ENGINE - DEAL-CENTRIC INTELLIGENCE
=====================================================================================
Purpose: Generate actionable insights about deal movement, health, and momentum

Focus: "What's happening with this deal and why does it matter?"
=====================================================================================
"""

from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict

from api.database.initialize import logger
from api.reporting.opportunities.base import ( 
    DealContext, 
    evaluate_triggers, 
    render_template, 
    generate_id
)

# -------------------------------------------------------------------------------------
#  DATA CLASSES
# -------------------------------------------------------------------------------------

@dataclass
class Insight:
    """
    Single insight with metadata
    """
    insight_id: str
    severity: str  # critical, high, medium, low, info
    category: str  # stagnation, regression, velocity, etc.
    
    opportunity_id: str
    opportunity_name: str
    deal_amount: float
    
    insight_text: str  # Natural language insight
    consultant_insight: str  # Why this matters (strategic context)
    
    supporting_data: Dict[str, Any]
    
    generated_at: datetime


# -------------------------------------------------------------------------------------
#  HELPER FUNCTIONS
# -------------------------------------------------------------------------------------

def get_stage_name(stage: int, config: Dict) -> str:
    """
    Get readable stage name
    """
    return config['business_context']['stage_names'].get(stage, f'Stage {stage}')


def calculate_annual_risk(deal_amount: float, config: Dict) -> float:
    """
    Calculate annual revenue at risk
    """

    if config['business_context']['revenue_model'] == 'recurring':
        return deal_amount * config['business_context']['annual_multiplier']
    return deal_amount


# -------------------------------------------------------------------------------------
#  TREND ANALYSIS (SIMPLE)
# -------------------------------------------------------------------------------------

def analyze_deal_trends(
    current_deal: DealContext,
    historical_deal: Optional[DealContext],
    config: Dict
) -> Dict[str, Any]:
    
    """
    Simple week-over-week trend analysis.
    
    Returns:
        Dict with trend info: health_trend, health_change_pct, etc.
    """
    if not historical_deal:
        return {
            'health_trend': 'unknown',
            'health_change_pct': 0,
            'previous_health': current_deal.health_score,
            'win_prob_change': 0
        }
    
    # health score change
    health_change = current_deal.health_score - historical_deal.health_score
    health_change_pct = (health_change / historical_deal.health_score * 100) if historical_deal.health_score > 0 else 0
    
    # classify trend
    if health_change_pct >= 10:
        health_trend = 'improving'

    elif health_change_pct <= -10:
        health_trend = 'declining'

    else:
        health_trend = 'stable'
    
    return {
        'health_trend': health_trend,
        'health_change_pct': round(health_change_pct, 1),
        'previous_health': historical_deal.health_score,
        'health_change': round(health_change, 1)
    }


# -------------------------------------------------------------------------------------
#  INSIGHT GENERATION
# -------------------------------------------------------------------------------------

def generate_insights_for_deal(
    deal: DealContext,
    historical_deal: Optional[DealContext],
    predicted_days: int,  # From predictive engine
    win_probability: float,  # From predictive engine
    config: Dict
) -> List[Insight]:
    """
    Generate ALL applicable insights for a single deal.
    
    Args:
        deal: Current deal context
        historical_deal: Deal context from 7 days ago (for trends)
        predicted_days: Predicted days to close (from ML engine)
        win_probability: Win probability 0-1 (from ML engine)
        config: Configuration
    
    Returns:
        List of Insight objects

    """

    # SKIP CLOSED DEALS
    if deal.current_stage in [0, 6]:
        return [] 


    insights = []
    
    templates = config['insight_engine']['templates']
    
    # analyze trends
    trends = analyze_deal_trends(deal, historical_deal, config)
    
    # build context for template rendering and trigger evaluation
    stage_name = get_stage_name(deal.current_stage, config)
    annual_risk = calculate_annual_risk(deal.deal_amount, config)
    
    # calculate previous stage name (for regression)
    previous_stage_name = 'Unknown'
    if deal.has_regressed and historical_deal:
        previous_stage_name = get_stage_name(historical_deal.current_stage, config)
    
    # days overdue
    days_overdue = abs(deal.days_to_expected_close) if deal.days_to_expected_close and deal.days_to_expected_close < 0 else 0
    
    context = {
        # Identifiers
        'opportunity_id': deal.opportunity_id,
        'opp_name': deal.opportunity_name,
        'account_name': deal.account_name,
        'deal_amount': deal.deal_amount,
        'annual_risk': annual_risk,
        
        # Health & velocity
        'health_score': deal.health_score,
        'stage_velocity_score': deal.stage_velocity_score,
        'risk_level': deal.risk_level,
        
        # Stage info
        'current_stage': deal.current_stage,
        'stage_name': stage_name,
        'stage_days': deal.stage_duration_days,
        'stage_duration_days': deal.stage_duration_days,
        'stage_percentile': deal.stage_duration_percentile or 50,
        'stage_duration_percentile': deal.stage_duration_percentile or 50,
        
        # Timeline
        'days_to_close': deal.days_to_expected_close or 999,
        'days_to_expected_close': deal.days_to_expected_close or 999,
        'days_overdue': days_overdue,
        'predicted_days': predicted_days,
        
        # Predictions
        'win_prob': round(win_probability * 100, 0),
        'win_probability': win_probability,
        
        # Flags
        'has_regressed': deal.has_regressed,
        'is_stalled': deal.is_stalled,
        'is_at_risk': deal.is_at_risk,
        
        # Trends
        'health_trend': trends['health_trend'],
        'health_change_pct': trends['health_change_pct'],
        'previous_health': trends['previous_health'],
        
        # Regression context
        'previous_stage_name': previous_stage_name
    }
    
    # Evaluate each template
    for template_name, template_config in templates.items():
        triggers = template_config.get('triggers', [])
        
        # Check if ALL triggers match
        if evaluate_triggers(triggers, context):
            # Generate insight
            insight_text = render_template(template_config['template'], context)
            consultant_insight = template_config.get('consultant_insight', '')
            
            insight = Insight(
                insight_id=generate_id('insight', deal.opportunity_id, template_name),
                severity=template_config['severity'],
                category=template_config['category'],
                
                opportunity_id=deal.opportunity_id,
                opportunity_name=deal.opportunity_name,
                deal_amount=deal.deal_amount,
                
                insight_text=insight_text,
                consultant_insight=consultant_insight,
                
                supporting_data={
                    'health_score': deal.health_score,
                    'stage_velocity_score': deal.stage_velocity_score,
                    'stage_duration_days': deal.stage_duration_days,
                    'win_probability': round(win_probability, 3),
                    'predicted_days_to_close': predicted_days,
                    'health_trend': trends['health_trend']
                },
                
                generated_at=datetime.now(timezone.utc).isoformat()
            )
            
            insights.append(insight)
    
    return insights


def generate_insights_batch(
    deals: List[DealContext],
    historical_deals: Dict[str, DealContext],  # opportunity_id -> DealContext
    predictions: Dict[str, Dict],  # opportunity_id -> {win_prob, predicted_days}
    config: Dict
) -> List[Insight]:
    """
    Generate insights for multiple deals.
    
    Args:
        deals: List of current deal contexts
        historical_deals: Dict mapping opportunity_id to historical deal context
        predictions: Dict mapping opportunity_id to prediction results
        config: Configuration
    
    Returns:
        List of all insights
    """

    all_insights = []
    
    for deal in deals:
        try:
            # Get historical deal (7 days ago)
            historical = historical_deals.get(deal.opportunity_id)
            
            # Get predictions
            pred = predictions.get(deal.opportunity_id, {})
            predicted_days = pred.get('predicted_days', 90)
            win_prob = pred.get('win_probability', 0.5)
            
            # Generate insights
            insights = generate_insights_for_deal(
                deal,
                historical,
                predicted_days,
                win_prob,
                config
            )
            
            all_insights.extend(insights)
            
        except Exception as e:
            logger.error(f"Error generating insights for {deal.opportunity_id}: {e}")
    
    logger.info(f"Generated {len(all_insights)} insights across {len(deals)} deals")
    
    return all_insights


# -------------------------------------------------------------------------------------
# PORTFOLIO OVERVIEW
# -------------------------------------------------------------------------------------

def generate_portfolio_overview(
    deals: List[DealContext],
    insights: List[Insight],
    config: Dict
) -> Dict[str, Any]:
    """
    Generate high-level portfolio overview.
    
    Returns:
        Dict with portfolio-level metrics and summary
    """
    
    # Basic counts
    total_deals = len(deals)
    active_deals = [d for d in deals if d.current_stage not in [0, 6]]
    
    # Health distribution
    critical_deals = [d for d in deals if d.health_score < 30]
    concerning_deals = [d for d in deals if 30 <= d.health_score < 50]
    healthy_deals = [d for d in deals if d.health_score >= 70]
    
    # At risk
    at_risk_deals = [d for d in deals if d.is_at_risk]
    at_risk_value = sum(d.deal_amount for d in at_risk_deals)
    
    # Stalled
    stalled_deals = [d for d in deals if d.is_stalled]
    
    # Regressed
    regressed_deals = [d for d in deals if d.has_regressed]
    
    # High velocity opportunities
    fast_movers = [d for d in deals if d.stage_velocity_score >= 75 and d.health_score >= 70]
    
    # Closing soon
    closing_soon = [d for d in deals if d.days_to_expected_close and 0 < d.days_to_expected_close <= 30]
    closing_soon_value = sum(d.deal_amount for d in closing_soon)
    
    # Pipeline value
    total_pipeline = sum(d.deal_amount for d in active_deals)
    
    # Average health
    avg_health = sum(d.health_score for d in deals) / len(deals) if deals else 0
    
    # Insight counts by severity
    critical_insights = [i for i in insights if i.severity == 'critical']
    high_insights = [i for i in insights if i.severity == 'high']
    
    # Build natural language summary
    summary_parts = []
    
    if len(critical_insights) > 0:
        summary_parts.append(f"{len(critical_insights)} critical issues requiring immediate attention")
    
    if len(regressed_deals) > 0:
        summary_parts.append(f"{len(regressed_deals)} deals regressed to earlier stages")
    
    if len(at_risk_deals) > 0:
        annual_risk = at_risk_value * config['business_context']['annual_multiplier'] if config['business_context']['revenue_model'] == 'recurring' else at_risk_value
        summary_parts.append(f"${annual_risk:,.0f} in annual revenue at risk across {len(at_risk_deals)} deals")
    
    if len(stalled_deals) > 0:
        summary_parts.append(f"{len(stalled_deals)} deals stalled and need intervention")
    
    if len(fast_movers) > 0:
        summary_parts.append(f"{len(fast_movers)} high-velocity opportunities showing strong momentum")
    
    if len(closing_soon) > 0:
        summary_parts.append(f"${closing_soon_value:,.0f} expected to close in next 30 days")
    
    if avg_health < 60:
        summary_parts.append(f"overall pipeline health below target at {avg_health:.0f}%")
    
    summary_text = '. '.join(s.capitalize() for s in summary_parts) + '.' if summary_parts else f"Pipeline analysis complete for {total_deals} opportunities."
    
    return {
        'summary_text': summary_text,
        'total_deals': total_deals,
        'active_deals': len(active_deals),
        'total_pipeline_value': round(total_pipeline, 2),
        'avg_health_score': round(avg_health, 1),
        
        'critical_count': len(critical_deals),
        'concerning_count': len(concerning_deals),
        'healthy_count': len(healthy_deals),
        
        'at_risk_count': len(at_risk_deals),
        'at_risk_value': round(at_risk_value, 2),
        
        'stalled_count': len(stalled_deals),
        'regressed_count': len(regressed_deals),
        
        'fast_mover_count': len(fast_movers),
        
        'closing_soon_count': len(closing_soon),
        'closing_soon_value': round(closing_soon_value, 2),
        
        'critical_insights': len(critical_insights),
        'high_priority_insights': len(high_insights)
    }


# -------------------------------------------------------------------------------------
# GROUPING & FILTERING
# -------------------------------------------------------------------------------------

def get_insights_by_severity(insights: List[Insight], severity: str) -> List[Insight]:
    """
    Get insights filtered by severity
    """
    return [i for i in insights if i.severity == severity]


def get_insights_by_deal(insights: List[Insight], opportunity_id: str) -> List[Insight]:
    """
    Get all insights for a specific deal
    """
    return [i for i in insights if i.opportunity_id == opportunity_id]


def get_critical_insights(insights: List[Insight]) -> List[Insight]:
    """
    Get critical and high severity insights
    """
    return [i for i in insights if i.severity in ['critical', 'high']]


# -------------------------------------------------------------------------------------
#  EXPORT
# -------------------------------------------------------------------------------------

def insights_to_dict(insights: List[Insight]) -> List[Dict]:
    """
    Convert insights to dictionary format for JSON export
    """
    return [asdict(insight) for insight in insights]