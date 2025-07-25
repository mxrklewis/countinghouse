"""
insight engine: pattern detection and natural language insight generation

purpose:
    detects patterns in account data and generates consultant-level insights
    with natural language explanations and strategic context.

philosophy:
    - insights focus on MOVEMENT, not just metrics
    - every insight includes "why it matters"
    - consultant-level thinking (what would a $500/hr consultant say?)
    - multiple insights per account (comprehensive view)

exports:
    - generate_insights_for_account: generate all applicable insights for single account
    - generate_portfolio_overview: high-level portfolio summary
"""

from typing import List, Dict, Any
from decimal import Decimal

from api.database.initialize import logger

from api.reporting.accounts.base import (
    AccountContext,
    Insight,
    enrich_account_context,
    evaluate_triggers,
    render_template,
    generate_id,
    calculate_impact
)





# =====================================================================================
#  INSIGHT GENERATION
# =====================================================================================


def generate_insights_for_account(
    account: AccountContext,
    config: Dict[str, Any]
) -> List[Insight]:
    """
    generate all applicable insights for a single account.
    
    evaluates all insight templates and returns those whose triggers match.
    enriches account context with derived metrics before evaluation.
    
    args:
        account: account context with metrics
        config: full configuration dictionary
    
    returns:
        list of generated insights (may be empty if no patterns detected)
    """
    
    insights = []
    
    try:
        # enrich account with derived metrics
        account = enrich_account_context(account, config)
        
        # get insight templates
        templates = config['insight_engine']['templates']
        
        # build evaluation context
        context = _build_evaluation_context(account)
        
        # evaluate each template
        for template_name, template_config in templates.items():
            
            # check if triggers match
            if evaluate_triggers(template_config['triggers'], context):
                
                # calculate impact if applicable
                impact_value = None
                if 'impact_formula' in template_config:
                    impact_multipliers = config.get('recommendation_engine', {}).get('impact_multipliers', {})
                    impact_value = calculate_impact(
                        template_config.get('impact_formula', '0'),
                        context,
                        impact_multipliers
                    )
                else:
                    # use annual revenue at risk as default
                    impact_value = account.annual_revenue_at_risk
                
                # render insight text
                insight_text = render_template(template_config['template'], context)
                
                # create insight object
                insight = Insight(
                    insight_id=generate_id('insight', account.account_id, template_name),
                    account_id=account.account_id,
                    account_name=account.account_name or account.account_id,
                    severity=template_config['severity'],
                    category=template_config['category'],
                    insight_text=insight_text,
                    consultant_insight=template_config['consultant_insight'],
                    supporting_data=_extract_supporting_data(account, template_config['category']),
                    impact_type=template_config['impact_type'],
                    impact_value=impact_value
                )
                
                insights.append(insight)
                
                logger.debug(
                    f"generated insight '{template_name}' for account {account.account_id}"
                )
        
        # sort by severity
        severity_order = {'critical': 1, 'high': 2, 'medium': 3, 'low': 4}
        insights.sort(key=lambda i: severity_order.get(i.severity, 5))
        
        logger.info(
            f"generated {len(insights)} insights for account {account.account_id}"
        )
        
        return insights
    
    except Exception as e:
        logger.error(f"insight generation failed for account {account.account_id}: {e}")
        return []




