"""
intelligence orchestrator: coordinates all intelligence engines

purpose:
    main entry point for account intelligence system.
    coordinates all engines, assembles comprehensive reports,
    provides cli interface.

exports:
    - generate_account_intelligence: generate intelligence for single account
    - generate_portfolio_intelligence: generate intelligence for all accounts
    - main: cli interface
"""

from typing import List, Dict, Any, Optional
from datetime import date, datetime, timedelta
from decimal import Decimal
from api.database.initialize import logger, execute_query, save_intelligence_to_database

import json


from api.reporting.accounts.base  import (
    AccountContext,
    load_config
)

from api.reporting.accounts.insights import (
    generate_insights_for_account,
    generate_portfolio_overview
)

from api.reporting.accounts.recommendations import (
    generate_recommendations_for_account,
    generate_action_plan
)

from api.reporting.accounts.alerts import (
    generate_alerts,
    detect_anomalies
)

from api.reporting.accounts.predictions import (
    generate_predictions_for_account
)





# =====================================================================================
#  SINGLE ACCOUNT INTELLIGENCE
# =====================================================================================


def generate_account_intelligence(
    account: AccountContext,
    config: Dict[str, Any],
    include_predictions: bool = True
) -> Dict[str, Any]:
    """
    generate comprehensive intelligence for a single account.
    
    coordinates all engines to produce complete intelligence report.
    
    args:
        account: account context with metrics
        config: full configuration dictionary
        include_predictions: whether to include predictive analytics
    
    returns:
        comprehensive intelligence report dictionary
    """
    
    try:
        # generate insights
        insights = generate_insights_for_account(account, config)
        
        # generate recommendations
        recommendations = generate_recommendations_for_account(account, insights, config)
        
        # generate predictions
        predictions = None
        if include_predictions:
            predictions = generate_predictions_for_account(account, config)
        
        # assemble report
        report = {
            'account_id': account.account_id,
            'account_name': account.account_name or account.account_id,
            'calculation_date': account.calculation_date.isoformat() if account.calculation_date else None,
            
            'summary': {
                'account_status': account.account_status,
                'engagement_score': account.engagement_score,
                'health_score': account.account_health_score,
                'composite_score': account.composite_score,
                'insights_count': len(insights),
                'recommendations_count': len(recommendations),
                'highest_severity': insights[0].severity if insights else 'none'
            },
            
            'insights': [_serialize_insight(i) for i in insights],
            'recommendations': [_serialize_recommendation(r) for r in recommendations],
        }
        
        # add predictions if requested
        if predictions:
            report['predictions'] = _serialize_prediction(predictions)
        
        logger.info(f"generated intelligence for account {account.account_id}")
        return report
    
    except Exception as e:
        logger.error(f"intelligence generation failed for account {account.account_id}: {e}")
        return {
            'account_id': account.account_id,
            'error': str(e),
            'insights': [],
            'recommendations': []
        }




# =====================================================================================
#  PORTFOLIO INTELLIGENCE
# =====================================================================================


