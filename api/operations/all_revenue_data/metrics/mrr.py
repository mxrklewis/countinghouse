"""
=====================================================================================
MRR & REVENUE HEALTH METRICS
=====================================================================================
Purpose: Calculate MRR, ARR, revenue health, and growth metrics
Version: 1.0.0
Last Updated: 2025-12-20

Metrics:
- Current MRR/ARR
- Revenue totals (30d, 90d, lifetime)
- Revenue health composite score
- Revenue momentum classification
=====================================================================================
"""

from datetime import date
from typing import Dict, List, Any


# -------------------------------------------------------------------------------------
# MRR METRIC 1: REVENUE HEALTH SCORE
# -------------------------------------------------------------------------------------

def calculate_revenue_health_score(
    mrr_arr: Dict,
    revenue_totals: Dict,
    subscription_status: Dict,
    payment_health: Dict,
    config: Dict
) -> Dict[str, Any]:
    """
    Calculate composite revenue health score (0-100).
    
    Components:
    - Active subscription presence (30 points)
    - Payment reliability (30 points)
    - Revenue consistency (20 points)
    - Subscription tenure (20 points)
    
    Returns:
        Dict with:
        - revenue_health_score (float 0-100)
        - revenue_health_classification (str) - healthy, stable, at_risk, critical
    """
    score = 0.0
    
    # Component 1: Active subscription (30 points)
    has_active = subscription_status.get('active_count', 0) > 0
    if has_active:
        score += 30.0
    
    # Component 2: Payment reliability (30 points)
    payment_score = payment_health.get('payment_health_score', 0)
    score += (payment_score / 100) * 30
    
    # Component 3: Revenue consistency (20 points)
    # Has revenue in last 30 days
    revenue_30d = revenue_totals.get('total_revenue_30d_usd', 0)
    if revenue_30d > 0:
        score += 20.0
    
    # Component 4: Subscription tenure (20 points)
    tenure_days = subscription_status.get('subscription_tenure_days', 0)
    if tenure_days >= 365:
        score += 20.0  # Long-term customer
    elif tenure_days >= 180:
        score += 15.0
    elif tenure_days >= 90:
        score += 10.0
    elif tenure_days >= 30:
        score += 5.0
    
    # Clamp
    score = max(0.0, min(100.0, score))
    
    # Classification
    if score >= 80:
        classification = 'healthy'
    elif score >= 60:
        classification = 'stable'
    elif score >= 40:
        classification = 'at_risk'
    else:
        classification = 'critical'
    
    return {
        'revenue_health_score': round(score, 2),
        'revenue_health_classification': classification
    }


# -------------------------------------------------------------------------------------
# MRR METRIC 2: REVENUE MOMENTUM
# -------------------------------------------------------------------------------------

def calculate_revenue_momentum(
    revenue_totals: Dict,
    config: Dict
) -> str:
    """
    Classify revenue momentum by comparing recent vs historical revenue.
    
    Momentum types:
    - accelerating: 30d revenue > 90d average
    - stable: 30d revenue ≈ 90d average
    - declining: 30d revenue < 90d average
    - churning: No revenue in 30d
    
    Returns:
        str - momentum classification
    """
    revenue_30d = revenue_totals.get('total_revenue_30d_usd', 0)
    revenue_90d = revenue_totals.get('total_revenue_90d_usd', 0)
    
    if revenue_30d == 0:
        return 'churning'
    
    # Calculate 90-day daily average
    daily_avg_90d = revenue_90d / 90 if revenue_90d > 0 else 0
    
    # Calculate 30-day daily average
    daily_avg_30d = revenue_30d / 30
    
    if daily_avg_90d == 0:
        # New customer, use 30d as baseline
        if revenue_30d > 0:
            return 'stable'
        else:
            return 'churning'
    
    # Compare momentum
    ratio = daily_avg_30d / daily_avg_90d
    
    if ratio >= 1.2:
        return 'accelerating'
    elif ratio >= 0.8:
        return 'stable'
    else:
        return 'declining'


# -------------------------------------------------------------------------------------
# MRR METRIC 3: SUFFICIENT TRANSACTION HISTORY
# -------------------------------------------------------------------------------------

