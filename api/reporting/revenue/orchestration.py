"""
=====================================================================================
REVENUE INTELLIGENCE ORCHESTRATOR
=====================================================================================
Purpose: Generate comprehensive nested JSON with insights and recommendations

Daily intelligence report with:
- Company-wide metrics
- Critical alerts
- Customer insights
- Actionable recommendations
- Forecasting
=====================================================================================
"""

import json
from decimal import Decimal
from uuid import UUID

from datetime import date, datetime, timedelta
from typing import Dict, List, Any, Optional

from pathlib import Path

from prefect import flow, task, get_run_logger
from api.database.initialize import (
    execute_query, 
    load_config, 
    save_intelligence_to_database,
    serialize_for_json
)

from api.reporting.revenue.insights import (
    generate_all_insights,
    generate_executive_summary
)

from api.reporting.revenue.recommendation import (
    generate_all_recommendations,
    calculate_total_impact,
    recommend_upsell_conversation
)


# -------------------------------------------------------------------------------------
#  DATA AGGREGATION
# -------------------------------------------------------------------------------------

def fetch_company_overview(calculation_date: date) -> Dict[str, Any]:
    """
    Fetch company-wide revenue metrics.
    
    Returns:
        Dict with total MRR, customer count, health distribution, etc.
    """

    try:
        query = """
            SELECT 
                SUM(current_mrr_usd) as total_mrr_usd,
                SUM(current_arr_usd) as total_arr_usd,
                COUNT(DISTINCT customer_id) as total_customers,
                COUNT(DISTINCT CASE WHEN has_active_subscription THEN customer_id END) as active_customers,
                AVG(revenue_health_score) as avg_health_score,
                SUM(CASE WHEN revenue_health_classification = 'healthy' THEN 1 ELSE 0 END) as healthy_count,
                SUM(CASE WHEN revenue_health_classification = 'stable' THEN 1 ELSE 0 END) as stable_count,
                SUM(CASE WHEN revenue_health_classification = 'at_risk' THEN 1 ELSE 0 END) as at_risk_count,
                SUM(CASE WHEN revenue_health_classification = 'critical' THEN 1 ELSE 0 END) as critical_count
            FROM revenue_health_daily
            WHERE calculation_date = :calculation_date

        """
        
        result = execute_query(query, {"calculation_date": calculation_date})
        row = result[0]
        

        # get 7-day historical for comparison
        prev_date = calculation_date - timedelta(days=7)

        prev_query = """
            SELECT 
                SUM(current_mrr_usd) 
            FROM revenue_health_daily 
            WHERE calculation_date = :prev_date
        """
        prev_result = execute_query(prev_query, {"prev_date": prev_date})
        prev_mrr = prev_result[0][0] if prev_result and prev_result[0][0] else row[0]
        

        # calculate change
        mrr_change_pct = ((row[0] - prev_mrr) / prev_mrr * 100) if prev_mrr > 0 else 0
        
        return {
            'total_mrr_usd': float(row[0]) if row[0] else 0.0,
            'total_arr_usd': float(row[1]) if row[1] else 0.0,
            'total_customers': int(row[2]) if row[2] else 0,
            'active_customers': int(row[3]) if row[3] else 0,
            'avg_health_score': float(row[4]) if row[4] else 0.0,
            'health_distribution': {
                'healthy': int(row[5]) if row[5] else 0,
                'stable': int(row[6]) if row[6] else 0,
                'at_risk': int(row[7]) if row[7] else 0,
                'critical': int(row[8]) if row[8] else 0
            },
            'mrr_change_7d_pct': round(mrr_change_pct, 2),
            'previous_mrr_usd': prev_mrr
        }

    except Exception as e:
        return None




