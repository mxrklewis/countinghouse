"""
=====================================================================================
INSIGHT ENGINE
=====================================================================================
Purpose: Generate human-readable insights from revenue data

Transforms data patterns into actionable intelligence with natural language.
=====================================================================================
"""

from datetime import date
from typing import Dict, List, Any, Optional

from api.database.initialize import logger


# -------------------------------------------------------------------------------------
# INSIGHT 1: HIGH CHURN RISK
# -------------------------------------------------------------------------------------

def generate_churn_risk_insight(
    customer_data: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Generate insight for high churn risk customer.
    
    Returns:
        Dict with:
        - insight_id (str)
        - severity (str)
        - category (str)
        - insight_text (str) - Human-readable
        - supporting_data (dict) - Structured metrics
    """

    customer_id = customer_data['customer_id']
    mrr_usd = customer_data['mrr_usd']
    churn_score = customer_data['churn_risk_score']
    

    # determine primary churn reason
    reasons = []

    if customer_data.get('consecutive_payment_failures', 0) >= 2:
        reasons.append(f"{customer_data['consecutive_payment_failures']} consecutive payment failures")
    
    if customer_data.get('has_cancellation_pending'):
        reasons.append("pending cancellation")
    
    if customer_data.get('card_expired'):
        reasons.append("expired payment card")
    
    if customer_data.get('overdue_invoice_count', 0) > 0:
        reasons.append(f"{customer_data['overdue_invoice_count']} overdue invoices")  


    primary_reason = reasons[0] if reasons else "multiple risk factors"
    annual_revenue = mrr_usd * 12
    

    # generate natural language insight
    template = config['insight_templates']['high_churn_risk']['template']

    insight_text = template.format(
        customer_name=customer_data.get('customer_name', f'Customer {customer_id[:8]}'),
        mrr_usd=mrr_usd,
        churn_score=churn_score,
        primary_reason=primary_reason,
        annual_revenue=annual_revenue
    )
    
    return {
        'insight_id': f'churn_risk_{customer_id}_{date.today().isoformat()}',
        'severity': 'critical' if churn_score >= 80 else 'high',
        'category': 'churn_risk',
        'insight_text': insight_text,
        'supporting_data': {
            'customer_id': customer_id,
            'mrr_usd': mrr_usd,
            'churn_risk_score': churn_score,
            'annual_revenue_at_risk': annual_revenue,
            'risk_factors': reasons
        }
    }





# -------------------------------------------------------------------------------------
#  INSIGHT 2: PAYMENT PATTERN DEGRADATION
# -------------------------------------------------------------------------------------

def generate_payment_degradation_insight(
    current_data: Dict,
    historical_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    
    """
    Detect degrading payment patterns.
    
    Returns insight if payment success rate dropped significantly.
    """

    current_rate = current_data.get('payment_success_rate_30d', 1.0) * 100
    previous_rate = historical_data.get('payment_success_rate_30d', 1.0) * 100
    

    # only generate if drop is significant
    drop_pct = previous_rate - current_rate
    
    if drop_pct < 10:  # Less than 10 percentage point drop
        return None
    
    failed_count = current_data.get('total_failures_30d', 0)
    
    template = config['insight_templates']['payment_pattern_degrading']['template']
    insight_text = template.format(
        previous_rate=previous_rate,
        current_rate=current_rate,
        days=30,
        failed_count=failed_count
    )
    
    return {
        'insight_id': f'payment_degradation_{current_data["customer_id"]}_{date.today().isoformat()}',
        'severity': 'high',
        'category': 'payment_health',
        'insight_text': insight_text,
        'supporting_data': {
            'current_success_rate': current_rate,
            'previous_success_rate': previous_rate,
            'rate_change_pct': -drop_pct,
            'failed_count_30d': failed_count
        }
    }





# -------------------------------------------------------------------------------------
#  INSIGHT 3: SILENT CHURN OPPORTUNITY
# -------------------------------------------------------------------------------------

def generate_silent_churn_insight(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate insight for silent churn (canceled but not ended).
    """

    if not customer_data.get('is_silent_churn'):
        return None
    
    days_remaining = customer_data.get('silent_churn_days_remaining', 0)
    mrr_usd = customer_data.get('mrr_usd', 0)
    
    template = config['insight_templates']['silent_churn_window']['template']
    insight_text = template.format(
        customer_name=customer_data.get('customer_name', f'Customer {customer_data["customer_id"][:8]}'),
        days_remaining=days_remaining,
        mrr_usd=mrr_usd
    )
    
    return {
        'insight_id': f'silent_churn_{customer_data["customer_id"]}_{date.today().isoformat()}',
        'severity': 'high' if days_remaining <= 7 else 'medium',
        'category': 'silent_churn',
        'insight_text': insight_text,
        'supporting_data': {
            'customer_id': customer_data['customer_id'],
            'mrr_usd': mrr_usd,
            'days_remaining': days_remaining,
            'annual_revenue_at_risk': mrr_usd * 12
        }
    }




# -------------------------------------------------------------------------------------
# INSIGHT 4: TRIAL CONVERSION URGENCY
# -------------------------------------------------------------------------------------

def generate_trial_conversion_insight(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate insight for trial conversion risk.
    """

    if not customer_data.get('is_in_trial'):
        return None
    
    risk_score = customer_data.get('trial_conversion_risk_score', 0)
    if risk_score < 50:  # Only alert on medium+ risk
        return None
    
    days_until_end = customer_data.get('days_until_trial_end', 0)
    
    template = config['insight_templates']['trial_conversion_urgency']['template']
    insight_text = template.format(
        days_until_end=days_until_end,
        risk_score=risk_score
    )
    
    return {
        'insight_id': f'trial_conversion_{customer_data["customer_id"]}_{date.today().isoformat()}',
        'severity': 'medium',
        'category': 'trial_conversion',
        'insight_text': insight_text,
        'supporting_data': {
            'customer_id': customer_data['customer_id'],
            'risk_score': risk_score,
            'days_until_end': days_until_end,
            'has_payment_method': customer_data.get('has_card_on_file', False)
        }
    }



# -------------------------------------------------------------------------------------
# INSIGHT 5: UPSELL OPPORTUNITY
# -------------------------------------------------------------------------------------

def generate_upsell_insight(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate insight for upsell opportunity.
    """
    # Criteria: high health score, long tenure, active subscription
    health_score = customer_data.get('revenue_health_score', 0)
    tenure_days = customer_data.get('subscription_tenure_days', 0)
    has_active = customer_data.get('has_active_subscription', False)
    
    if not (health_score >= 80 and tenure_days >= 180 and has_active):
        return None
    
    current_mrr = customer_data.get('current_mrr_usd', 0)
    upsell_potential = current_mrr * 0.3  # 30% upsell estimate
    tenure_months = tenure_days // 30
    
    template = config['insight_templates']['upsell_ready']['template']
    insight_text = template.format(
        customer_name=customer_data.get('customer_name', f'Customer {customer_data["customer_id"][:8]}'),
        health_score=health_score,
        tenure_months=tenure_months,
        upsell_potential=upsell_potential
    )
    
    return {
        'insight_id': f'upsell_{customer_data["customer_id"]}_{date.today().isoformat()}',
        'severity': 'low',
        'category': 'growth_opportunity',
        'insight_text': insight_text,
        'supporting_data': {
            'customer_id': customer_data['customer_id'],
            'current_mrr_usd': current_mrr,
            'health_score': health_score,
            'tenure_months': tenure_months,
            'estimated_upsell_monthly': upsell_potential,
            'estimated_upsell_annual': upsell_potential * 12
        }
    }



# -------------------------------------------------------------------------------------
#  INSIGHT 6: CARD EXPIRY WARNING
# -------------------------------------------------------------------------------------

def generate_card_expiry_insight(
    customer_data: Dict,
    config: Dict
) -> Optional[Dict[str, Any]]:
    """
    Generate insight for upcoming card expiry.
    """

    days_until_expiry = customer_data.get('days_until_card_expiry')
    
    if days_until_expiry is None or days_until_expiry > 30 or days_until_expiry < 0:
        return None
    

    mrr_usd = customer_data.get('mrr_usd', 0)
    
    template = config['insight_templates']['card_expiry_warning']['template']
    
    insight_text = template.format(
        days_until_expiry=days_until_expiry,
        customer_name=customer_data.get('customer_name', f'Customer {customer_data["customer_id"][:8]}'),
        mrr_usd=mrr_usd
    )
    

    return {
        'insight_id': f'card_expiry_{customer_data["customer_id"]}_{date.today().isoformat()}',
        'severity': 'medium',
        'category': 'payment_health',
        'insight_text': insight_text,
        'supporting_data': {
            'customer_id': customer_data['customer_id'],
            'days_until_expiry': days_until_expiry,
            'mrr_usd': mrr_usd,
            'annual_revenue_at_risk': mrr_usd * 12
        }
    }



# -------------------------------------------------------------------------------------
# INSIGHT AGGREGATOR
# -------------------------------------------------------------------------------------

def generate_all_insights(
    customer_data: Dict,
    historical_data: Optional[Dict],
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Generate all applicable insights for a customer.
    
    Returns:
        List of insight dictionaries, sorted by severity
    """
    insights = []
    
    # Check each insight type
    insight_generators = [
        generate_churn_risk_insight,
        generate_silent_churn_insight,
        generate_trial_conversion_insight,
        generate_upsell_insight,
        generate_card_expiry_insight
    ]
    
    for generator in insight_generators:
        try:
            if generator == generate_payment_degradation_insight:
                if historical_data:
                    insight = generator(customer_data, historical_data, config)
                else:
                    continue
            else:
                insight = generator(customer_data, config)
            
            if insight:
                insights.append(insight)

        except Exception as e:
            # log but don't fail
            logger.warning(f"Failed to generate insight: {generator.__name__} - {str(e)}")
    
    # sort by severity
    severity_order = {'critical': 0, 'high': 1, 'medium': 2, 'low': 3, 'info': 4}
    insights.sort(key=lambda x: severity_order.get(x['severity'], 99))
    
    return insights





# -------------------------------------------------------------------------------------
# EXECUTIVE SUMMARY GENERATOR
# -------------------------------------------------------------------------------------

def generate_executive_summary(
    company_metrics: Dict,
    critical_alerts: List[Dict],
    config: Dict
) -> str:
    """
    Generate executive summary for daily digest.
    
    Returns:
        Human-readable executive summary string
    """
    summary_parts = []
    
    # MRR Overview
    mrr = company_metrics.get('total_mrr_usd', 0)
    mrr_change_pct = company_metrics.get('mrr_change_7d_pct', 0)
    
    if abs(mrr_change_pct) >= 5:
        direction = "grew" if mrr_change_pct > 0 else "declined"
        summary_parts.append(
            f"MRR {direction} {abs(mrr_change_pct):.1f}% this week to ${mrr:,.0f}."
        )
    else:
        summary_parts.append(f"MRR remained stable at ${mrr:,.0f}.")
    
    # Critical alerts
    critical_count = len([a for a in critical_alerts if a['severity'] == 'critical'])
    high_count = len([a for a in critical_alerts if a['severity'] == 'high'])
    
    if critical_count > 0:
        summary_parts.append(
            f"{critical_count} critical alert{'s' if critical_count != 1 else ''} requiring immediate attention."
        )
    
    if high_count > 0:
        summary_parts.append(
            f"{high_count} high-priority customer{'s' if high_count != 1 else ''} at churn risk."
        )
    
    # Churn summary
    at_risk_revenue = company_metrics.get('at_risk_revenue_usd', 0)
    if at_risk_revenue > 0:
        summary_parts.append(
            f"${at_risk_revenue:,.0f} in monthly revenue at elevated churn risk."
        )
    
    # Growth opportunities
    upsell_count = company_metrics.get('upsell_opportunity_count', 0)
    if upsell_count > 0:
        summary_parts.append(
            f"{upsell_count} healthy customer{'s' if upsell_count != 1 else ''} ready for upsell conversation."
        )
    
    return " ".join(summary_parts)