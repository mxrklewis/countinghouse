"""
=====================================================================================
ALERT ENGINE - CRITICAL ISSUES BY DEAL
=====================================================================================
Purpose: Identify critical deals requiring immediate attention

Focus: "Which deals need attention RIGHT NOW and why?"
=====================================================================================
"""

from datetime import datetime, timezone
from typing import Dict, List, Any
from dataclasses import dataclass, asdict

from api.database.initialize import logger
from api.reporting.opportunities.base import (
    DealContext,
    evaluate_triggers, 
    generate_id
)


@dataclass
class Alert:
    """Alert for specific deal or group of deals"""
    alert_id: str
    severity: str  # critical, high, medium
    category: str
    
    alert_text: str
    
    affected_deals: List[Dict[str, Any]]  # List of {opportunity_id, opportunity_name, detail}
    deal_count: int
    
    escalate_to: List[str]
    notification_channels: List[str]
    
    generated_at: datetime


def generate_alerts(
    deals: List[DealContext],
    config: Dict
) -> List[Alert]:
    """
    Generate alerts for critical issues.
    
    Each alert identifies specific deals with a problem.
    """

    alerts = []
    
    alert_rules = config['alert_engine']['rules']
    
    for rule_name, rule_config in alert_rules.items():
        triggers = rule_config.get('triggers', [])
        
        # find all deals matching this alert rule
        matching_deals = []
        
        for deal in deals:
            context = {
                'health_score': deal.health_score,
                'deal_amount': deal.deal_amount,
                'current_stage': deal.current_stage,
                'has_regressed': deal.has_regressed,
                'days_to_expected_close': deal.days_to_expected_close or 999,
                'stage_duration_days': deal.stage_duration_days
            }
            
            if evaluate_triggers(triggers, context):
                matching_deals.append({
                    'opportunity_id': deal.opportunity_id,
                    'opportunity_name': deal.opportunity_name,
                    'deal_amount': deal.deal_amount,
                    'health_score': deal.health_score,
                    'stage': deal.current_stage
                })
        
        # If deals match, create alert
        if matching_deals:
            alert_text = rule_config['alert_template'].format(count=len(matching_deals))
            
            alert = Alert(
                alert_id=generate_id('alert', rule_name),
                severity=rule_config['severity'],
                category=rule_config['category'],
                
                alert_text=alert_text,
                
                affected_deals=matching_deals,
                deal_count=len(matching_deals),
                
                escalate_to=rule_config.get('escalate_to', []),
                notification_channels=rule_config.get('notification', []),
                
                generated_at=datetime.now(timezone.utc).isoformat()
            )
            
            alerts.append(alert)
    
    logger.info(f"Generated {len(alerts)} alerts")
    return alerts


def detect_anomalies(
    current_deals: List[DealContext],
    historical_deals: Dict[str, DealContext],
    predictions: Dict[str, Dict],
    config: Dict
) -> List[Alert]:
    """
    Detect week-over-week anomalies in deal health or win probability.
    
    Returns alerts for deals with significant negative changes.
    """

    anomalies = []
    
    anomaly_config = config['alert_engine']['anomaly_detection']
    
    for current in current_deals:
        historical = historical_deals.get(current.opportunity_id)
        if not historical:
            continue
        
        # health score drop
        if 'health_score_drop' in anomaly_config:
            threshold = anomaly_config['health_score_drop']['threshold_pct']
            pct_change = ((current.health_score - historical.health_score) / historical.health_score * 100) if historical.health_score > 0 else 0
            
            if pct_change <= threshold:  # significant drop
                alert = Alert(
                    alert_id=generate_id('anomaly', current.opportunity_id, 'health_drop'),
                    severity=anomaly_config['health_score_drop']['severity'],
                    category='anomaly',
                    
                    alert_text=f"{current.opportunity_name} health dropped {abs(pct_change):.0f}% week-over-week",
                    
                    affected_deals=[{
                        'opportunity_id': current.opportunity_id,
                        'opportunity_name': current.opportunity_name,
                        'deal_amount': current.deal_amount,
                        'health_score': current.health_score,
                        'previous_health': historical.health_score,
                        'pct_change': round(pct_change, 1)
                    }],
                    deal_count=1,
                    
                    escalate_to=['sales_manager'],
                    notification_channels=['email'],
                    
                    generated_at=datetime.now(timezone.utc).isoformat()
                )
                anomalies.append(alert)
        
        # win probability drop
        if 'win_probability_drop' in anomaly_config:
            pred = predictions.get(current.opportunity_id, {})
            current_win_prob = pred.get('win_probability', 0.5)
            
            hist_pred = predictions.get(f"{historical.opportunity_id}_hist", {})
            hist_win_prob = hist_pred.get('win_probability', current_win_prob)
            
            threshold = anomaly_config['win_probability_drop']['threshold_pct']
            pct_change = ((current_win_prob - hist_win_prob) / hist_win_prob * 100) if hist_win_prob > 0 else 0
            
            if pct_change <= threshold:
                alert = Alert(
                    alert_id=generate_id('anomaly', current.opportunity_id, 'win_prob_drop'),
                    severity=anomaly_config['win_probability_drop']['severity'],
                    category='anomaly',
                    
                    alert_text=f"{current.opportunity_name} win probability dropped {abs(pct_change):.0f}% week-over-week",
                    
                    affected_deals=[{
                        'opportunity_id': current.opportunity_id,
                        'opportunity_name': current.opportunity_name,
                        'deal_amount': current.deal_amount,
                        'current_win_prob': round(current_win_prob, 2),
                        'previous_win_prob': round(hist_win_prob, 2)
                    }],
                    deal_count=1,
                    
                    escalate_to=['sales_manager'],
                    notification_channels=['email'],
                    
                    generated_at=datetime.now(timezone.utc).isoformat()
                )
                anomalies.append(alert)
    
    logger.info(f"Detected {len(anomalies)} anomalies")
    return anomalies


def get_critical_alerts(alerts: List[Alert]) -> List[Alert]:
    """
    Get only critical severity alerts
    """
    return [a for a in alerts if a.severity == 'critical']


def alerts_to_dict(alerts: List[Alert]) -> List[Dict]:
    """
    Convert to dict for JSON export
    """
    return [asdict(alert) for alert in alerts]