def generate_portfolio_intelligence(
    all_accounts: List[AccountContext],
    config: Dict[str, Any],
    historical_accounts: Optional[Dict[str, AccountContext]] = None
) -> Dict[str, Any]:
    """
    generate comprehensive intelligence for entire account portfolio.
    
    produces executive summary, entity-level intelligence, alerts, and action plan.
    
    args:
        all_accounts: list of all account contexts
        config: full configuration dictionary
        historical_accounts: optional historical data for trend analysis
    
    returns:
        comprehensive portfolio intelligence report
    """
    
    try:
        logger.info(f"generating portfolio intelligence for {len(all_accounts)} accounts")
        
        # generate entity-level intelligence
        all_insights = []
        all_recommendations = []
        all_predictions = []
        entity_intelligence = []
        
        for account in all_accounts:
            # generate for each account
            insights = generate_insights_for_account(account, config)
            recommendations = generate_recommendations_for_account(account, insights, config)
            predictions = generate_predictions_for_account(account, config)
            
            all_insights.extend(insights)
            all_recommendations.extend(recommendations)
            all_predictions.append(predictions)
            
            # assemble entity report
            entity_report = {
                'account_id': account.account_id,
                'account_name': account.account_name or account.account_id,
                'account_status': account.account_status,
                'engagement_score': account.engagement_score,
                'health_score': account.account_health_score,
                'composite_score': account.composite_score,
                'insights': [_serialize_insight(i) for i in insights],
                'recommendations': [_serialize_recommendation(r) for r in recommendations],
                'predictions': _serialize_prediction(predictions)
            }
            
            entity_intelligence.append(entity_report)
        
        # generate portfolio overview
        portfolio_overview = generate_portfolio_overview(all_insights, all_accounts, config)
        
        # generate alerts
        alerts = generate_alerts(all_accounts, historical_accounts, config)
        
        # detect anomalies
        anomalies = detect_anomalies(all_accounts, historical_accounts, config) if historical_accounts else []
        
        # generate action plan
        action_plan = generate_action_plan(all_recommendations, config)
        
        # assemble final report
        report = {
            'report_metadata': {
                'generated_at': datetime.now().isoformat(),
                'calculation_date': all_accounts[0].calculation_date.isoformat() if all_accounts and all_accounts[0].calculation_date else None,
                'accounts_analyzed': len(all_accounts),
                'insights_generated': len(all_insights),
                'recommendations_generated': len(all_recommendations),
                'alerts_generated': len(alerts)
            },
            
            'portfolio_overview': portfolio_overview,
            
            'critical_alerts': [_serialize_alert(a) for a in alerts],
            
            'anomalies': anomalies,
            
            'action_plan': action_plan,
            
            'entity_intelligence': entity_intelligence,
            
            'predictive_analytics': {
                'high_churn_risk_accounts': [
                    {
                        'account_id': p.account_id,
                        'account_name': p.account_name,
                        'churn_probability': p.churn_probability,
                        'churn_risk_level': p.churn_risk_level
                    }
                    for p in all_predictions
                    if p.churn_risk_level == 'high'
                ],
                'expansion_opportunities': [
                    {
                        'account_id': p.account_id,
                        'account_name': p.account_name,
                        'expansion_probability': p.expansion_probability,
                        'expansion_potential_usd': float(p.expansion_potential_usd)
                    }
                    for p in all_predictions
                    if p.expansion_probability >= 0.7
                ]
            }
        }
        
        logger.info("portfolio intelligence generation complete")
        return report
    
    except Exception as e:
        logger.error(f"portfolio intelligence generation failed: {e}")
        return {
            'error': str(e),
            'report_metadata': {
                'generated_at': datetime.now().isoformat(),
                'accounts_analyzed': len(all_accounts) if all_accounts else 0
            }
        }




# =====================================================================================
#  SERIALIZATION HELPERS
# =====================================================================================


def _serialize_insight(insight) -> Dict[str, Any]:
    """serialize insight object to dictionary."""
    return {
        'insight_id': insight.insight_id,
        'severity': insight.severity,
        'category': insight.category,
        'insight_text': insight.insight_text,
        'consultant_insight': insight.consultant_insight,
        'supporting_data': insight.supporting_data,
        'impact_type': insight.impact_type,
        'impact_value': float(insight.impact_value) if insight.impact_value else None,
        'generated_at': insight.generated_at.isoformat()
    }




def _serialize_recommendation(rec) -> Dict[str, Any]:
    """serialize recommendation object to dictionary."""
    return {
        'recommendation_id': rec.recommendation_id,
        'priority': rec.priority,
        'response_hours': rec.response_hours,
        'category': rec.category,
        'action': rec.action,
        'steps': rec.steps,
        'impact_usd': float(rec.impact_usd),
        'impact_description': rec.impact_description,
        'generated_at': rec.generated_at.isoformat()
    }




def _serialize_alert(alert) -> Dict[str, Any]:
    """serialize alert object to dictionary."""
    return {
        'alert_id': alert.alert_id,
        'alert_text': alert.alert_text,
        'severity': alert.severity,
        'affected_accounts': alert.affected_accounts,
        'escalate_to': alert.escalate_to,
        'notification_channels': alert.notification_channels,
        'generated_at': alert.generated_at.isoformat()
    }




