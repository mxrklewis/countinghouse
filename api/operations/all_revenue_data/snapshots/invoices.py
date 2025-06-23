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