def _build_evaluation_context(account: AccountContext) -> Dict[str, Any]:
    """
    build complete evaluation context from account.
    
    includes all account fields plus derived values for template rendering.
    
    args:
        account: enriched account context
    
    returns:
        dictionary suitable for condition evaluation and template rendering
    """
    
    context = {
        # identifiers
        'account_id': account.account_id,
        'account_name': account.account_name or account.account_id,
        
        # scores
        'engagement_score': account.engagement_score,
        'health_score': account.account_health_score,
        'composite_score': account.composite_score,
        'account_status': account.account_status,
        
        # activity metrics
        'activities_last_7d': account.activities_last_7d,
        'activities_last_30d': account.activities_last_30d,
        'activities_30d_avg': account.activities_30d_avg,
        'days_since_last_activity': account.days_since_last_activity,
        'days_inactive': account.days_inactive,
        'engagement_trend': account.engagement_trend,
        'total_touchpoints': account.total_touchpoints,
        
        # transaction metrics
        'transaction_count_7d': account.transaction_count_7d,
        'transaction_count_30d': account.transaction_count_30d,
        'transaction_count_90d': account.transaction_count_90d,
        'transaction_value_7d': account.transaction_value_7d,
        'transaction_value_30d': account.transaction_value_30d,
        'transaction_value_90d': account.transaction_value_90d,
        'transaction_value_90d_avg': account.transaction_value_90d_avg,
        'avg_transaction_size': account.avg_transaction_size,
        'days_since_last_transaction': account.days_since_last_transaction,
        'days_since_first_transaction': account.days_since_first_transaction,
        'transaction_trend': account.transaction_trend,
        
        # payment metrics
        'payment_success_rate': account.payment_success_rate,
        'payment_pending_rate': account.payment_pending_rate,
        'payment_failed_rate': account.payment_failed_rate,
        'failed_rate_pct': account.failed_rate_pct,
        'pending_rate_pct': account.pending_rate_pct,
        
        # flags
        'is_ghost_risk': account.is_ghost_risk,
        'is_health_risk': account.is_health_risk,
        
        # derived values
        'velocity_drop_pct': account.velocity_drop_pct,
        'velocity_gain_pct': account.velocity_gain_pct,
        'transaction_drop_pct': account.transaction_drop_pct,
        'annual_revenue_at_risk': account.annual_revenue_at_risk,
        'annual_revenue_impact': account.annual_revenue_impact,
        'upsell_potential': account.upsell_potential,
        
        # historical comparison
        'previous_health_score': account.previous_health_score or account.account_health_score,
        'previous_engagement_score': account.previous_engagement_score or account.engagement_score,
    }
    
    return context




def _extract_supporting_data(account: AccountContext, category: str) -> Dict[str, Any]:
    """
    extract relevant supporting data for insight category.
    
    provides drill-down data for specific insight categories.
    
    args:
        account: account context
        category: insight category
    
    returns:
        dictionary of relevant metrics for this category
    """
    
    base_data = {
        'health_score': account.account_health_score,
        'engagement_score': account.engagement_score,
        'account_status': account.account_status,
    }
    
    if category in ['churn_risk', 'engagement_decline']:
        base_data.update({
            'days_since_last_activity': account.days_since_last_activity,
            'activities_last_7d': account.activities_last_7d,
            'activities_last_30d': account.activities_last_30d,
            'engagement_trend': account.engagement_trend,
            'velocity_drop_pct': account.velocity_drop_pct,
        })
    
    elif category in ['payment_risk']:
        base_data.update({
            'payment_success_rate': account.payment_success_rate,
            'payment_failed_rate': account.payment_failed_rate,
            'payment_pending_rate': account.payment_pending_rate,
            'transaction_count_30d': account.transaction_count_30d,
            'transaction_value_30d': float(account.transaction_value_30d),
        })
    
    elif category in ['revenue_decline']:
        base_data.update({
            'transaction_trend': account.transaction_trend,
            'transaction_value_30d': float(account.transaction_value_30d),
            'transaction_value_90d': float(account.transaction_value_90d),
            'transaction_drop_pct': account.transaction_drop_pct,
        })
    
    elif category in ['expansion']:
        base_data.update({
            'activities_last_30d': account.activities_last_30d,
            'engagement_score': account.engagement_score,
            'transaction_value_30d': float(account.transaction_value_30d),
            'velocity_gain_pct': account.velocity_gain_pct,
        })
    
    return base_data




# =====================================================================================
#  PORTFOLIO OVERVIEW
# =====================================================================================


