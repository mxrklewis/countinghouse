"""
=====================================================================================
INTELLIGENCE ORCHESTRATOR - SIMPLIFIED COORDINATOR
=====================================================================================
Purpose: Coordinate all engines and generate actionable intelligence reports

Coordinates:
- Insight Engine (deal movement intelligence)
- Recommendation Engine (actionable steps)
- Alert Engine (critical issues)
- Predictive Engine (win probability, time-to-close)
=====================================================================================
"""

from datetime import date, datetime, timedelta, timezone
from typing import Dict,  Any, Optional
import json
from pathlib import Path

from prefect import flow

from api.database.initialize import (
    logger, 
    load_config, 
    save_intelligence_to_database,
    serialize_for_json
)


from api.reporting.opportunities.base import (
    fetch_deal_health_data
)

from api.reporting.opportunities.insights import (
    generate_insights_batch,
    generate_portfolio_overview,
    get_critical_insights,
    insights_to_dict
)

from api.reporting.opportunities.recommendations import (
    generate_recommendations_batch,
    prioritize_recommendations,
    get_immediate_actions,
    aggregate_impact,
    recommendations_to_dict
)

from api.reporting.opportunities.alerts import (
    generate_alerts,
    detect_anomalies,
    get_critical_alerts,
    alerts_to_dict
)

from api.reporting.opportunities.predictions import (
    predict_win_probability_batch,
    predict_time_to_close_batch,
    forecast_revenue
)
    




@flow(name="generate_deal_intelligence")