def check_sufficient_transaction_history(
    transactions: List[Dict],
    subscription_tenure: Dict,
    config: Dict
) -> bool:
    """
    Determine if customer has sufficient transaction history for reliable metrics.
    
    Criteria:
    - At least 3 transactions
    - At least 30 days active
    
    Returns:
        Boolean
    """
    criteria = config.get('data_quality', {}).get('sufficient_transaction_history', {})
    
    min_transactions = criteria.get('min_transactions', 3)
    min_days_active = criteria.get('min_days_active', 30)
    
    has_enough_transactions = len(transactions) >= min_transactions
    has_enough_tenure = subscription_tenure.get('subscription_tenure_days', 0) >= min_days_active
    
    return has_enough_transactions and has_enough_tenure


# -------------------------------------------------------------------------------------
# MRR METRIC 4: AVERAGE TRANSACTION VALUE
# -------------------------------------------------------------------------------------

def calculate_avg_transaction_value(
    transactions: List[Dict]
) -> float:
    """
    Calculate average transaction value from succeeded transactions.
    
    Returns:
        Float - average amount in USD
    """
    succeeded = [
        t for t in transactions 
        if t['payment_status'] == 'succeeded'
    ]
    
    if not succeeded:
        return 0.0
    
    total_value = sum(t['transaction_amount_usd'] for t in succeeded)
    avg_value = total_value / len(succeeded)
    
    return round(avg_value, 2)


# -------------------------------------------------------------------------------------
# MRR METRIC 5: REVENUE WINDOWS
# -------------------------------------------------------------------------------------

def calculate_revenue_windows(
    transaction_windows: Dict
) -> Dict[str, float]:
    """
    Calculate total revenue across multiple time windows.
    
    Returns:
        Dict with:
        - total_revenue_30d_usd (float)
        - total_revenue_90d_usd (float)
        - total_revenue_lifetime_usd (float)
    """
    def sum_revenue(transactions):
        return sum(
            t['transaction_amount_usd'] 
            for t in transactions 
            if t['payment_status'] == 'succeeded'
        )
    
    return {
        'total_revenue_30d_usd': round(sum_revenue(transaction_windows['last_30_days']), 2),
        'total_revenue_90d_usd': round(sum_revenue(transaction_windows['last_90_days']), 2),
        'total_revenue_lifetime_usd': round(sum_revenue(transaction_windows['lifetime']), 2)
    }


# -------------------------------------------------------------------------------------
# MRR METRIC 6: TRANSACTION COUNT WINDOWS
# -------------------------------------------------------------------------------------

def calculate_transaction_count_windows(
    transaction_windows: Dict
) -> Dict[str, int]:
    """
    Count transactions across time windows.
    
    Returns:
        Dict with:
        - transaction_count_30d (int)
        - transaction_count_lifetime (int)
    """
    return {
        'transaction_count_30d': len(transaction_windows['last_30_days']),
        'transaction_count_lifetime': len(transaction_windows['lifetime'])
    }


# -------------------------------------------------------------------------------------
# MRR METRIC 7: PRIMARY SUBSCRIPTION INFO
# -------------------------------------------------------------------------------------

def extract_primary_subscription_info(
    subscriptions: List[Dict]
) -> Dict[str, Any]:
    """
    Extract info from primary (most recent) active subscription.
    
    Returns:
        Dict with:
        - primary_subscription_status (str or None)
        - primary_billing_period (str or None)
        - active_subscription_count (int)
        - has_active_subscription (bool)
        - has_multiple_subscriptions (bool)
    """
    active_subs = [
        sub for sub in subscriptions 
        if sub['status'] in ['active', 'trialing']
    ]
    
    if not active_subs:
        return {
            'primary_subscription_status': None,
            'primary_billing_period': None,
            'active_subscription_count': 0,
            'has_active_subscription': False,
            'has_multiple_subscriptions': False
        }
    
    # Primary = most recent active subscription
    primary = active_subs[0]  # Already sorted DESC by created_at
    
    return {
        'primary_subscription_status': primary['status'],
        'primary_billing_period': primary['billing_period'],
        'active_subscription_count': len(active_subs),
        'has_active_subscription': True,
        'has_multiple_subscriptions': len(active_subs) > 1
    }