def fetch_critical_customers(calculation_date: date, limit: int = 50) -> List[Dict]:
    """
    Fetch customers requiring immediate attention.
    
    Returns list of customer records with all health metrics.
    """
    query = """
        SELECT 
            rhd.customer_id,
            rhd.current_mrr_usd,
            rhd.revenue_health_score,
            rhd.revenue_health_classification,
            crd.churn_risk_score,
            crd.churn_risk_classification,
            crd.consecutive_payment_failures,
            crd.has_cancellation_pending,
            crd.days_until_cancellation,
            crd.is_silent_churn,
            crd.silent_churn_days_remaining,
            crd.card_expired,
            crd.days_until_card_expiry,
            crd.is_in_trial,
            crd.trial_conversion_risk_score,
            crd.days_until_trial_end,
            crd.is_high_value_customer,
            crd.overdue_invoice_count,
            rhd.subscription_tenure_days,
            rhd.has_active_subscription,
            phd.payment_health_score,
            phd.most_common_failure_code
        FROM revenue_health_daily rhd
        JOIN churn_risk_daily crd USING (customer_id, calculation_date)
        JOIN payment_health_daily phd USING (customer_id, calculation_date)
        WHERE rhd.calculation_date = :calculation_date
          AND (
              crd.churn_risk_classification IN ('high', 'critical') OR
              crd.is_silent_churn = true OR
              (crd.is_in_trial AND crd.trial_conversion_risk_score >= 50)
          )
        ORDER BY 
            CASE 
                WHEN crd.is_high_value_customer THEN 0
                ELSE 1
            END,
            crd.churn_risk_score DESC
        LIMIT :limit
    """
    
    result = execute_query(query, {
        "calculation_date": calculation_date,
        "limit": limit
    })
    
    customers = []
    for row in result:
        customers.append({
            'customer_id': str(row[0]),
            'customer_name': f'Customer {str(row[0])[:8]}',  # TODO: Join with customer table
            'mrr_usd': float(row[1]) if row[1] else 0.0,
            'revenue_health_score': float(row[2]) if row[2] else 0.0,
            'revenue_health_classification': str(row[3]),
            'churn_risk_score': float(row[4]) if row[4] else 0.0,
            'churn_risk_classification': str(row[5]),
            'consecutive_payment_failures': int(row[6]) if row[6] else 0,
            'has_cancellation_pending': bool(row[7]),
            'days_until_cancellation': int(row[8]) if row[8] else None,
            'is_silent_churn': bool(row[9]),
            'silent_churn_days_remaining': int(row[10]) if row[10] else None,
            'card_expired': bool(row[11]),
            'days_until_card_expiry': int(row[12]) if row[12] else None,
            'is_in_trial': bool(row[13]),
            'trial_conversion_risk_score': float(row[14]) if row[14] else None,
            'days_until_trial_end': int(row[15]) if row[15] else None,
            'is_high_value_customer': bool(row[16]),
            'overdue_invoice_count': int(row[17]) if row[17] else 0,
            'subscription_tenure_days': int(row[18]) if row[18] else 0,
            'has_active_subscription': bool(row[19]),
            'payment_health_score': float(row[20]) if row[20] else 0.0,
            'most_common_failure_code': str(row[21]) if row[21] else None,
            'has_card_on_file': not bool(row[11])  # Not expired = has card
        })
    
    return customers






def fetch_growth_opportunities(calculation_date: date, limit: int = 20) -> List[Dict]:
    """
    Fetch customers ready for upsell/expansion.
    """
    query = """
        SELECT 
            rhd.customer_id,
            rhd.current_mrr_usd,
            rhd.revenue_health_score,
            rhd.subscription_tenure_days,
            rhd.transaction_count_30d,
            phd.payment_health_score,
            phd.payment_success_rate_lifetime
        FROM revenue_health_daily rhd
        JOIN payment_health_daily phd USING (customer_id, calculation_date)
        WHERE rhd.calculation_date = :calculation_date
          AND rhd.revenue_health_score >= 80
          AND rhd.subscription_tenure_days >= 180
          AND rhd.has_active_subscription = true
          AND phd.payment_health_score >= 85
        ORDER BY rhd.current_mrr_usd ASC  -- Start with lower tiers
        LIMIT :limit
    """
    
    result = execute_query(query, {
        "calculation_date": calculation_date,
        "limit": limit
    })
    
    opportunities = []
    for row in result:
        opportunities.append({
            'customer_id': str(row[0]),
            'customer_name': f'Customer {str(row[0])[:8]}',
            'current_mrr_usd': float(row[1]) if row[1] else 0.0,
            'revenue_health_score': float(row[2]) if row[2] else 0.0,
            'subscription_tenure_days': int(row[3]) if row[3] else 0,
            'transaction_count_30d': int(row[4]) if row[4] else 0,
            'payment_health_score': float(row[5]) if row[5] else 0.0,
            'payment_success_rate_lifetime': float(row[6]) if row[6] else 0.0
        })
    
    return opportunities




