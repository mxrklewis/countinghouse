"""
=====================================================================================
SUBSCRIPTION SNAPSHOT LAYER
=====================================================================================
Purpose: Extract subscription data with MRR/ARR calculations
Version: 1.0.0
Last Updated: 2025-12-20

Responsibilities:
- Extract subscriptions by customer
- Calculate MRR/ARR (normalized to monthly)
- Detect cancellation signals
- NO business logic - data + basic calculations only
=====================================================================================
"""

from datetime import date, datetime
from typing import Dict, List, Any
from zoneinfo import ZoneInfo
from api.database.initialize import execute_query, logger


# -------------------------------------------------------------------------------------
# SNAPSHOT 1: SUBSCRIPTIONS BY CUSTOMER
# -------------------------------------------------------------------------------------

def extract_subscriptions_by_customer(
    customer_id: str,
    calculation_date: date,
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Extract all subscriptions for a customer.
    
    Returns:
        List of subscription records with:
        - id (str)
        - customer_id (str)
        - status (str) - active, canceled, past_due, trialing, paused
        - current_period_start (datetime)
        - current_period_end (datetime)
        - cancel_at (datetime or None)
        - clicked_canceled_at (datetime or None)
        - ended_at (datetime or None)
        - trial_start (datetime or None)
        - trial_end (datetime or None)
        - billing_period (str) - monthly, annual
        - plan_amount_usd (float) - ALWAYS use USD normalized
        - plan_amount (float) - Original currency
        - currency (str)
        - quantity (int)
        - created_at (datetime)
        - mrr_usd (float) - Calculated monthly recurring revenue
        - arr_usd (float) - Annual recurring revenue
    """
    
    try:
        query = """
            SELECT 
                id,
                customer_id,
                status,
                current_period_start,
                current_period_end,
                cancel_at,
                clicked_canceled_at,
                ended_at,
                trial_start,
                trial_end,
                billing_period,
                plan_amount,
                plan_amount_usd,
                currency,
                quantity,
                created_at,
                updated_at
            FROM subscriptions
            WHERE customer_id = :customer_id
            ORDER BY created_at DESC
        """
        
        result = execute_query(query, {"customer_id": customer_id})
        
        subscriptions = []
        mrr_config = config.get('mrr_calculation', {})
        
        for row in result:
            subscription = {
                'id': str(row[0]),
                'customer_id': str(row[1]),
                'status': str(row[2]) if row[2] else 'unknown',
                'current_period_start': row[3],  # Already timezone-aware
                'current_period_end': row[4],
                'cancel_at': row[5],
                'clicked_canceled_at': row[6],
                'ended_at': row[7],
                'trial_start': row[8],
                'trial_end': row[9],
                'billing_period': str(row[10]) if row[10] else 'monthly',
                'plan_amount': float(row[11]) if row[11] is not None else 0.0,
                'plan_amount_usd': float(row[12]) if row[12] is not None else 0.0,
                'currency': str(row[13]) if row[13] else 'USD',
                'quantity': int(row[14]) if row[14] is not None else 1,
                'created_at': row[15],
                'updated_at': row[16]
            }
            
            # Calculate MRR and ARR
            mrr_arr = calculate_mrr_arr(subscription, mrr_config)
            subscription['mrr_usd'] = mrr_arr['mrr_usd']
            subscription['arr_usd'] = mrr_arr['arr_usd']
            
            subscriptions.append(subscription)
        
        logger.info(f"Extracted {len(subscriptions)} subscriptions for customer {customer_id}")
        return subscriptions
    
    except Exception as e:
        logger.error(f"Error extracting subscriptions for customer {customer_id}: {str(e)}")
        return []


# -------------------------------------------------------------------------------------
# CALCULATION: MRR & ARR
# -------------------------------------------------------------------------------------

def calculate_mrr_arr(
    subscription: Dict,
    config: Dict
) -> Dict[str, float]:
    """
    Calculate Monthly Recurring Revenue (MRR) and Annual Recurring Revenue (ARR).
    
    Normalization rules:
    - Monthly: MRR = plan_amount_usd * quantity
    - Annual: MRR = (plan_amount_usd / 12) * quantity
    - ARR = MRR * 12
    
    Returns:
        Dict with:
        - mrr_usd (float)
        - arr_usd (float)
    """
    plan_amount_usd = subscription['plan_amount_usd']
    quantity = subscription['quantity']
    billing_period = subscription['billing_period'].lower()
    
    # Get normalization rules from config
    normalization = config.get('billing_period_normalization', {
        'monthly': 1.0,
        'annual': 0.08333  # 1/12
    })
    
    # Calculate MRR
    if billing_period == 'annual':
        mrr_usd = plan_amount_usd * normalization['annual'] * quantity
    else:  # Default to monthly
        mrr_usd = plan_amount_usd * normalization['monthly'] * quantity
    
    # Calculate ARR
    arr_usd = mrr_usd * 12
    
    return {
        'mrr_usd': round(mrr_usd, 2),
        'arr_usd': round(arr_usd, 2)
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 2: ACTIVE SUBSCRIPTIONS
# -------------------------------------------------------------------------------------

def extract_active_subscriptions(
    customer_id: str,
    calculation_date: date,
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Extract only active subscriptions for a customer.
    
    Active = status in ('active', 'trialing')
    
    Returns:
        List of active subscription records
    """
    all_subscriptions = extract_subscriptions_by_customer(customer_id, calculation_date, config)
    
    active_statuses = ['active', 'trialing']
    active_subs = [
        sub for sub in all_subscriptions 
        if sub['status'] in active_statuses
    ]
    
    return active_subs


# -------------------------------------------------------------------------------------
# SNAPSHOT 3: CANCELLATION SIGNALS
# -------------------------------------------------------------------------------------

def extract_cancellation_signals(
    subscriptions: List[Dict],
    calculation_date: date
) -> Dict[str, Any]:
    """
    Extract cancellation-related signals from subscriptions.
    
    Returns:
        Dict with:
        - has_cancellation_pending (bool)
        - cancel_at_date (date or None)
        - days_until_cancellation (int or None)
        - clicked_canceled_at (datetime or None)
        - days_since_cancel_clicked (int or None)
        - is_silent_churn (bool) - canceled but not ended yet
        - silent_churn_days_remaining (int or None)
    """
    # Check all subscriptions for cancellation signals
    has_cancellation = False
    cancel_at_date = None
    days_until_cancel = None
    clicked_canceled = None
    days_since_clicked = None
    is_silent_churn = False
    silent_churn_days = None
    
    for sub in subscriptions:
        # Cancellation scheduled
        if sub['cancel_at']:
            has_cancellation = True
            cancel_at_date = sub['cancel_at'].date() if isinstance(sub['cancel_at'], datetime) else sub['cancel_at']
            days_until_cancel = (cancel_at_date - calculation_date).days
        
        # User clicked cancel
        if sub['clicked_canceled_at']:
            clicked_canceled = sub['clicked_canceled_at']
            days_since_clicked = (datetime.now(ZoneInfo('UTC')) - clicked_canceled).days
        
        # Silent churn detection: canceled but not ended yet
        if (sub['status'] == 'canceled' and 
            sub['ended_at'] is None and 
            sub['cancel_at'] and
            sub.get('cancel_at') and (
                (sub['cancel_at'].date() if isinstance(sub['cancel_at'], datetime) else sub['cancel_at']) 
                > calculation_date
            )):
            
            is_silent_churn = True
            cancel_date = sub['cancel_at'].date() if isinstance(sub['cancel_at'], datetime) else sub['cancel_at']
            silent_churn_days = (cancel_date - calculation_date).days
    
    return {
        'has_cancellation_pending': has_cancellation,
        'cancel_at_date': cancel_at_date,
        'days_until_cancellation': days_until_cancel,
        'clicked_canceled_at': clicked_canceled,
        'days_since_cancel_clicked': days_since_clicked,
        'is_silent_churn': is_silent_churn,
        'silent_churn_days_remaining': silent_churn_days
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 4: TRIAL STATUS
# -------------------------------------------------------------------------------------

def extract_trial_status(
    subscriptions: List[Dict],
    calculation_date: date
) -> Dict[str, Any]:
    """
    Extract trial-related information.
    
    Returns:
        Dict with:
        - is_in_trial (bool)
        - trial_end_date (date or None)
        - days_until_trial_end (int or None)
        - has_trial_subscriptions (bool)
    """
    is_in_trial = False
    trial_end_date = None
    days_until_trial_end = None
    has_trial_subs = False
    
    for sub in subscriptions:
        if sub['status'] == 'trialing':
            is_in_trial = True
            has_trial_subs = True
            
            if sub['trial_end']:
                trial_end_date = sub['trial_end'].date() if isinstance(sub['trial_end'], datetime) else sub['trial_end']
                days_until_trial_end = (trial_end_date - calculation_date).days
                break  # Use first trial subscription
    
    return {
        'is_in_trial': is_in_trial,
        'trial_end_date': trial_end_date,
        'days_until_trial_end': days_until_trial_end,
        'has_trial_subscriptions': has_trial_subs
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 5: SUBSCRIPTION TENURE
# -------------------------------------------------------------------------------------