def generate_opportunity_intelligence(
    calculation_date: Optional[date] = None,
    config_path: str = 'api/reporting/opportunities/config.yaml',
    output_dir: str = 'intelligence_reports',
    save_to_db: bool = True
) -> Dict[str, Any]:
    """
    generate complete deal intelligence report.
    
    returns JSON with:
    - Portfolio overview
    - Deal-by-deal intelligence (insights + recommendations)
    - Critical alerts
    - Predictive analytics

    """
    

    # load config
    config = load_config(config_path)
    
    # default to yesterday
    if calculation_date is None:
        calculation_date = date.today() - timedelta(days=1)
    
    logger.info(f"🧠 Generating intelligence for {calculation_date}")
    

    
    # -------------------------------------------------------------------------
    # PHASE 1: FETCH DATA
    # -------------------------------------------------------------------------
    
    logger.info("📥 Fetching deal health data...")
    
    current_deals = fetch_deal_health_data(calculation_date, config=config)
    
    if not current_deals:
        logger.warning("No deals found")
        return {
            'error': 'no records of deal health data found',
            'calculation_date': calculation_date.isoformat()
        }
    
    logger.info(f"   Fetched {len(current_deals)} deals")
    
    # fetch historical data (7 days ago for trends)
    historical_date = calculation_date - timedelta(days=7)
    historical_deals_list = fetch_deal_health_data(historical_date, config=config)
    historical_deals = {d.opportunity_id: d for d in historical_deals_list}
    
    logger.info(f"   Fetched {len(historical_deals)} historical deals")



    # -------------------------------------------------------------------------
    #  PHASE 2: PREDICTIVE ANALYTICS
    # -------------------------------------------------------------------------
    
    logger.info("🔮 Running predictive analytics...")
    
    win_predictions = predict_win_probability_batch(current_deals, config)
    time_predictions = predict_time_to_close_batch(current_deals, config)
    revenue_forecast = forecast_revenue(current_deals, config)
    
    # build predictions dict for easy lookup
    predictions = {}

    for pred in win_predictions:
        predictions[pred.opportunity_id] = {
            'win_probability': pred.win_probability,
            'predicted_days': next(
                (p.predicted_days_remaining for p in time_predictions if p.opportunity_id == pred.opportunity_id),
                90
            )
        }
    
    logger.info(f"   Generated {len(win_predictions)} predictions")
    


    # -------------------------------------------------------------------------
    # PHASE 3: INSIGHTS
    # -------------------------------------------------------------------------
    
    logger.info("💡 Generating insights...")
    
    insights = generate_insights_batch(
        current_deals,
        historical_deals,
        predictions,
        config
    )
    
    portfolio_overview = generate_portfolio_overview(current_deals, insights, config)
    critical_insights = get_critical_insights(insights)
    
    logger.info(f"   Generated {len(insights)} insights ({len(critical_insights)} critical)")
    


    # -------------------------------------------------------------------------
    #  PHASE 4: RECOMMENDATIONS
    # -------------------------------------------------------------------------
    
    logger.info("🎯 Generating recommendations...")
    
    recommendations = generate_recommendations_batch(
        current_deals,
        predictions,
        config
    )
    
    recommendations = prioritize_recommendations(recommendations)
    immediate_actions = get_immediate_actions(recommendations)
    impact_summary = aggregate_impact(recommendations)
    
    logger.info(f"   Generated {len(recommendations)} recommendations ({len(immediate_actions)} immediate)")
    


    # -------------------------------------------------------------------------
    #  PHASE 5: ALERTS
    # -------------------------------------------------------------------------
    
    logger.info("🚨 Generating alerts...")
    
    alerts = generate_alerts(current_deals, config)
    anomalies = detect_anomalies(current_deals, historical_deals, predictions, config)
    
    all_alerts = alerts + anomalies
    critical_alerts = get_critical_alerts(all_alerts)
    
    logger.info(f"   Generated {len(all_alerts)} alerts ({len(critical_alerts)} critical)")
    



    # -------------------------------------------------------------------------
    #  PHASE 6: ASSEMBLE REPORT
    # -------------------------------------------------------------------------
    
    logger.info("📋 Assembling report...")
    
    # build deal-by-deal intelligence
    deal_intelligence = []
    
    for deal in current_deals:
        # get insights for this deal
        deal_insights = [i for i in insights if i.opportunity_id == deal.opportunity_id]
        
        # get recommendations for this deal
        deal_recs = [r for r in recommendations if r.opportunity_id == deal.opportunity_id]
        
        # get prediction
        pred = predictions.get(deal.opportunity_id, {})
        
        deal_intelligence.append({
            'opportunity_id': deal.opportunity_id,
            'opportunity_name': deal.opportunity_name,
            'deal_amount': deal.deal_amount,
            'current_stage': deal.current_stage,
            'health_score': deal.health_score,
            'risk_level': deal.risk_level,
            
            'insights': insights_to_dict(deal_insights),
            'recommendations': recommendations_to_dict(deal_recs),
            
            'win_probability': pred.get('win_probability', 0.5),
            'predicted_days_to_close': pred.get('predicted_days', 90),
            
            'health_trend': next((i.supporting_data.get('health_trend') for i in deal_insights), 'unknown')
        })
    
    # final report structure
    report = {
        'report_metadata': {
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'calculation_date': calculation_date.isoformat(),
            'report_version': config['system']['version'],
            'deals_analyzed': len(current_deals)
        },
        
        'portfolio_overview': portfolio_overview,
        
        'critical_alerts': alerts_to_dict(critical_alerts),
        
        'deal_intelligence': deal_intelligence,
        
        'predictive_analytics': {
            'revenue_forecast': revenue_forecast,
            'win_probability_summary': {
                'high_confidence_count': len([p for p in win_predictions if p.win_probability >= 0.7]),
                'medium_confidence_count': len([p for p in win_predictions if 0.4 <= p.win_probability < 0.7]),
                'low_confidence_count': len([p for p in win_predictions if p.win_probability < 0.4])
            }
        },
        
        'action_summary': {
            'immediate_actions': recommendations_to_dict(immediate_actions),
            'total_recommendations': len(recommendations),
            'impact_summary': impact_summary
        }
    }

    

    # -------------------------------------------------------------------------
    #  PHASE 7: SAVE TO DATABASE (optional)
    # -------------------------------------------------------------------------

    #serialize before saving 
    report = serialize_for_json(report)

    
    if save_to_db:
        db_result = save_intelligence_to_database(
            report,
            calculation_date,
            report_type='opportunity_intelligence'
        )
        logger.info(f"""Report Successfully saved to Database !
                        Stats: {db_result}""")
        



    # -------------------------------------------------------------------------
    # PHASE 8: SAVE TO FILE
    # -------------------------------------------------------------------------
    
    if not save_to_db:
        logger.info("💾 Saving report...")
        
        output_path = Path(output_dir)
        output_path.mkdir(exist_ok=True)
        
        filename = f"intelligence_report_{calculation_date.isoformat()}.json"
        filepath = output_path / filename
        
        with open(filepath, 'w') as f:
            json.dump(report, f, indent=2, default=str)
        
        logger.info(f"✅ Report saved to {filepath}")




    # -------------------------------------------------------------------------
    #  SUMMARY
    # -------------------------------------------------------------------------
    
    logger.info("")
    logger.info("📊 INTELLIGENCE GENERATION COMPLETE")
    logger.info(f"   Insights: {len(insights)} ({len(critical_insights)} critical)")
    logger.info(f"   Recommendations: {len(recommendations)} ({len(immediate_actions)} immediate)")
    logger.info(f"   Alerts: {len(all_alerts)} ({len(critical_alerts)} critical)")
    logger.info(f"   Impact: ${impact_summary['total_potential_impact']:,.0f}")
    


    return report