# -------------------------------------------------------------------------------------
# MAIN INTELLIGENCE GENERATION
# -------------------------------------------------------------------------------------

@task(name="generate_revenue_intelligence")
def get_revenue_intelligence(
    calculation_date: date,
    intelligence_config: Dict
) -> Dict[str, Any]:
    """
    Generate complete revenue intelligence report.
    
    Returns comprehensive nested JSON with all insights and recommendations.
    """
    logger = get_run_logger()
    
    logger.info(f"🧠 Generating revenue intelligence for {calculation_date}")
    
    # -------------------------------------------------------------------------
    # PHASE 1: FETCH DATA
    # -------------------------------------------------------------------------
    
    company_overview = fetch_company_overview(calculation_date)
    critical_customers = fetch_critical_customers(calculation_date, limit=50)
    growth_opportunities_data = fetch_growth_opportunities(calculation_date, limit=20)


    if not company_overview:
        return {
            'error': 'no records of revenue health data found',
            'calculation_date': calculation_date.isoformat()
        }
    
    logger.info(f"   📊 Found {len(critical_customers)} critical customers, {len(growth_opportunities_data)} growth opportunities")
    
    # -------------------------------------------------------------------------
    # PHASE 2: GENERATE INSIGHTS
    # -------------------------------------------------------------------------
    
    all_insights = []
    for customer in critical_customers:
        insights = generate_all_insights(customer, None, intelligence_config)
        all_insights.extend(insights)
    
    # Group insights by category
    insights_by_category = {
        'churn_risk': [],
        'silent_churn': [],
        'payment_health': [],
        'trial_conversion': [],
        'growth_opportunity': []
    }
    
    for insight in all_insights:
        category = insight['category']
        if category in insights_by_category:
            insights_by_category[category].append(insight)
    
    logger.info(f"   💡 Generated {len(all_insights)} insights")
    
    # -------------------------------------------------------------------------
    # PHASE 3: GENERATE RECOMMENDATIONS
    # -------------------------------------------------------------------------
    
    all_recommendations = []
    for customer in critical_customers:
        recommendations = generate_all_recommendations(customer, intelligence_config)
        all_recommendations.extend(recommendations)
    
    # Add growth opportunity recommendations
    for customer in growth_opportunities_data:
        
        rec = recommend_upsell_conversation(customer, intelligence_config)
        if rec:
            all_recommendations.append(rec)
    
    # Sort by priority
    all_recommendations.sort(key=lambda x: x['priority'])
    
    # Calculate total impact
    impact_summary = calculate_total_impact(all_recommendations, intelligence_config)
    
    logger.info(f"   📋 Generated {len(all_recommendations)} recommendations")
    
    # -------------------------------------------------------------------------
    # PHASE 4: CREATE CRITICAL ALERTS
    # -------------------------------------------------------------------------
    
    critical_alerts = []
    for customer in critical_customers[:10]:  # Top 10 most critical
        # Find matching recommendation
        rec = next(
            (r for r in all_recommendations if r['customer_context']['customer_id'] == customer['customer_id']),
            None
        )
        
        # Find matching insight
        insight = next(
            (i for i in all_insights if i['supporting_data']['customer_id'] == customer['customer_id']),
            None
        )
        
        if rec:
            critical_alerts.append({
                'alert_id': f'alert_{customer["customer_id"]}_{calculation_date.isoformat()}',
                'severity': 'critical' if customer['churn_risk_score'] >= 80 else 'high',
                'category': rec['category'],
                'customer_id': customer['customer_id'],
                'customer_name': customer['customer_name'],
                'mrr_usd': customer['mrr_usd'],
                'insight': insight['insight_text'] if insight else f"Customer at {customer['churn_risk_score']:.0f}% churn risk",
                'recommendation': rec
            })
    
    # -------------------------------------------------------------------------
    # PHASE 5: GENERATE EXECUTIVE SUMMARY
    # -------------------------------------------------------------------------
    
    # Add at-risk revenue to company metrics
    company_overview['at_risk_revenue_usd'] = sum(
        c['mrr_usd'] for c in critical_customers 
        if c['churn_risk_classification'] in ['high', 'critical']
    )
    company_overview['upsell_opportunity_count'] = len(growth_opportunities_data)
    
    executive_summary_text = generate_executive_summary(
        company_overview,
        critical_alerts,
        intelligence_config
    )
    
    # -------------------------------------------------------------------------
    # PHASE 6: ASSEMBLE COMPLETE REPORT
    # -------------------------------------------------------------------------
    
    intelligence_report = {
        'report_metadata': {
            'calculation_date': calculation_date.isoformat(),
            'generated_at': datetime.utcnow().isoformat(),
            'version': '1.0.0'
        },
        
        'executive_summary': {
            'summary_text': executive_summary_text,
            'key_metrics': {
                'total_mrr_usd': company_overview['total_mrr_usd'],
                'mrr_change_7d_pct': company_overview['mrr_change_7d_pct'],
                'total_customers': company_overview['total_customers'],
                'active_customers': company_overview['active_customers'],
                'at_risk_revenue_usd': company_overview['at_risk_revenue_usd']
            },
            'health_distribution': company_overview['health_distribution']
        },
        
        'critical_alerts': critical_alerts,
        
        'churn_analysis': {
            'summary': {
                'total_at_risk_customers': len([c for c in critical_customers if c['churn_risk_classification'] in ['high', 'critical']]),
                'high_value_at_risk': len([c for c in critical_customers if c['is_high_value_customer'] and c['churn_risk_classification'] in ['high', 'critical']]),
                'total_at_risk_revenue_usd': company_overview['at_risk_revenue_usd'],
                'silent_churn_count': len([c for c in critical_customers if c['is_silent_churn']])
            },
            'at_risk_customers': [
                {
                    'customer_id': c['customer_id'],
                    'customer_name': c['customer_name'],
                    'mrr_usd': c['mrr_usd'],
                    'churn_risk_score': c['churn_risk_score'],
                    'churn_risk_classification': c['churn_risk_classification'],
                    'is_high_value': c['is_high_value_customer'],
                    'risk_factors': {
                        'payment_failures': c['consecutive_payment_failures'],
                        'has_cancellation': c['has_cancellation_pending'],
                        'card_expired': c['card_expired'],
                        'overdue_invoices': c['overdue_invoice_count']
                    }
                }
                for c in critical_customers[:20]
            ],
            'insights': insights_by_category['churn_risk'],
            'recommendations': [r for r in all_recommendations if r['category'] in ['retention', 'payment_recovery', 'preventive_retention']]
        },
        
        'growth_opportunities': {
            'summary': {
                'upsell_candidates': len(growth_opportunities_data),
                'estimated_expansion_potential_usd': sum(c['current_mrr_usd'] * 0.3 for c in growth_opportunities_data) * 12
            },
            'upsell_candidates': [
                {
                    'customer_id': c['customer_id'],
                    'customer_name': c['customer_name'],
                    'current_mrr_usd': c['current_mrr_usd'],
                    'health_score': c['revenue_health_score'],
                    'tenure_months': c['subscription_tenure_days'] // 30,
                    'payment_health_score': c['payment_health_score'],
                    'estimated_upsell_potential_monthly': c['current_mrr_usd'] * 0.3,
                    'estimated_upsell_potential_annual': c['current_mrr_usd'] * 0.3 * 12
                }
                for c in growth_opportunities_data
            ],
            'insights': insights_by_category['growth_opportunity'],
            'recommendations': [r for r in all_recommendations if r['category'] == 'expansion']
        },
        
        'payment_health': {
            'summary': {
                'card_expiry_alerts': len([c for c in critical_customers if c.get('days_until_card_expiry') and c['days_until_card_expiry'] <= 30]),
                'payment_failure_customers': len([c for c in critical_customers if c['consecutive_payment_failures'] >= 2])
            },
            'insights': insights_by_category['payment_health'],
            'recommendations': [r for r in all_recommendations if r['action'] in ['update_payment_method', 'proactive_card_update']]
        },
        
        'trial_conversion': {
            'summary': {
                'trials_at_risk': len([c for c in critical_customers if c['is_in_trial'] and c.get('trial_conversion_risk_score', 0) >= 50])
            },
            'insights': insights_by_category['trial_conversion'],
            'recommendations': [r for r in all_recommendations if r['category'] == 'conversion']
        },
        
        'impact_summary': impact_summary,
        
        'forecasting': {
            'mrr_forecast_30d': company_overview['total_mrr_usd'] * 1.02,  # Simple 2% growth estimate
            'churn_risk_revenue': company_overview['at_risk_revenue_usd'],
            'expansion_pipeline': sum(c['current_mrr_usd'] * 0.3 for c in growth_opportunities_data),
            'net_forecast': (company_overview['total_mrr_usd'] * 1.02) - (company_overview['at_risk_revenue_usd'] * 0.3) + sum(c['current_mrr_usd'] * 0.3 for c in growth_opportunities_data) * 0.3
        }
    }
    
    logger.info(f"   ✅ Intelligence report generated successfully")
    
    return intelligence_report





