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




def _serialize_prediction(pred) -> Dict[str, Any]:
    """serialize prediction object to dictionary."""
    return {
        'churn_probability': pred.churn_probability,
        'churn_risk_level': pred.churn_risk_level,
        'revenue_forecast_30d': float(pred.revenue_forecast_30d),
        'revenue_forecast_90d': float(pred.revenue_forecast_90d),
        'forecast_confidence': pred.forecast_confidence,
        'expansion_probability': pred.expansion_probability,
        'expansion_potential_usd': float(pred.expansion_potential_usd),
        'prediction_method': pred.prediction_method
    }




# =====================================================================================
#  DATA LOADING
# =====================================================================================


def load_accounts_from_database(
    calculation_date: date,
    config: Dict[str, Any]
) -> List[AccountContext]:
    """
    load account data from database.
    
    queries account_engagement_daily table for specified date.
    
    args:
        calculation_date: date to load data for
        config: configuration dictionary
    
    returns:
        list of account contexts
    """
    
    try:
        # query to fetch account data
        query = f"""
            SELECT
                aed.account_id,
                aed.calculation_date,
                aed.engagement_score,
                aed.account_health_score,
                aed.composite_score,
                aed.account_status,
                aed.emails_sent_count,
                aed.emails_received_count,
                aed.email_reply_rate,
                aed.meetings_count,
                aed.unique_contacts_touched,
                aed.engagement_balance,
                aed.opportunity_activity_ratio,
                aed.total_touchpoints,
                aed.activities_last_7d,
                aed.activities_last_30d,
                aed.days_since_last_activity,
                aed.engagement_trend,
                aed.transaction_count_7d,
                aed.transaction_count_30d,
                aed.transaction_count_90d,
                aed.transaction_value_7d,
                aed.transaction_value_30d,
                aed.transaction_value_90d,
                aed.avg_transaction_size,
                aed.days_since_last_transaction,
                aed.days_since_first_transaction,
                aed.transaction_trend,
                aed.payment_success_rate,
                aed.payment_pending_rate,
                aed.payment_failed_rate,
                aed.is_ghost_risk,
                aed.is_health_risk,

                a.account_name

            FROM account_engagement_daily aed
            JOIN accounts a ON aed.account_id = a.id
            WHERE calculation_date = :calc_date
            ORDER BY composite_score DESC;
        """
        
        params = {'calc_date': calculation_date}
        results = execute_query(query, params)
        
        accounts = []
        for row in results:
            account = AccountContext(
                account_id=str(row[0]),
                account_name= row[33],
                calculation_date=row[1],
                engagement_score=float(row[2]) if row[2] else 0.0,
                account_health_score=float(row[3]) if row[3] else 0.0,
                composite_score=float(row[4]) if row[4] else 0.0,
                account_status=row[5] or 'unknown',
                emails_sent_count=row[6] or 0,
                emails_received_count=row[7] or 0,
                email_reply_rate=float(row[8]) if row[8] else 0.0,
                meetings_count=row[9] or 0,
                unique_contacts_touched=row[10] or 0,
                engagement_balance=float(row[11]) if row[11] else 0.0,
                opportunity_activity_ratio=float(row[12]) if row[12] else 0.0,
                total_touchpoints=row[13] or 0,
                activities_last_7d=row[14] or 0,
                activities_last_30d=row[15] or 0,
                days_since_last_activity=row[16] or 999,
                engagement_trend=row[17] or 'flat',
                transaction_count_7d=row[18] or 0,
                transaction_count_30d=row[19] or 0,
                transaction_count_90d=row[20] or 0,
                transaction_value_7d=Decimal(str(row[21])) if row[21] else Decimal('0.0'),
                transaction_value_30d=Decimal(str(row[22])) if row[22] else Decimal('0.0'),
                transaction_value_90d=Decimal(str(row[23])) if row[23] else Decimal('0.0'),
                avg_transaction_size=Decimal(str(row[24])) if row[24] else Decimal('0.0'),
                days_since_last_transaction=row[25] or 999,
                days_since_first_transaction=row[26] or 999,
                transaction_trend=row[27] or 'flat',
                payment_success_rate=float(row[28]) if row[28] else 0.0,
                payment_pending_rate=float(row[29]) if row[29] else 0.0,
                payment_failed_rate=float(row[30]) if row[30] else 0.0,
                is_ghost_risk=row[31] or False,
                is_health_risk=row[32] or False
            )
            accounts.append(account)
        
        logger.info(f"loaded {len(accounts)} accounts from database")
        return accounts
    
    except Exception as e:
        logger.error(f"failed to load accounts from database: {e}")
        return []



