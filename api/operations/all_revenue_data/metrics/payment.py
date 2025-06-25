"""
=====================================================================================
PAYMENT HEALTH METRICS
=====================================================================================
Purpose: Calculate payment reliability and dunning effectiveness


Metrics:
- Payment success rates (30d, 90d, lifetime)
- Payment timing analysis
- Dunning campaign effectiveness
- Payment health composite score
=====================================================================================
"""

from datetime import date
from typing import Dict, List, Any


# -------------------------------------------------------------------------------------
# PAYMENT METRIC 1: SUCCESS RATES
# -------------------------------------------------------------------------------------

def calculate_payment_success_rates(
    transaction_windows: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate payment success rates across multiple time windows.
    
    Returns:
        Dict with:
        - payment_success_rate_30d (float 0-1)
        - payment_success_rate_90d (float 0-1)
        - payment_success_rate_lifetime (float 0-1)
        - total_attempts_30d (int)
        - total_attempts_90d (int)
        - total_attempts_lifetime (int)
    """
    def calc_rate(transactions):
        if not transactions:
            return 0.0, 0
        
        succeeded = sum(1 for t in transactions if t['payment_status'] == 'succeeded')
        total = len(transactions)
        return round(succeeded / total, 4), total
    
    rate_30d, attempts_30d = calc_rate(transaction_windows['last_30_days'])
    rate_90d, attempts_90d = calc_rate(transaction_windows['last_90_days'])
    rate_lifetime, attempts_lifetime = calc_rate(transaction_windows['lifetime'])
    
    return {
        'payment_success_rate_30d': rate_30d,
        'payment_success_rate_90d': rate_90d,
        'payment_success_rate_lifetime': rate_lifetime,
        'total_attempts_30d': attempts_30d,
        'total_attempts_90d': attempts_90d,
        'total_attempts_lifetime': attempts_lifetime
    }


# -------------------------------------------------------------------------------------
# PAYMENT METRIC 2: PAYMENT HEALTH SCORE
# -------------------------------------------------------------------------------------

def calculate_payment_health_score(
    success_rates: Dict,
    payment_timing: Dict,
    failure_analysis: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate composite payment health score (0-100).
    
    Components:
    - Success rate (50 points max)
    - Payment timing (30 points max)
    - Failure pattern (20 points max)
    
    Returns:
        Dict with:
        - payment_health_score (float 0-100)
        - payment_health_classification (str) - excellent, good, fair, poor
    """
    # Component 1: Success rate (50 points)
    success_rate = success_rates['payment_success_rate_90d']  # Use 90d as baseline
    success_points = success_rate * 50
    
    # Component 2: Payment timing (30 points)
    # Faster payment = higher score
    avg_days = payment_timing.get('avg_days_to_payment', 30)
    if avg_days is None:
        timing_points = 15.0  # Neutral if no data
    else:
        if avg_days <= 7:
            timing_points = 30.0  # Excellent
        elif avg_days <= 14:
            timing_points = 20.0  # Good
        elif avg_days <= 30:
            timing_points = 10.0  # Fair
        else:
            timing_points = 0.0   # Poor
    
    # Component 3: Failure pattern (20 points)
    consecutive_failures = failure_analysis['consecutive_failures']
    if consecutive_failures == 0:
        failure_points = 20.0
    elif consecutive_failures == 1:
        failure_points = 15.0
    elif consecutive_failures == 2:
        failure_points = 10.0
    else:
        failure_points = 0.0
    
    # Total score
    health_score = success_points + timing_points + failure_points
    health_score = max(0.0, min(100.0, health_score))
    
    # Classification
    if health_score >= 85:
        classification = 'excellent'
    elif health_score >= 70:
        classification = 'good'
    elif health_score >= 50:
        classification = 'fair'
    else:
        classification = 'poor'
    
    return {
        'payment_health_score': round(health_score, 2),
        'payment_health_classification': classification
    }


# -------------------------------------------------------------------------------------
# PAYMENT METRIC 3: FAILURE ANALYSIS
# -------------------------------------------------------------------------------------

def analyze_payment_failures(
    transactions: List[Dict],
    config: Dict
) -> Dict[str, Any]:
    """
    Analyze payment failure patterns.
    
    Returns:
        Dict with:
        - total_failures_30d (int)
        - total_failures_lifetime (int)
        - most_common_failure_code (str or None)
        - last_failure_date (date or None)
        - failure_rate_classification (str) - acceptable, concerning, critical
    """
    failed_transactions = [
        t for t in transactions 
        if t['payment_status'] == 'failed'
    ]
    
    # Count failures
    failed_30d = [
        t for t in failed_transactions
        if (date.today() - t['transaction_date'].date()).days <= 30
    ]
    
    # Most common failure code
    if failed_transactions:
        failure_codes = [t['failure_code'] for t in failed_transactions if t['failure_code']]
        if failure_codes:
            most_common = max(set(failure_codes), key=failure_codes.count)
        else:
            most_common = None
        
        last_failure = max(failed_transactions, key=lambda t: t['transaction_date'])
        last_failure_date = last_failure['transaction_date'].date()
    else:
        most_common = None
        last_failure_date = None
    
    # Calculate failure rate
    total_transactions = len(transactions)
    if total_transactions > 0:
        failure_rate = len(failed_transactions) / total_transactions
    else:
        failure_rate = 0.0
    
    # Classify failure rate
    thresholds = config.get('transaction_health', {}).get('failure_rate_thresholds', {})
    
    if failure_rate <= thresholds.get('acceptable', 0.05):
        classification = 'acceptable'
    elif failure_rate <= thresholds.get('concerning', 0.15):
        classification = 'concerning'
    else:
        classification = 'critical'
    
    return {
        'total_failures_30d': len(failed_30d),
        'total_failures_lifetime': len(failed_transactions),
        'most_common_failure_code': most_common,
        'last_failure_date': last_failure_date,
        'failure_rate': round(failure_rate, 4),
        'failure_rate_classification': classification
    }


# -------------------------------------------------------------------------------------
# PAYMENT METRIC 4: DUNNING EFFECTIVENESS
# -------------------------------------------------------------------------------------

def calculate_dunning_effectiveness(
    dunning_metrics: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate dunning campaign effectiveness.
    
    Returns:
        Dict with:
        - dunning_recovery_rate (float 0-1 or None)
        - avg_dunning_recovery_days (float or None)
        - total_dunning_attempts (int)
        - dunning_effectiveness_classification (str)
    """
    recovery_rate = dunning_metrics['dunning_recovery_rate']
    avg_recovery_days = dunning_metrics['avg_dunning_recovery_days']
    total_attempts = dunning_metrics['total_dunning_attempts']
    
    # Classify effectiveness
    if recovery_rate is None:
        classification = 'insufficient_data'
    elif recovery_rate >= 0.70:
        classification = 'excellent'
    elif recovery_rate >= 0.50:
        classification = 'good'
    elif recovery_rate >= 0.30:
        classification = 'fair'
    else:
        classification = 'poor'
    
    return {
        'dunning_recovery_rate': recovery_rate,
        'avg_dunning_recovery_days': avg_recovery_days,
        'total_dunning_attempts': total_attempts,
        'dunning_effectiveness_classification': classification
    }


# -------------------------------------------------------------------------------------
# PAYMENT METRIC 5: PAYMENT METHOD HEALTH
# -------------------------------------------------------------------------------------

def analyze_payment_method_health(
    payment_method_dist: Dict,
    card_info: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Analyze payment method reliability.
    
    Returns:
        Dict with:
        - primary_payment_method (str or None)
        - payment_method_diversity_count (int)
        - card_health_status (str) - healthy, expiring_soon, expired, no_card
    """
    primary_method = payment_method_dist['primary_payment_method']
    diversity = payment_method_dist['payment_method_diversity']
    
    # Card health status
    if card_info['card_expired']:
        card_status = 'expired'
    elif card_info['days_until_expiry'] and card_info['days_until_expiry'] <= 30:
        card_status = 'expiring_soon'
    elif card_info['has_card_on_file']:
        card_status = 'healthy'
    else:
        card_status = 'no_card'
    
    return {
        'primary_payment_method': primary_method,
        'payment_method_diversity_count': diversity,
        'card_health_status': card_status
    }


# -------------------------------------------------------------------------------------
# PAYMENT METRIC 6: ON-TIME PAYMENT ANALYSIS
# -------------------------------------------------------------------------------------

def calculate_on_time_payment_metrics(
    payment_timing: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate on-time payment metrics.
    
    On-time = payment within 7 days of invoice creation.
    
    Returns:
        Dict with:
        - on_time_payment_rate (float 0-1)
        - avg_days_to_payment (float or None)
        - median_days_to_payment (float or None)
        - longest_payment_delay_days (int or None)
    """
    return {
        'on_time_payment_rate': payment_timing.get('on_time_payment_rate', 0.0),
        'avg_days_to_payment': payment_timing.get('avg_days_to_payment'),
        'median_days_to_payment': payment_timing.get('median_days_to_payment'),
        'longest_payment_delay_days': payment_timing.get('max_days_to_payment')
    }