# -------------------------------------------------------------------------------------
#  UTILITIES
# -------------------------------------------------------------------------------------

# export to json

@task(name="export_intelligence_json")
def export_intelligence_json(
    intelligence_report: Dict,
    output_path: str = 'output/revenue_intelligence_daily.json'
) -> str:
    """
    Export intelligence report to JSON file.
    """
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, 'w') as f:
        json.dump(intelligence_report, f, indent=2, default=str)
    
    return str(output_file)




# serialize 
# EXPORTED FROM DATABASE.INITIALIZE
    

# -------------------------------------------------------------------------------------
# MAIN FLOW
# -------------------------------------------------------------------------------------

@flow(name="generate_daily_revenue_intelligence")

def generate_revenue_intelligence(
    calculation_date: Optional[date] = None,
    config_path: str = 'api/reporting/revenue/config.yaml',
    save_to_db: bool = True
):
    """
    Main flow: Generate daily revenue intelligence report.
    """
    logger = get_run_logger()
    
    if calculation_date is None:
        calculation_date = date.today() - timedelta(days=1)
    
    logger.info(f"🧠 Starting revenue intelligence generation for {calculation_date}")
    

    # Load config
    intelligence_config = load_config(config_path)
    
    # Generate report
    report = get_revenue_intelligence(calculation_date, intelligence_config)

    if report.get('error'):
        return report 


    #serialize before saving 
    report = serialize_for_json(report)

    # SAVE TO DATABASE
    if save_to_db:
        db_result = save_intelligence_to_database(
            report,
            calculation_date,
            report_type='revenue_intelligence'
        )
        logger.info(f"""Report Successfully saved to Database !
                        Stats: {db_result}""")
    


    # Export to JSON (IF NOT DATABASE)
    if not save_to_db:
        output_path = export_intelligence_json(
            report,
            f'output/revenue_intelligence_{calculation_date.isoformat()}.json'
        )
        
        logger.info(f"📄 Report saved to: {output_path}")
    
    # TODO: Send notifications (email, Slack, webhook)

    return report