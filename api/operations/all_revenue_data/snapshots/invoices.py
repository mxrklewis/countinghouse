"""
=====================================================================================
INVOICE SNAPSHOT LAYER
=====================================================================================
Purpose: Extract invoice data with payment timing analysis

Responsibilities:
- Extract invoices by customer
- Calculate payment timing metrics
- Detect overdue invoices
- Dunning attempt tracking
=====================================================================================
"""

from datetime import date, timedelta
from typing import Dict, List, Any
from api.database.initialize import execute_query, logger


# -------------------------------------------------------------------------------------
# SNAPSHOT 1: INVOICES BY CUSTOMER
# -------------------------------------------------------------------------------------

def extract_invoices_by_customer(
    customer_id: str,
    calculation_date: date,
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Extract all invoices for a customer.
    
    Returns:
        List of invoice records with:
        - id (str)
        - customer_id (str)
        - transaction_id (str or None)
        - subscription_id (str or None) - FRAGILE
        - status (str) - draft, open, paid, void, uncollectible
        - total_usd (float) - ALWAYS use USD normalized
        - amount_due_usd (float)
        - amount_paid_usd (float)
        - amount_remaining_usd (float)
        - currency (str)
        - created_at (datetime)
        - paid_at (datetime or None)
        - finalized_at (datetime or None)
        - collection_method (str or None)
        - billing_reason (str or None)
        - attempt_count (int)
        - days_to_payment (int or None) - created_at → paid_at
        - is_overdue (bool)
        - days_overdue (int or None)
    """
    
    try:
        query = """
            SELECT 
                id,
                customer_id,
                transaction_id,
                subscription_id,
                status,
                total,
                total_usd,
                amount_due,
                amount_due_usd,
                amount_paid,
                amount_paid_usd,
                amount_remaining,
                amount_remaining_usd,
                currency,
                created_at,
                paid_at,
                finalized_at,
                collection_method,
                billing_reason,
                attempt_count
            FROM invoices
            WHERE customer_id = :customer_id
            ORDER BY created_at DESC
        """
        
        result = execute_query(query, {"customer_id": customer_id})
        
        invoices = []
        for row in result:
            invoice = {
                'id': str(row[0]),
                'customer_id': str(row[1]),
                'transaction_id': str(row[2]) if row[2] else None,
                'subscription_id': str(row[3]) if row[3] else None,
                'status': str(row[4]) if row[4] else 'unknown',
                'total': float(row[5]) if row[5] is not None else 0.0,
                'total_usd': float(row[6]) if row[6] is not None else 0.0,
                'amount_due': float(row[7]) if row[7] is not None else 0.0,
                'amount_due_usd': float(row[8]) if row[8] is not None else 0.0,
                'amount_paid': float(row[9]) if row[9] is not None else 0.0,
                'amount_paid_usd': float(row[10]) if row[10] is not None else 0.0,
                'amount_remaining': float(row[11]) if row[11] is not None else 0.0,
                'amount_remaining_usd': float(row[12]) if row[12] is not None else 0.0,
                'currency': str(row[13]) if row[13] else 'USD',
                'created_at': row[14],
                'paid_at': row[15],
                'finalized_at': row[16],
                'collection_method': str(row[17]) if row[17] else None,
                'billing_reason': str(row[18]) if row[18] else None,
                'attempt_count': int(row[19]) if row[19] is not None else 0
            }
            
            # Calculate days to payment
            if invoice['paid_at'] and invoice['created_at']:
                days_to_payment = (invoice['paid_at'] - invoice['created_at']).days
            else:
                days_to_payment = None
            
            invoice['days_to_payment'] = days_to_payment
            
            # Calculate overdue status
            overdue_info = calculate_overdue_status(invoice, calculation_date)
            invoice['is_overdue'] = overdue_info['is_overdue']
            invoice['days_overdue'] = overdue_info['days_overdue']
            
            invoices.append(invoice)
        
        logger.info(f"Extracted {len(invoices)} invoices for customer {customer_id}")
        return invoices
    
    except Exception as e:
        logger.error(f"Error extracting invoices for customer {customer_id}: {str(e)}")
        return []


# -------------------------------------------------------------------------------------
# CALCULATION: OVERDUE STATUS
# -------------------------------------------------------------------------------------

def calculate_overdue_status(
    invoice: Dict,
    calculation_date: date
) -> Dict[str, Any]:
    """
    Determine if invoice is overdue.
    
    Overdue = status is 'open' and created_at + grace period < calculation_date
    
    Returns:
        Dict with:
        - is_overdue (bool)
        - days_overdue (int or None)
    """
    # Only open invoices can be overdue
    if invoice['status'] != 'open':
        return {'is_overdue': False, 'days_overdue': None}
    
    created_date = invoice['created_at'].date()
    
    # Grace period (7 days)
    grace_period_days = 7
    due_date = created_date + timedelta(days=grace_period_days)
    
    if calculation_date > due_date:
        days_overdue = (calculation_date - due_date).days
        return {'is_overdue': True, 'days_overdue': days_overdue}
    else:
        return {'is_overdue': False, 'days_overdue': None}


# -------------------------------------------------------------------------------------
# SNAPSHOT 2: OPEN/OVERDUE INVOICES
# -------------------------------------------------------------------------------------

def extract_open_overdue_invoices(
    customer_id: str,
    calculation_date: date,
    config: Dict
) -> Dict[str, Any]:
    """
    Extract open and overdue invoice metrics.
    
    Returns:
        Dict with:
        - total_invoices (int)
        - open_invoices_count (int)
        - overdue_invoices_count (int)
        - open_amount_usd (float)
        - overdue_amount_usd (float)
        - max_overdue_days (int or None)
        - oldest_overdue_invoice_id (str or None)
    """
    invoices = extract_invoices_by_customer(customer_id, calculation_date, config)
    
    open_invoices = [inv for inv in invoices if inv['status'] == 'open']
    overdue_invoices = [inv for inv in open_invoices if inv['is_overdue']]
    
    open_amount = sum(inv['amount_remaining_usd'] for inv in open_invoices)
    overdue_amount = sum(inv['amount_remaining_usd'] for inv in overdue_invoices)
    
    if overdue_invoices:
        max_overdue = max(overdue_invoices, key=lambda inv: inv['days_overdue'])
        max_overdue_days = max_overdue['days_overdue']
        oldest_overdue_id = max_overdue['id']
    else:
        max_overdue_days = None
        oldest_overdue_id = None
    
    return {
        'total_invoices': len(invoices),
        'open_invoices_count': len(open_invoices),
        'overdue_invoices_count': len(overdue_invoices),
        'open_amount_usd': round(open_amount, 2),
        'overdue_amount_usd': round(overdue_amount, 2),
        'max_overdue_days': max_overdue_days,
        'oldest_overdue_invoice_id': oldest_overdue_id
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 3: PAYMENT TIMING ANALYSIS
# -------------------------------------------------------------------------------------

def extract_payment_timing_metrics(
    invoices: List[Dict]
) -> Dict[str, Any]:
    """
    Analyze payment timing patterns.
    
    Returns:
        Dict with:
        - avg_days_to_payment (float or None)
        - median_days_to_payment (float or None)
        - min_days_to_payment (int or None)
        - max_days_to_payment (int or None)
        - on_time_payment_rate (float 0-1)
    """
    paid_invoices = [
        inv for inv in invoices 
        if inv['status'] == 'paid' and inv['days_to_payment'] is not None
    ]
    
    if not paid_invoices:
        return {
            'avg_days_to_payment': None,
            'median_days_to_payment': None,
            'min_days_to_payment': None,
            'max_days_to_payment': None,
            'on_time_payment_rate': 0.0
        }
    
    days_to_payment = [inv['days_to_payment'] for inv in paid_invoices]
    
    avg_days = sum(days_to_payment) / len(days_to_payment)
    
    # Calculate median
    sorted_days = sorted(days_to_payment)
    n = len(sorted_days)
    if n % 2 == 0:
        median_days = (sorted_days[n//2 - 1] + sorted_days[n//2]) / 2
    else:
        median_days = sorted_days[n//2]
    
    min_days = min(days_to_payment)
    max_days = max(days_to_payment)
    
    # On-time = paid within 7 days
    on_time_threshold = 7
    on_time_count = sum(1 for days in days_to_payment if days <= on_time_threshold)
    on_time_rate = on_time_count / len(paid_invoices)
    
    return {
        'avg_days_to_payment': round(avg_days, 1),
        'median_days_to_payment': round(median_days, 1),
        'min_days_to_payment': min_days,
        'max_days_to_payment': max_days,
        'on_time_payment_rate': round(on_time_rate, 4)
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 4: DUNNING ANALYSIS
# -------------------------------------------------------------------------------------

def extract_dunning_metrics(
    invoices: List[Dict],
    transactions: List[Dict],
    config: Dict
) -> Dict[str, Any]:
    """
    Analyze dunning effectiveness.
    
    Dunning = retry attempts after failed payment.
    
    Returns:
        Dict with:
        - total_dunning_attempts (int)
        - dunning_recovery_rate (float 0-1 or None)
        - avg_dunning_recovery_days (float or None)
        - failed_with_retries (int)
        - recovered_after_failure (int)
    """
    # Count invoices with multiple attempts (dunning)
    invoices_with_retries = [
        inv for inv in invoices 
        if inv['attempt_count'] > 1
    ]
    
    total_dunning_attempts = sum(inv['attempt_count'] - 1 for inv in invoices_with_retries)
    
    # Recovery = eventually paid after failed attempts
    recovered = [
        inv for inv in invoices_with_retries 
        if inv['status'] == 'paid'
    ]
    
    if invoices_with_retries:
        recovery_rate = len(recovered) / len(invoices_with_retries)
    else:
        recovery_rate = None
    
    # Calculate average recovery time
    if recovered:
        recovery_days = [inv['days_to_payment'] for inv in recovered if inv['days_to_payment']]
        avg_recovery_days = sum(recovery_days) / len(recovery_days) if recovery_days else None
    else:
        avg_recovery_days = None
    
    return {
        'total_dunning_attempts': total_dunning_attempts,
        'dunning_recovery_rate': round(recovery_rate, 4) if recovery_rate is not None else None,
        'avg_dunning_recovery_days': round(avg_recovery_days, 1) if avg_recovery_days else None,
        'failed_with_retries': len(invoices_with_retries),
        'recovered_after_failure': len(recovered)
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 5: INVOICE FULFILLMENT RATE
# -------------------------------------------------------------------------------------

def calculate_invoice_fulfillment_rate(
    invoices: List[Dict]
) -> Dict[str, Any]:
    """
    Calculate invoice fulfillment metrics.
    
    Fulfillment rate = amount_paid / amount_due (across all invoices)
    
    Returns:
        Dict with:
        - total_amount_due_usd (float)
        - total_amount_paid_usd (float)
        - invoice_fulfillment_rate (float 0-1+)
        - fully_paid_invoice_count (int)
        - partially_paid_invoice_count (int)
        - unpaid_invoice_count (int)
    """
    if not invoices:
        return {
            'total_amount_due_usd': 0.0,
            'total_amount_paid_usd': 0.0,
            'invoice_fulfillment_rate': 0.0,
            'fully_paid_invoice_count': 0,
            'partially_paid_invoice_count': 0,
            'unpaid_invoice_count': 0
        }
    
    total_due = sum(inv['amount_due_usd'] for inv in invoices)
    total_paid = sum(inv['amount_paid_usd'] for inv in invoices)
    
    fulfillment_rate = total_paid / total_due if total_due > 0 else 0.0
    
    # Count by payment status
    fully_paid = sum(1 for inv in invoices if inv['status'] == 'paid')
    partially_paid = sum(
        1 for inv in invoices 
        if inv['amount_paid_usd'] > 0 and inv['amount_remaining_usd'] > 0
    )
    unpaid = sum(
        1 for inv in invoices 
        if inv['amount_paid_usd'] == 0 and inv['status'] in ['open', 'draft']
    )
    
    return {
        'total_amount_due_usd': round(total_due, 2),
        'total_amount_paid_usd': round(total_paid, 2),
        'invoice_fulfillment_rate': round(fulfillment_rate, 4),
        'fully_paid_invoice_count': fully_paid,
        'partially_paid_invoice_count': partially_paid,
        'unpaid_invoice_count': unpaid
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 6: BILLING REASON ANALYSIS
# -------------------------------------------------------------------------------------

def extract_billing_reason_distribution(
    invoices: List[Dict]
) -> Dict[str, Any]:
    """
    Analyze invoice billing reasons.
    
    Returns:
        Dict with:
        - billing_reason_counts (Dict[str, int])
        - subscription_cycle_invoices (int)
        - manual_invoices (int)
        - subscription_create_invoices (int)
    """
    if not invoices:
        return {
            'billing_reason_counts': {},
            'subscription_cycle_invoices': 0,
            'manual_invoices': 0,
            'subscription_create_invoices': 0
        }
    
    # Count by billing reason
    reason_counts = {}
    for invoice in invoices:
        reason = invoice['billing_reason'] or 'unknown'
        reason_counts[reason] = reason_counts.get(reason, 0) + 1
    
    return {
        'billing_reason_counts': reason_counts,
        'subscription_cycle_invoices': reason_counts.get('subscription_cycle', 0),
        'manual_invoices': reason_counts.get('manual', 0),
        'subscription_create_invoices': reason_counts.get('subscription_create', 0)
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 7: INVOICE AGE ANALYSIS
# -------------------------------------------------------------------------------------

def calculate_invoice_age_metrics(
    invoices: List[Dict],
    calculation_date: date
) -> Dict[str, Any]:
    """
    Calculate invoice age metrics.
    
    Returns:
        Dict with:
        - avg_invoice_age_days (float)
        - oldest_invoice_age_days (int or None)
        - newest_invoice_age_days (int or None)
        - avg_open_invoice_age_days (float or None)
    """
    if not invoices:
        return {
            'avg_invoice_age_days': 0.0,
            'oldest_invoice_age_days': None,
            'newest_invoice_age_days': None,
            'avg_open_invoice_age_days': None
        }
    
    # Calculate age for all invoices
    invoice_ages = [
        (calculation_date - inv['created_at'].date()).days 
        for inv in invoices
    ]
    
    avg_age = sum(invoice_ages) / len(invoice_ages)
    oldest_age = max(invoice_ages)
    newest_age = min(invoice_ages)
    
    # Calculate age for open invoices only
    open_invoices = [inv for inv in invoices if inv['status'] == 'open']
    if open_invoices:
        open_ages = [
            (calculation_date - inv['created_at'].date()).days 
            for inv in open_invoices
        ]
        avg_open_age = sum(open_ages) / len(open_ages)
    else:
        avg_open_age = None
    
    return {
        'avg_invoice_age_days': round(avg_age, 1),
        'oldest_invoice_age_days': oldest_age,
        'newest_invoice_age_days': newest_age,
        'avg_open_invoice_age_days': round(avg_open_age, 1) if avg_open_age else None
    }