def generate_portfolio_overview(
    all_insights: List[Insight],
    all_accounts: List[AccountContext],
    config: Dict[str, Any]
) -> Dict[str, Any]:
    """
    generate high-level portfolio summary from all insights.
    
    creates executive summary with key metrics, critical issues,
    and total values at risk/opportunity.
    
    args:
        all_insights: all generated insights across portfolio
        all_accounts: all account contexts
        config: full configuration dictionary
    
    returns:
        portfolio summary dictionary
    """
    
    try:
        # aggregate by severity
        critical_insights = [i for i in all_insights if i.severity == 'critical']
        high_insights = [i for i in all_insights if i.severity == 'high']
        medium_insights = [i for i in all_insights if i.severity == 'medium']
        
        # aggregate by category
        churn_risk_insights = [i for i in all_insights if i.category == 'churn_risk']
        payment_risk_insights = [i for i in all_insights if i.category == 'payment_risk']
        expansion_insights = [i for i in all_insights if i.category == 'expansion']
        
        # calculate total values
        total_revenue_at_risk = sum(
            i.impact_value for i in all_insights
            if i.impact_type in ['revenue_loss', 'revenue_retention'] and i.impact_value
        )
        
        total_expansion_potential = sum(
            i.impact_value for i in all_insights
            if i.impact_type == 'revenue_expansion' and i.impact_value
        )
        
        # identify top issues
        top_critical_accounts = [
            {
                'account_id': i.account_id,
                'account_name': i.account_name,
                'insight_text': i.insight_text,
                'severity': i.severity,
                'impact_value': float(i.impact_value) if i.impact_value else 0
            }
            for i in critical_insights[:5]  # top 5
        ]
        
        # generate summary text
        summary_text = _generate_summary_text(
            len(all_accounts),
            len(critical_insights),
            len(high_insights),
            total_revenue_at_risk,
            total_expansion_potential
        )
        
        overview = {
            'summary_text': summary_text,
            'total_accounts_analyzed': len(all_accounts),
            
            'severity_breakdown': {
                'critical': len(critical_insights),
                'high': len(high_insights),
                'medium': len(medium_insights),
                'low': len(all_insights) - len(critical_insights) - len(high_insights) - len(medium_insights)
            },
            
            'category_breakdown': {
                'churn_risk': len(churn_risk_insights),
                'payment_risk': len(payment_risk_insights),
                'expansion_opportunity': len(expansion_insights),
            },
            
            'financial_summary': {
                'total_revenue_at_risk': float(total_revenue_at_risk),
                'total_expansion_potential': float(total_expansion_potential),
                'net_opportunity': float(total_expansion_potential - total_revenue_at_risk)
            },
            
            'top_critical_accounts': top_critical_accounts,
            
            'key_actions_needed': _generate_key_actions(critical_insights, high_insights)
        }
        
        logger.info("portfolio overview generated successfully")
        return overview
    
    except Exception as e:
        logger.error(f"portfolio overview generation failed: {e}")
        return {}




def _generate_summary_text(
    total_accounts: int,
    critical_count: int,
    high_count: int,
    revenue_at_risk: Decimal,
    expansion_potential: Decimal
) -> str:
    """
    generate executive summary text.
    
    creates natural language summary of portfolio health.
    """
    
    needs_attention = critical_count + high_count
    
    if critical_count > 0:
        urgency = f"{critical_count} CRITICAL issues require immediate action."
    elif high_count > 0:
        urgency = f"{high_count} high-priority issues need attention within 24 hours."
    else:
        urgency = "No critical issues detected."
    
    financial = f"${revenue_at_risk:,.0f} annual revenue at risk."
    
    if expansion_potential > 0:
        opportunity = f"${expansion_potential:,.0f} expansion opportunity identified."
    else:
        opportunity = ""
    
    summary = f"Portfolio Analysis: {total_accounts} accounts analyzed. {urgency} {financial} {opportunity}".strip()
    
    return summary




def _generate_key_actions(
    critical_insights: List[Insight],
    high_insights: List[Insight]
) -> List[str]:
    """
    generate list of key actions needed.
    
    extracts actionable items from critical and high severity insights.
    """
    
    actions = []
    
    # critical actions
    if critical_insights:
        churn_accounts = [i.account_name for i in critical_insights if i.category == 'churn_risk']
        if churn_accounts:
            actions.append(
                f"URGENT: Executive intervention needed for {len(churn_accounts)} accounts at immediate churn risk"
            )
        
        payment_accounts = [i.account_name for i in critical_insights if i.category == 'payment_risk']
        if payment_accounts:
            actions.append(
                f"URGENT: Resolve payment issues for {len(payment_accounts)} accounts within 4 hours"
            )
    
    # high priority actions
    if high_insights:
        declining_accounts = [i.account_name for i in high_insights if i.category == 'engagement_decline']
        if declining_accounts:
            actions.append(
                f"Call {len(declining_accounts)} accounts with declining engagement within 24 hours"
            )
        
        expansion_accounts = [i.account_name for i in high_insights if i.category == 'expansion']
        if expansion_accounts:
            actions.append(
                f"Schedule expansion calls with {len(expansion_accounts)} high-potential accounts"
            )
    
    if not actions:
        actions.append("Continue monitoring. No immediate actions required.")
    
    return actions