# =====================================================================================
#  PREFECT FLOW
# =====================================================================================


from prefect import flow, task



@task(name="load-accounts", retries=3)
def load_accounts_task(
    calculation_date: date,
    config: Dict[str, Any]
) -> List[AccountContext]:
    """
    prefect task: load account data from database.
    
    args:
        calculation_date: date to load data for
        config: configuration dictionary
    
    returns:
        list of account contexts
    """
    logger.info(f"loading account data for {calculation_date}")
    accounts = load_accounts_from_database(calculation_date, config)
    
    if not accounts:
        logger.warning("no accounts found in database")
        return []
    
    logger.info(f"loaded {len(accounts)} accounts")
    return accounts


@task(name="generate-intelligence")
def generate_intelligence_task(
    accounts: List[AccountContext],
    config: Dict[str, Any]
) -> Dict[str, Any]:
    """
    prefect task: generate portfolio intelligence.
    
    args:
        accounts: list of account contexts
        config: configuration dictionary
    
    returns:
        comprehensive intelligence report
    """
    logger.info(f"generating intelligence for {len(accounts)} accounts")
    report = generate_portfolio_intelligence(accounts, config)
    
    logger.info(
        f"intelligence generated: {report['report_metadata']['insights_generated']} insights, "
        f"{report['report_metadata']['recommendations_generated']} recommendations"
    )
    
    return report


@task(name="save-report")
def save_report_task(
    report: Dict[str, Any],
    output_path: str
) -> str:
    """
    prefect task: save intelligence report to file.
    
    args:
        report: intelligence report dictionary
        output_path: path to save report
    
    returns:
        output file path
    """
    logger.info(f"saving report to {output_path}")
    
    with open(output_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    
    logger.info(f"report saved successfully to {output_path}")
    return output_path






@flow(name="account-intelligence-daily", log_prints=True)

def generate_account_intelligence(
    calculation_date: Optional[date] = None,
    config_path: str = 'api/reporting/accounts/config.yaml',
    output_path: str = 'intelligence_report.json',
    save_to_db: bool = True

) -> Dict[str, Any]:
    """
    prefect flow: daily account intelligence generation.
    
    orchestrates the complete intelligence generation pipeline:
        1. load configuration
        2. load account data
        3. generate insights, recommendations, alerts, predictions
        4. save comprehensive report
    
    args:
        calculation_date: date to generate intelligence for (defaults to today)
        config_path: path to configuration file
        output_path: path to save output report
    
    returns:
        intelligence report dictionary
    
    usage:
        # run manually
        from intelligence_orchestrator import account_intelligence_flow
        report = account_intelligence_flow(calculation_date=date(2025, 1, 2))
        
        # deploy to prefect
        account_intelligence_flow.serve(
            name="account-intelligence-daily",
            cron="0 6 * * *"  # run daily at 6am
        )
    """
    
    # default to today if not provided
    if calculation_date is None:
        calculation_date = date.today() - timedelta(days=1)
    
    logger.info(f"starting account intelligence flow for {calculation_date}")
    
    try:
        # step 1: load configuration
        config = load_config(config_path)
        
        # step 2: load account data
        accounts = load_accounts_task(calculation_date, config)
        
        if not accounts:
            logger.error("no accounts loaded, cannot generate intelligence")
            return {
                'error': 'no records of account health data found',
                'calculation_date': calculation_date.isoformat()
            }
        
        # step 3: generate intelligence
        report = generate_intelligence_task(accounts, config)


        # step 4: save to database (optional)
        if save_to_db:
            db_result = save_intelligence_to_database(
                report,
                calculation_date,
                report_type='account_intelligence'
            )
            logger.info(f"""Report Successfully saved to Database !
                            Stats: {db_result}""")
        
        # step 5: save report
        if not save_to_db:
            save_report_task(report, output_path)
        
        # print summary
        print("\n" + "="*80)
        print("ACCOUNT INTELLIGENCE REPORT SUMMARY")
        print("="*80)
        print(f"Generated: {report['report_metadata']['generated_at']}")
        print(f"Accounts Analyzed: {report['report_metadata']['accounts_analyzed']}")
        print(f"Insights Generated: {report['report_metadata']['insights_generated']}")
        print(f"Recommendations: {report['report_metadata']['recommendations_generated']}")
        print(f"Critical Alerts: {report['report_metadata']['alerts_generated']}")
        print("\n" + report['portfolio_overview']['summary_text'])
        print("="*80 + "\n")
        
        logger.info("account intelligence flow completed successfully")
        return report
    
    except Exception as e:
        logger.error(f"account intelligence flow failed: {e}", exc_info=True)
        raise