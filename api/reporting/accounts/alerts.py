"""
Alert engine: critical issue detection and escalation

purpose:
    detects critical patterns and anomalies that require immediate
    attention and escalation to appropriate stakeholders.

philosophy:
    - alerts are for CRITICAL issues only (not regular insights)
    - every alert includes affected entities (no vague portfolio alerts)
    - clear escalation path and notification channels
    - actionable context for rapid response

exports:
    - generate_alerts: generate critical alerts from account data
    - detect_anomalies: detect statistical anomalies
"""


from typing import List, Dict, Any, Optional
from api.database.initialize import logger

from api.reporting.accounts.base import (
    AccountContext,
    Alert,
    enrich_account_context,
    evaluate_triggers,
    render_template,
    generate_id
)



# =====================================================================================
#  ALERT GENERATION
# =====================================================================================


def generate_alerts(
    all_accounts: List[AccountContext],
    historical_accounts: Optional[Dict[str, AccountContext]],
    config: Dict[str, Any]
) -> List[Alert]:
    """
    generate critical alerts from account data.
    
    detects patterns that require immediate escalation:
        - sudden account health collapses
        - payment failure spikes
        - high-value account ghosting
    
    args:
        all_accounts: current account contexts
        historical_accounts: optional historical data for comparison (dict: account_id -> context)
        config: full configuration dictionary
    
    returns:
        list of critical alerts
    """
    
    alerts = []
    
    try:
        alert_rules = config['alert_engine']['critical_alerts']
        
        # sudden death alerts (requires historical data)
        if historical_accounts:
            sudden_death_alerts = _detect_sudden_death(
                all_accounts,
                historical_accounts,
                alert_rules.get('sudden_death', {})
            )
            alerts.extend(sudden_death_alerts)
        
        # payment failure spike
        payment_spike_alert = _detect_payment_failure_spike(
            all_accounts,
            alert_rules.get('payment_failure_spike', {})
        )
        if payment_spike_alert:
            alerts.append(payment_spike_alert)
        
        # high-value ghost accounts
        high_value_ghost_alerts = _detect_high_value_ghosts(
            all_accounts,
            alert_rules.get('high_value_ghost', {})
        )
        alerts.extend(high_value_ghost_alerts)
        
        logger.info(f"generated {len(alerts)} critical alerts")
        return alerts
    
    except Exception as e:
        logger.error(f"alert generation failed: {e}")
        return []




def _detect_sudden_death(
    current_accounts: List[AccountContext],
    historical_accounts: Dict[str, AccountContext],
    rule: Dict[str, Any]
) -> List[Alert]:
    """
    detect accounts that suddenly collapsed from healthy to critical.
    
    identifies rapid deterioration that requires immediate intervention.
    """
    
    alerts = []
    
    if not rule or not rule.get('triggers'):
        return alerts
    
    for current in current_accounts:
        if current.account_id not in historical_accounts:
            continue
        
        historical = historical_accounts[current.account_id]
        
        # calculate timeframe
        days_between = (current.calculation_date - historical.calculation_date).days
        
        # build context for evaluation
        context = {
            'current_health_score': current.account_health_score,
            'previous_health_score': historical.account_health_score,
            'days_between': days_between
        }
        
        # check triggers
        if evaluate_triggers(rule['triggers'], context):
            
            alert_text = render_template(
                rule['alert_text'],
                {
                    'account_name': current.account_name or current.account_id,
                    'timeframe': days_between
                }
            )
            
            alert = Alert(
                alert_id=generate_id('alert', 'sudden_death', current.account_id),
                alert_text=alert_text,
                severity='critical',
                affected_accounts=[{
                    'account_id': current.account_id,
                    'account_name': current.account_name or current.account_id,
                    'previous_health': historical.account_health_score,
                    'current_health': current.account_health_score,
                    'days_elapsed': days_between
                }],
                escalate_to=rule.get('escalate_to', 'executive'),
                notification_channels=rule.get('notification_channels', ['email'])
            )
            
            alerts.append(alert)
    
    return alerts




def _detect_payment_failure_spike(
    all_accounts: List[AccountContext],
    rule: Dict[str, Any]
) -> Optional[Alert]:
    """
    detect spike in payment failures across portfolio.
    
    identifies systemic payment issues that may indicate platform problems.
    """
    
    if not rule or not rule.get('triggers'):
        return None
    
    # find accounts with high payment failure rates
    affected = []
    
    for account in all_accounts:
        context = {
            'payment_failed_rate': account.payment_failed_rate,
            'transaction_count_7d': account.transaction_count_7d
        }
        
        if evaluate_triggers(rule['triggers'], context):
            affected.append({
                'account_id': account.account_id,
                'account_name': account.account_name or account.account_id,
                'failure_rate': account.payment_failed_rate,
                'recent_transactions': account.transaction_count_7d
            })
    
    # generate alert if threshold exceeded
    if len(affected) >= 3:  # at least 3 accounts
        
        alert_text = render_template(
            rule['alert_text'],
            {'count': len(affected)}
        )
        
        return Alert(
            alert_id=generate_id('alert', 'payment_spike'),
            alert_text=alert_text,
            severity='critical',
            affected_accounts=affected,
            escalate_to=rule.get('escalate_to', 'finance_team'),
            notification_channels=rule.get('notification_channels', ['email', 'slack'])
        )
    
    return None




