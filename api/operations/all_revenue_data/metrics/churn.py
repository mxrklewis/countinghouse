"""
=====================================================================================
CHURN RISK METRICS
=====================================================================================
Purpose: Calculate composite churn risk scores from multiple signals


Churn Risk Components (weighted):
1. Payment Failures (30%)
2. Card Expiry (15%)
3. Cancellation Pending (40%)
4. Subscription Status (10%)
5. Engagement Decline (5%)

Final Score: 0-100 (higher = more risk)
=====================================================================================
"""

from typing import Dict, Any



# -------------------------------------------------------------------------------------
# CHURN METRIC 1: PAYMENT FAILURE RISK SCORE
# -------------------------------------------------------------------------------------

def calculate_payment_failure_risk(
    payment_patterns: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate churn risk from payment failures.
    
    Signals:
    - Consecutive failures (3+ = critical)
    - Total failures in 30 days
    - Days since last failure (decay over time)
    
    Returns:
        Dict with:
        - payment_failure_risk_score (float 0-30)
        - consecutive_payment_failures (int)
        - total_failed_payments_30d (int)
        - days_since_last_failed_payment (int or None)
    """
    
    failure_cfg = config['churn_risk_scoring']['payment_failures']
    
    consecutive_failures = payment_patterns['consecutive_failures']
    total_failures = payment_patterns['failed_transactions']
    days_since_failed = payment_patterns['days_since_last_failed']
    

    # Base score from consecutive failures
    if consecutive_failures >= failure_cfg['consecutive_failures_critical']:
        base_score = 30.0  # Critical - max score
    elif consecutive_failures >= failure_cfg['consecutive_failures_high']:
        base_score = 20.0  # High
    elif consecutive_failures == 1:
        base_score = 10.0  # Medium
    else:
        base_score = 0.0
    

    # Decay over time (reduce score if failures were long ago)
    if days_since_failed and days_since_failed > failure_cfg['days_since_failure_decay']:
        decay_factor = 0.5
        base_score *= decay_factor
    

    return {
        'payment_failure_risk_score': round(base_score, 2),
        'consecutive_payment_failures': consecutive_failures,
        'total_failed_payments_30d': total_failures,
        'days_since_last_failed_payment': days_since_failed
    }


# -------------------------------------------------------------------------------------
# CHURN METRIC 2: CARD EXPIRY RISK SCORE
# -------------------------------------------------------------------------------------

def calculate_card_expiry_risk(
    card_info: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate churn risk from card expiry.
    
    Signals:
    - Card expired (max risk)
    - < 30 days until expiry (critical)
    - < 60 days until expiry (warning)
    
    Returns:
        Dict with:
        - card_expiry_risk_score (float 0-15)
        - days_until_card_expiry (int or None)
        - card_expired (bool)
    """

    expiry_cfg = config['churn_risk_scoring']['card_expiry']
    
    days_until = card_info['days_until_expiry']
    card_expired = card_info['card_expired']
    
    
    if card_expired:
        risk_score = 15.0  # Max
    elif days_until is not None:
        if days_until <= expiry_cfg['critical_days']:
            risk_score = 15.0  # Critical
        elif days_until <= expiry_cfg['warning_days']:
            risk_score = 10.0  # Warning
        else:
            risk_score = 0.0
    else:
        risk_score = 0.0  # No card on file
    
    return {
        'card_expiry_risk_score': round(risk_score, 2),
        'days_until_card_expiry': days_until,
        'card_expired': card_expired
    }


# -------------------------------------------------------------------------------------
# CHURN METRIC 3: CANCELLATION PENDING RISK SCORE
# -------------------------------------------------------------------------------------

def calculate_cancellation_pending_risk(
    cancellation_signals: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate churn risk from cancellation signals.
    
    This is the HIGHEST weighted component (40%).
    
    Signals:
    - cancel_at is set (scheduled cancellation)
    - clicked_canceled_at is set (user initiated cancel)
    - Days until cancellation (urgency)
    
    Returns:
        Dict with:
        - cancellation_pending_risk_score (float 0-40)
        - has_cancellation_pending (bool)
        - days_until_cancellation (int or None)
        - days_since_cancel_clicked (int or None)
    """
    cancel_cfg = config['churn_risk_scoring']['cancellation_pending']
    
    has_cancel_at = cancellation_signals['cancel_at_date'] is not None
    has_clicked_cancel = cancellation_signals['clicked_canceled_at'] is not None
    days_until = cancellation_signals['days_until_cancellation']
    
    risk_score = 0.0
    
    # Base score from cancellation presence
    if has_cancel_at:
        risk_score += cancel_cfg['has_cancel_at']  # 40 points
    elif has_clicked_cancel:
        risk_score += cancel_cfg['has_clicked_cancel']  # 30 points
    
    # Urgency multiplier (if canceling soon)
    if days_until is not None and days_until <= cancel_cfg['days_until_cancel_urgency']:
        # Already at max, no additional points needed
        pass
    
    return {
        'cancellation_pending_risk_score': round(risk_score, 2),
        'has_cancellation_pending': has_cancel_at or has_clicked_cancel,
        'days_until_cancellation': days_until,
        'days_since_cancel_clicked': cancellation_signals['days_since_cancel_clicked']
    }


# -------------------------------------------------------------------------------------
# CHURN METRIC 4: SUBSCRIPTION STATUS RISK SCORE
# -------------------------------------------------------------------------------------

def calculate_subscription_status_risk(
    subscription_summary: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate churn risk from subscription status.
    
    Signals:
    - past_due status (high risk)
    - paused status (medium risk)
    - canceled status (already churned)
    
    Returns:
        Dict with:
        - subscription_status_risk_score (float 0-10)
        - subscription_past_due (bool)
        - subscription_paused (bool)
    """
    primary_status = subscription_summary['primary_status']
    
    risk_score = 0.0
    past_due = False
    paused = False
    
    if primary_status == 'past_due':
        risk_score = 10.0  # Max for this component
        past_due = True
    elif primary_status == 'paused':
        risk_score = 5.0
        paused = True
    elif primary_status == 'canceled':
        risk_score = 10.0  # Already churned
    
    return {
        'subscription_status_risk_score': round(risk_score, 2),
        'subscription_past_due': past_due,
        'subscription_paused': paused
    }


# -------------------------------------------------------------------------------------
# CHURN METRIC 5: SILENT CHURN DETECTION
# -------------------------------------------------------------------------------------

def detect_silent_churn(
    cancellation_signals: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Detect silent churn: canceled but subscription hasn't ended yet.
    
    Critical window: < 7 days until end
    Warning window: < 30 days until end
    
    Returns:
        Dict with:
        - is_silent_churn (bool)
        - silent_churn_days_remaining (int or None)
        - silent_churn_alert_level (str) - critical, warning, none
    """
    alert_thresholds = config['silent_churn']['alert_thresholds']
    
    is_silent_churn = cancellation_signals['is_silent_churn']
    days_remaining = cancellation_signals['silent_churn_days_remaining']
    
    if not is_silent_churn:
        return {
            'is_silent_churn': False,
            'silent_churn_days_remaining': None,
            'silent_churn_alert_level': 'none'
        }
    
    # Determine alert level
    if days_remaining <= alert_thresholds['critical']:
        alert_level = 'critical'
    elif days_remaining <= alert_thresholds['warning']:
        alert_level = 'warning'
    else:
        alert_level = 'none'
    
    return {
        'is_silent_churn': True,
        'silent_churn_days_remaining': days_remaining,
        'silent_churn_alert_level': alert_level
    }


# -------------------------------------------------------------------------------------
# CHURN METRIC 6: TRIAL CONVERSION RISK
# -------------------------------------------------------------------------------------

def calculate_trial_conversion_risk(
    trial_status: Dict,
    payment_patterns: Dict,
    card_info: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate risk of trial not converting to paid.
    
    Risk factors:
    - No payment method on file (50 points)
    - No successful transactions (30 points)
    - Low engagement (20 points) - placeholder for now
    
    Only applies if is_in_trial = True
    
    Returns:
        Dict with:
        - is_in_trial (bool)
        - trial_conversion_risk_score (float 0-100 or None)
        - days_until_trial_end (int or None)
    """
    if not trial_status['is_in_trial']:
        return {
            'is_in_trial': False,
            'trial_conversion_risk_score': None,
            'days_until_trial_end': None
        }
    
    days_until_end = trial_status['days_until_trial_end']
    risk_factors = config['trial_conversion']['risk_factors']
    
    risk_score = 0.0
    
    # No payment method
    if not card_info['has_card_on_file']:
        risk_score += risk_factors['no_payment_method']
    
    # No successful transactions (no usage)
    if payment_patterns['succeeded_transactions'] == 0:
        risk_score += risk_factors['no_transactions']
    
    # TODO: Add engagement signals when available
    # if low_engagement:
    #     risk_score += risk_factors['low_engagement']
    
    return {
        'is_in_trial': True,
        'trial_conversion_risk_score': round(risk_score, 2),
        'days_until_trial_end': days_until_end
    }


# -------------------------------------------------------------------------------------
# CHURN METRIC 7: COMPOSITE CHURN RISK SCORE
# -------------------------------------------------------------------------------------

def calculate_composite_churn_risk(
    payment_failure_risk: Dict,
    card_expiry_risk: Dict,
    cancellation_pending_risk: Dict,
    subscription_status_risk: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate final composite churn risk score (0-100).
    
    Weighted components:
    - Payment failures: 30%
    - Card expiry: 15%
    - Cancellation pending: 40%
    - Subscription status: 10%
    - Engagement decline: 5% (placeholder)
    
    Returns:
        Dict with:
        - churn_risk_score (float 0-100)
        - churn_risk_classification (str) - low, medium, high, critical
    """
    weights = config['churn_risk_scoring']['weights']
    
    # Sum weighted components
    churn_risk_score = (
        payment_failure_risk['payment_failure_risk_score'] +
        card_expiry_risk['card_expiry_risk_score'] +
        cancellation_pending_risk['cancellation_pending_risk_score'] +
        subscription_status_risk['subscription_status_risk_score']
        # TODO: Add engagement_decline when available
    )
    
    # Clamp to 0-100
    churn_risk_score = max(0.0, min(100.0, churn_risk_score))
    
    # Classify risk level
    classification_cfg = config['churn_risk_scoring']['classification']
    
    if churn_risk_score >= classification_cfg['critical']:
        classification = 'critical'
    elif churn_risk_score >= classification_cfg['high']:
        classification = 'high'
    elif churn_risk_score >= classification_cfg['medium']:
        classification = 'medium'
    else:
        classification = 'low'
    
    return {
        'churn_risk_score': round(churn_risk_score, 2),
        'churn_risk_classification': classification
    }


# -------------------------------------------------------------------------------------
# CHURN METRIC 8: INVOICE/DUNNING SIGNALS
# -------------------------------------------------------------------------------------

def calculate_invoice_dunning_risk(
    invoice_metrics: Dict,
    dunning_metrics: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate churn risk from invoice and dunning signals.
    
    Returns:
        Dict with:
        - overdue_invoice_count (int)
        - overdue_amount_usd (float)
        - max_overdue_days (int or None)
        - dunning_attempt_count (int)
        - dunning_recovery_rate (float or None)
    """
    return {
        'overdue_invoice_count': invoice_metrics['overdue_invoices_count'],
        'overdue_amount_usd': invoice_metrics['overdue_amount_usd'],
        'max_overdue_days': invoice_metrics['max_overdue_days'],
        'dunning_attempt_count': dunning_metrics['total_dunning_attempts'],
        'dunning_recovery_rate': dunning_metrics['dunning_recovery_rate']
    }