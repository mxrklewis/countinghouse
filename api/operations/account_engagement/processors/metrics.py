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




def derive_transaction_metrics(
    snapshot: Dict[str, Any],
    calculation_date: date,
    config: dict
) -> Dict[str, Any]:
    """
    derive base transaction metrics from snapshot data.
    
    calculates:
        - transaction counts across time windows (7d, 30d, 90d)
        - revenue aggregation (succeeded transactions only)
        - average transaction size
        - payment status distribution rates
        - days since first/last transaction
        - transaction trend (increasing/decreasing/flat)
    
    args:
        snapshot: transaction snapshot from snapshot_layer
        calculation_date: date for metric calculation
        config: full configuration dictionary
    
    returns:
        dictionary of derived transaction metrics
    """
    
    defaults = config['fallback_defaults']
    
    if not snapshot:
        return {
            'transaction_count_7d': defaults['transaction_count_7d'],
            'transaction_count_30d': defaults['transaction_count_30d'],
            'transaction_count_90d': defaults['transaction_count_90d'],
            'transaction_value_7d': defaults['transaction_value_7d'],
            'transaction_value_30d': defaults['transaction_value_30d'],
            'transaction_value_90d': defaults['transaction_value_90d'],
            'avg_transaction_size': defaults['avg_transaction_size'],
            'days_since_last_transaction': defaults['days_since_last_transaction'],
            'days_since_first_transaction': defaults['days_since_first_transaction'],
            'transaction_trend': defaults['transaction_trend'],
            'payment_success_rate': defaults['payment_success_rate'],
            'payment_pending_rate': defaults['payment_pending_rate'],
            'payment_failed_rate': defaults['payment_failed_rate']
        }
    
    count_30d = snapshot['count_30d']
    value_30d = snapshot['value_30d']
    
    # average transaction size
    avg_size = 0.0
    if count_30d > 0:
        avg_size = value_30d / count_30d
    
    # payment status rates
    total_30d = (
        snapshot['succeeded_count'] +
        snapshot['pending_count'] +
        snapshot['failed_count']
    )
    
    success_rate = 0.0
    pending_rate = 0.0
    failed_rate = 0.0
    
    if total_30d > 0:
        success_rate = snapshot['succeeded_count'] / total_30d
        pending_rate = snapshot['pending_count'] / total_30d
        failed_rate = snapshot['failed_count'] / total_30d
    
    # recency
    last_transaction = snapshot['last_transaction_date']
    first_transaction = snapshot['first_transaction_date']
    
    days_since_last = defaults['days_since_last_transaction']
    days_since_first = defaults['days_since_first_transaction']
    
    if last_transaction:
        days_since_last = (calculation_date - last_transaction).days
    
    if first_transaction:
        days_since_first = (calculation_date - first_transaction).days
    
    # trend classification
    recent_value = snapshot['recent_value']
    previous_value = snapshot['previous_value']
    
    if recent_value > previous_value:
        trend = 'increasing'
    elif recent_value < previous_value:
        trend = 'decreasing'
    else:
        trend = 'flat'
    
    metrics = {
        'transaction_count_7d': snapshot['count_7d'],
        'transaction_count_30d': count_30d,
        'transaction_count_90d': snapshot['count_90d'],
        'transaction_value_7d': round(snapshot['value_7d'], 2),
        'transaction_value_30d': round(value_30d, 2),
        'transaction_value_90d': round(snapshot['value_90d'], 2),
        'avg_transaction_size': round(avg_size, 2),
        'days_since_last_transaction': days_since_last,
        'days_since_first_transaction': days_since_first,
        'transaction_trend': trend,
        'payment_success_rate': round(success_rate, 2),
        'payment_pending_rate': round(pending_rate, 2),
        'payment_failed_rate': round(failed_rate, 2)
    }
    
    logger.debug(f"derived transaction metrics: {metrics}")
    return metrics




# =====================================================================================
#  PHASE 2: SCORING
# =====================================================================================