def _detect_high_value_ghosts(
    all_accounts: List[AccountContext],
    rule: Dict[str, Any]
) -> List[Alert]:
    """
    detect high-value accounts that have gone silent.
    
    identifies valuable accounts at immediate churn risk.
    """
    
    alerts = []
    
    if not rule or not rule.get('triggers'):
        return alerts
    
    for account in all_accounts:
        # enrich to get derived metrics
        account = enrich_account_context(account, {})
        
        context = {
            'avg_transaction_size': account.avg_transaction_size,
            'days_since_last_activity': account.days_since_last_activity,
            'days_inactive': account.days_since_last_activity
        }
        
        if evaluate_triggers(rule['triggers'], context):
            
            alert_text = render_template(
                rule['alert_text'],
                {
                    'account_name': account.account_name or account.account_id,
                    'avg_transaction_size': account.avg_transaction_size,
                    'days_inactive': account.days_since_last_activity
                }
            )
            
            alert = Alert(
                alert_id=generate_id('alert', 'high_value_ghost', account.account_id),
                alert_text=alert_text,
                severity='critical',
                affected_accounts=[{
                    'account_id': account.account_id,
                    'account_name': account.account_name or account.account_id,
                    'avg_transaction_size': float(account.avg_transaction_size),
                    'days_inactive': account.days_since_last_activity,
                    'annual_revenue_at_risk': float(account.annual_revenue_at_risk)
                }],
                escalate_to=rule.get('escalate_to', 'account_owner'),
                notification_channels=rule.get('notification_channels', ['email'])
            )
            
            alerts.append(alert)
    
    return alerts




# =====================================================================================
#  ANOMALY DETECTION
# =====================================================================================


def detect_anomalies(
    current_accounts: List[AccountContext],
    historical_accounts: Optional[Dict[str, AccountContext]],
    config: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    detect statistical anomalies in account behavior.
    
    identifies unusual patterns that deviate significantly from baseline.
    
    args:
        current_accounts: current account contexts
        historical_accounts: historical data for baseline comparison
        config: full configuration dictionary
    
    returns:
        list of detected anomalies
    """
    
    anomalies = []
    
    if not historical_accounts:
        logger.warning("no historical data available for anomaly detection")
        return anomalies
    
    try:
        thresholds = config['alert_engine']['anomaly_detection']
        
        for current in current_accounts:
            if current.account_id not in historical_accounts:
                continue
            
            historical = historical_accounts[current.account_id]
            
            # activity drop anomaly
            if historical.activities_last_30d > 0:
                activity_change_pct = (
                    (historical.activities_last_30d - current.activities_last_30d) /
                    historical.activities_last_30d * 100
                )
                
                if activity_change_pct >= thresholds['activity_drop_threshold']:
                    anomalies.append({
                        'type': 'activity_collapse',
                        'account_id': current.account_id,
                        'account_name': current.account_name or current.account_id,
                        'severity': 'high',
                        'description': f"Activity dropped {activity_change_pct:.0f}% from baseline",
                        'baseline': historical.activities_last_30d,
                        'current': current.activities_last_30d
                    })
            
            # revenue drop anomaly
            if historical.transaction_value_30d > 0:
                revenue_change_pct = (
                    (float(historical.transaction_value_30d) - float(current.transaction_value_30d)) /
                    float(historical.transaction_value_30d) * 100
                )
                
                if revenue_change_pct >= thresholds['revenue_drop_threshold']:
                    anomalies.append({
                        'type': 'revenue_collapse',
                        'account_id': current.account_id,
                        'account_name': current.account_name or current.account_id,
                        'severity': 'high',
                        'description': f"Revenue dropped {revenue_change_pct:.0f}% from baseline",
                        'baseline': float(historical.transaction_value_30d),
                        'current': float(current.transaction_value_30d)
                    })
            
            # engagement score drop anomaly
            score_drop = historical.engagement_score - current.engagement_score
            if score_drop >= thresholds['engagement_score_drop']:
                anomalies.append({
                    'type': 'engagement_score_drop',
                    'account_id': current.account_id,
                    'account_name': current.account_name or current.account_id,
                    'severity': 'medium',
                    'description': f"Engagement score dropped {score_drop:.0f} points",
                    'baseline': historical.engagement_score,
                    'current': current.engagement_score
                })
        
        logger.info(f"detected {len(anomalies)} anomalies")
        return anomalies
    
    except Exception as e:
        logger.error(f"anomaly detection failed: {e}")
        return []