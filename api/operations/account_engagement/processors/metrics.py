"""
Metric derivation layer: base metrics → scoring → classification

purpose:
    transform raw snapshot data into actionable business metrics.
    three-phase approach:
        1. base metrics: derive meaningful metrics from raw data
        2. scoring: calculate engagement, health, and composite scores
        3. classification: assign risk flags and account status

philosophy:
    - engagement = communication behavior (activities)
    - health = financial behavior (transactions)
    - composite = holistic view combining both dimensions

exports:
    - derive_activity_metrics
    - derive_transaction_metrics
    - calculate_engagement_score
    - calculate_health_score
    - calculate_composite_score
    - classify_ghost_risk
    - classify_health_risk
    - classify_account_status
"""

from datetime import date
from typing import Dict, Any
from math import exp, log10

from api.database.initialize import logger



# =====================================================================================
#  PHASE 1: BASE METRICS
# =====================================================================================


def derive_activity_metrics(
    snapshot: Dict[str, Any],
    calculation_date: date,
    config: dict
) -> Dict[str, Any]:
    """
    derive base activity metrics from snapshot data.
    
    calculates:
        - email reply rate (with fragile signal handling)
        - engagement balance (received / sent ratio)
        - opportunity activity ratio
        - days since last activity
        - engagement trend (increasing/decreasing/flat)
    
    fragile signal handling:
        - outgoing emails may be under-recorded
        - only calculate reply rate if outgoing data is reliable
        - don't penalize accounts for missing outgoing data
    
    args:
        snapshot: activity snapshot from snapshot_layer
        calculation_date: date for metric calculation
        config: full configuration dictionary
    
    returns:
        dictionary of derived activity metrics
    """
    
    defaults = config['fallback_defaults']
    fragile = config['fragile_signals']
    
    if not snapshot:
        return {
            'emails_sent_count': defaults['emails_sent_count'],
            'emails_received_count': defaults['emails_received_count'],
            'email_reply_rate': defaults['email_reply_rate'],
            'meetings_count': defaults['meetings_count'],
            'unique_contacts_touched': defaults['unique_contacts_touched'],
            'engagement_balance': defaults['engagement_balance'],
            'opportunity_activity_ratio': defaults['opportunity_activity_ratio'],
            'total_touchpoints': defaults['total_touchpoints'],
            'activities_last_7d': defaults['activities_last_7d'],
            'activities_last_30d': defaults['activities_last_30d'],
            'days_since_last_activity': defaults['days_since_last_activity'],
            'engagement_trend': defaults['engagement_trend']
        }
    
    emails_sent = snapshot['emails_sent']
    emails_received = snapshot['emails_received']
    inbound_window = snapshot['inbound_window']
    outbound_window = snapshot['outbound_window']
    
    # fragile signal: outgoing emails
    outgoing_reliable = (
        fragile['outgoing_emails']['enabled'] and
        outbound_window >= fragile['outgoing_emails']['min_count']
    )
    
    # only calculate reply rate if outgoing data is reliable
    reply_rate = 0.0
    if outgoing_reliable and outbound_window > 0:
        reply_rate = inbound_window / outbound_window
    
    # engagement balance
    engagement_balance = 0.0
    if emails_sent > 0:
        engagement_balance = emails_received / emails_sent
    
    # opportunity activity ratio
    total_activities = snapshot['total_activities']
    opportunity_activities = snapshot['opportunity_activities']
    
    opportunity_ratio = 0.0
    if total_activities > 0:
        opportunity_ratio = opportunity_activities / total_activities
    
    # recency
    last_activity = snapshot['last_activity_date']
    days_since_last = defaults['days_since_last_activity']
    
    if last_activity:
        days_since_last = (calculation_date - last_activity).days
    
    # trend classification
    recent = snapshot['recent_activity']
    previous = snapshot['previous_activity']
    
    if recent > previous:
        trend = 'increasing'
    elif recent < previous:
        trend = 'decreasing'
    else:
        trend = 'flat'
    
    metrics = {
        'emails_sent_count': emails_sent,
        'emails_received_count': emails_received,
        'email_reply_rate': round(reply_rate, 2),
        'meetings_count': snapshot['meetings_count'],
        'unique_contacts_touched': snapshot['unique_contacts'],
        'engagement_balance': round(engagement_balance, 2),
        'opportunity_activity_ratio': round(opportunity_ratio, 2),
        'total_touchpoints': total_activities,
        'activities_last_7d': snapshot.get('activities_7d', 0),
        'activities_last_30d': snapshot.get('activities_30d', 0),
        'days_since_last_activity': days_since_last,
        'engagement_trend': trend
    }
    
    logger.debug(f"derived activity metrics: {metrics}")
    return metrics