def calculate_engagement_score(
    metrics: Dict[str, Any],
    config: dict
) -> float:
    """
    calculate engagement score based on communication behavior.
    
    scoring components:
        - emails received (weighted)
        - meetings (weighted)
        - unique contacts (weighted)
        - opportunity activity (weighted)
    
    recency decay:
        - exponential decay based on days since last activity
        - formula: score * exp(-days / half_life)
        - ensures recent activity is valued more than stale activity
    
    normalization:
        - capped at max_score (default: 100)
    
    args:
        metrics: derived activity metrics
        config: full configuration dictionary
    
    returns:
        engagement score (0-100)
    """
    
    scoring = config['engagement_scoring']
    weights = scoring['weights']
    
    # raw score calculation
    raw_score = (
        metrics['emails_received_count'] * weights['emails_received'] +
        metrics['meetings_count'] * weights['meetings'] +
        metrics['unique_contacts_touched'] * weights['unique_contacts'] +
        (metrics['opportunity_activity_ratio'] * metrics['total_touchpoints']) * weights['opportunity_activity']
    )
    
    # recency decay
    half_life = scoring['recency_decay']['half_life_days']
    days_since = metrics['days_since_last_activity']
    decay_factor = exp(-days_since / half_life)
    
    # apply decay and normalize
    score = raw_score * decay_factor
    max_score = scoring['normalization']['max_score']
    
    final_score = round(min(score, max_score), 2)
    logger.debug(f"engagement score: {final_score} (raw: {raw_score}, decay: {decay_factor})")
    
    return final_score




def calculate_health_score(
    metrics: Dict[str, Any],
    config: dict
) -> float:
    """
    calculate account health score based on financial behavior.
    
    scoring components:
        - transaction count (weighted)
        - transaction value (weighted, log-scaled)
        - average transaction size (weighted, log-scaled)
        - payment success rate (weighted heavily)
    
    log scaling rationale:
        - revenue can vary by orders of magnitude
        - log scale prevents ultra-high-value accounts from dominating
        - preserves relative differences while normalizing range
        - formula: log10(value + 1) to handle zero gracefully
    
    recency decay:
        - exponential decay based on days since last transaction
        - formula: score * exp(-days / half_life)
    
    normalization:
        - capped at max_score (default: 100)
    
    args:
        metrics: derived transaction metrics
        config: full configuration dictionary
    
    returns:
        health score (0-100)
    """
    
    scoring = config['health_scoring']
    weights = scoring['weights']
    norm = scoring['normalization']
    
    # transaction count component
    count_component = metrics['transaction_count_30d'] * weights['transaction_count_30d']
    
    # revenue component (log-scaled)
    value_30d = metrics['transaction_value_30d']
    if value_30d > 0:
        log_value = log10(value_30d + 1)
        value_component = log_value * norm['revenue_scale_factor'] * weights['transaction_value_30d']
    else:
        value_component = 0
    
    # average transaction size component (log-scaled)
    avg_size = metrics['avg_transaction_size']
    if avg_size > 0:
        log_avg = log10(avg_size + 1)
        avg_component = log_avg * norm['revenue_scale_factor'] * weights['avg_transaction_size']
    else:
        avg_component = 0
    
    # payment success rate component (critical)
    success_rate = metrics['payment_success_rate']
    success_component = success_rate * 100 * weights['payment_success_rate']
    
    raw_score = count_component + value_component + avg_component + success_component
    
    # recency decay
    half_life = scoring['recency_decay']['half_life_days']
    days_since = metrics['days_since_last_transaction']
    decay_factor = exp(-days_since / half_life)
    
    # apply decay and normalize
    score = raw_score * decay_factor
    max_score = norm['max_score']
    
    final_score = round(min(score, max_score), 2)
    logger.debug(f"health score: {final_score} (raw: {raw_score}, decay: {decay_factor})")
    
    return final_score




def calculate_composite_score(
    engagement_score: float,
    health_score: float,
    config: dict
) -> float:
    """
    calculate composite score combining engagement and health.
    
    weighting philosophy:
        - health matters more than engagement (default: 60/40 split)
        - rationale: revenue is the ultimate validation of account value
        - but engagement predicts future health and flags risks early
    
    args:
        engagement_score: calculated engagement score
        health_score: calculated health score
        config: full configuration dictionary
    
    returns:
        composite score (0-100)
    """
    
    weights = config['composite_scoring']['weights']
    
    composite = (
        engagement_score * weights['engagement_weight'] +
        health_score * weights['health_weight']
    )
    
    final_score = round(composite, 2)
    logger.debug(f"composite score: {final_score} (engagement: {engagement_score}, health: {health_score})")
    
    return final_score




# =====================================================================================
#  PHASE 3: CLASSIFICATION
# =====================================================================================


