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