def classify_ghost_risk(
    activity_metrics: Dict[str, Any],
    config: dict
) -> bool:
    """
    determine if account exhibits ghost risk based on activity.
    
    ghost risk criteria:
        - no activity for extended period
        - low engagement balance (more sent than received)
        - optionally: no opportunity activity
    
    interpretation:
        - ghost = account is disengaged and not responding
        - likely churning or already churned
    
    args:
        activity_metrics: derived activity metrics
        config: full configuration dictionary
    
    returns:
        true if account is ghost risk, false otherwise
    """
    
    ghost_cfg = config['engagement_scoring']['ghost_risk']
    
    if not ghost_cfg['enabled']:
        return False
    
    days_inactive = activity_metrics['days_since_last_activity']
    engagement_balance = activity_metrics['engagement_balance']
    opportunity_ratio = activity_metrics['opportunity_activity_ratio']
    
    is_ghost = (
        days_inactive > ghost_cfg['inactivity_days_threshold'] and
        engagement_balance < ghost_cfg['min_engagement_balance']
    )
    
    if ghost_cfg['require_opportunity_activity']:
        is_ghost = is_ghost and (opportunity_ratio == 0)
    
    if is_ghost:
        logger.info(f"ghost risk detected: inactive={days_inactive}d, balance={engagement_balance}")
    
    return is_ghost




def classify_health_risk(
    transaction_metrics: Dict[str, Any],
    config: dict
) -> bool:
    """
    determine if account exhibits health risk based on transactions.
    
    health risk criteria:
        - no transactions for extended period
        - low payment success rate
        - zero revenue in recent window
    
    interpretation:
        - health risk = account is financially unstable or inactive
        - may indicate payment issues, budget cuts, or churn
    
    args:
        transaction_metrics: derived transaction metrics
        config: full configuration dictionary
    
    returns:
        true if account is health risk, false otherwise
    """
    
    health_cfg = config['health_scoring']['health_risk']
    
    if not health_cfg['enabled']:
        return False
    
    days_no_transaction = transaction_metrics['days_since_last_transaction']
    success_rate = transaction_metrics['payment_success_rate']
    value_30d = transaction_metrics['transaction_value_30d']
    
    is_at_risk = (
        days_no_transaction > health_cfg['min_transaction_days_threshold'] or
        success_rate < health_cfg['min_payment_success_rate'] or
        value_30d <= health_cfg['min_transaction_value_30d']
    )
    
    if is_at_risk:
        logger.info(
            f"health risk detected: days_no_tx={days_no_transaction}, "
            f"success_rate={success_rate}, value_30d={value_30d}"
        )
    
    return is_at_risk




def classify_account_status(
    engagement_score: float,
    health_score: float,
    is_ghost: bool,
    is_health_risk: bool,
    config: dict
) -> str:
    """
    classify account into status category based on scores and risk flags.
    
    classification matrix:
        - healthy_engaged: high engagement + high health
          → best case: active communication + strong revenue
        
        - healthy_disengaged: low engagement + high health
          → passive customer: spending but not engaging
          → action: monitor for churn signals
        
        - engaged_at_risk: high engagement + low health
          → upsell opportunity: talking but not spending
          → action: convert engagement into revenue
        
        - at_risk: moderate engagement + moderate health
          → needs attention: neither strong nor critical
          → action: intervention to prevent decline
        
        - critical: low engagement + low health
          → churn risk: not engaging and not spending
          → action: immediate intervention or offboard
        
        - ghost: flagged by ghost or health risk detection
          → dormant account: no meaningful activity
          → action: reactivation campaign or cleanup
    
    args:
        engagement_score: calculated engagement score
        health_score: calculated health score
        is_ghost: ghost risk flag
        is_health_risk: health risk flag
        config: full configuration dictionary
    
    returns:
        account status classification string
    """
    
    classification = config['composite_scoring']['classification']
    
    # special case: ghost or severe health risk
    if is_ghost or is_health_risk:
        logger.info("account classified as ghost")
        return 'ghost'
    
    # healthy engaged
    if (engagement_score >= classification['healthy_engaged']['engagement_min'] and
        health_score >= classification['healthy_engaged']['health_min']):
        logger.info("account classified as healthy_engaged")
        return 'healthy_engaged'
    
    # healthy disengaged
    if (engagement_score <= classification['healthy_disengaged']['engagement_max'] and
        health_score >= classification['healthy_disengaged']['health_min']):
        logger.info("account classified as healthy_disengaged")
        return 'healthy_disengaged'
    
    # engaged at risk
    if (engagement_score >= classification['engaged_at_risk']['engagement_min'] and
        health_score <= classification['engaged_at_risk']['health_max']):
        logger.info("account classified as engaged_at_risk")
        return 'engaged_at_risk'
    
    # at risk
    if (classification['at_risk']['engagement_min'] <= engagement_score <= classification['at_risk']['engagement_max'] and
        classification['at_risk']['health_min'] <= health_score <= classification['at_risk']['health_max']):
        logger.info("account classified as at_risk")
        return 'at_risk'
    
    # critical
    if (engagement_score <= classification['critical']['engagement_max'] and
        health_score <= classification['critical']['health_max']):
        logger.info("account classified as critical")
        return 'critical'
    
    # fallback
    logger.warning("account status unknown - falling back to 'unknown'")
    return 'unknown'