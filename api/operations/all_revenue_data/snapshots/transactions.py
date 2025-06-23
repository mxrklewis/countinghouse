"""
=====================================================================================
TRANSACTION SNAPSHOT LAYER
=====================================================================================
Purpose: Extract transaction data with proper attribution

Responsibilities:
- Extract transactions by customer
- Parse card expiry dates
- Calculate payment success rates
- NO business logic - pure data retrieval

NOTE: PostgreSQL handles timezone conversions automatically for timestamptz.
We only add timezone when building date boundaries for queries.
=====================================================================================
"""

from datetime import date, datetime, timedelta, time
from typing import Dict, List, Any, Optional
from zoneinfo import ZoneInfo
from api.database.initialize import execute_query, logger


# -------------------------------------------------------------------------------------
# SNAPSHOT 1: TRANSACTIONS BY CUSTOMER
# -------------------------------------------------------------------------------------

def extract_transactions_by_customer(
    customer_id: str,
    calculation_date: date,
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Extract all transactions for a customer up to calculation_date.
    
    Returns:
        List of transaction records with:
        - id (str)
        - customer_id (str)
        - account_id (str)
        - transaction_amount_usd (float) - ALWAYS use USD normalized
        - transaction_amount (float) - Original currency
        - currency (str)
        - transaction_date (datetime) - timezone-aware from PostgreSQL
        - payment_status (str) - succeeded, failed, pending, refunded
        - transaction_type (str) - subscription, one-time
        - payment_method (str or None)
        - card_expiry (str or None) - MM/YY format
        - subscription_id (str or None) - FRAGILE
        - invoice_id (str or None) - FRAGILE
        - failure_code (str or None)
        - failure_message (str or None)
    """
    
    try:
        # Build cutoff: end of calculation_date in UTC
        cutoff_datetime = datetime.combine(
            calculation_date,
            time.max
        ).replace(tzinfo=ZoneInfo('UTC'))
        
        query = """
            SELECT 
                id,
                customer_id,
                account_id,
                opportunity_id,
                transaction_amount,
                transaction_amount_usd,
                currency,
                transaction_date,
                payment_status,
                transaction_type,
                payment_method,
                card_expiry,
                subscription_id,
                invoice_id,
                failure_code,
                failure_message
            FROM revenue_transactions
            WHERE customer_id = :customer_id
              AND transaction_date <= :cutoff_datetime
            ORDER BY transaction_date DESC
        """
        
        result = execute_query(query, {
            "customer_id": customer_id,
            "cutoff_datetime": cutoff_datetime
        })
        
        transactions = []
        for row in result:
            transactions.append({
                'transaction_id': str(row[0]),
                'customer_id': str(row[1]),
                'account_id': str(row[2]) if row[2] else None,
                'opportunity_id': str(row[3]) if row[3] else None,
                'transaction_amount': float(row[4]) if row[4] is not None else 0.0,
                'transaction_amount_usd': float(row[5]) if row[5] is not None else 0.0,
                'currency': str(row[6]) if row[6] else 'USD',
                'transaction_date': row[7],  # Already timezone-aware from PostgreSQL
                'payment_status': str(row[8]) if row[8] else 'unknown',
                'transaction_type': str(row[9]) if row[9] else 'one-time',
                'payment_method': str(row[10]) if row[10] else None,
                'card_expiry': str(row[11]) if row[11] else None,
                'subscription_id': str(row[12]) if row[12] else None,
                'invoice_id': str(row[13]) if row[13] else None,
                'failure_code': str(row[14]) if row[14] else None,
                'failure_message': str(row[15]) if row[15] else None
            })
        
        logger.info(f"Extracted {len(transactions)} transactions for customer {customer_id}")
        return transactions
    
    except Exception as e:
        logger.error(f"Error extracting transactions for customer {customer_id}: {str(e)}")
        return []


# -------------------------------------------------------------------------------------
# SNAPSHOT 2: TRANSACTION WINDOWS (7d, 30d, 90d, lifetime)
# -------------------------------------------------------------------------------------

def extract_transaction_windows(
    customer_id: str,
    calculation_date: date,
    config: Dict
) -> Dict[str, List[Dict]]:
    """
    Extract transactions grouped by time windows.
    
    Returns:
        Dict with keys:
        - last_7_days: List of transactions
        - last_30_days: List of transactions
        - last_90_days: List of transactions
        - lifetime: All transactions
    """
    
    # Get all transactions
    all_transactions = extract_transactions_by_customer(customer_id, calculation_date, config)
    
    # Calculate window boundaries
    seven_days_ago = calculation_date - timedelta(days=7)
    thirty_days_ago = calculation_date - timedelta(days=30)
    ninety_days_ago = calculation_date - timedelta(days=90)
    
    # Filter by windows
    last_7_days = [
        t for t in all_transactions
        if t['transaction_date'].date() >= seven_days_ago
    ]
    
    last_30_days = [
        t for t in all_transactions
        if t['transaction_date'].date() >= thirty_days_ago
    ]
    
    last_90_days = [
        t for t in all_transactions
        if t['transaction_date'].date() >= ninety_days_ago
    ]
    
    return {
        'last_7_days': last_7_days,
        'last_30_days': last_30_days,
        'last_90_days': last_90_days,
        'lifetime': all_transactions
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 3: PAYMENT SUCCESS PATTERNS
# -------------------------------------------------------------------------------------

def extract_payment_patterns(
    transactions: List[Dict],
    config: Dict
) -> Dict[str, Any]:
    """
    Analyze payment patterns from transaction list.
    
    Returns:
        Dict with:
        - total_transactions (int)
        - succeeded_transactions (int)
        - failed_transactions (int)
        - pending_transactions (int)
        - refunded_transactions (int)
        - success_rate (float 0-1)
        - failure_rate (float 0-1)
        - consecutive_failures (int)
        - days_since_last_failed (int or None)
        - most_common_failure_code (str or None)
    """
    
    if not transactions:
        return {
            'total_transactions': 0,
            'succeeded_transactions': 0,
            'failed_transactions': 0,
            'pending_transactions': 0,
            'refunded_transactions': 0,
            'success_rate': 0.0,
            'failure_rate': 0.0,
            'consecutive_failures': 0,
            'days_since_last_failed': None,
            'most_common_failure_code': None
        }
    
    # Count by status
    succeeded = [t for t in transactions if t['payment_status'] == 'succeeded']
    failed = [t for t in transactions if t['payment_status'] == 'failed']
    pending = [t for t in transactions if t['payment_status'] == 'pending']
    refunded = [t for t in transactions if t['payment_status'] == 'refunded']
    
    total = len(transactions)
    success_rate = len(succeeded) / total if total > 0 else 0.0
    failure_rate = len(failed) / total if total > 0 else 0.0
    
    # Calculate consecutive failures (most recent transactions)
    consecutive_failures = 0
    for transaction in transactions:  # Already sorted by date DESC
        if transaction['payment_status'] == 'failed':
            consecutive_failures += 1
        elif transaction['payment_status'] == 'succeeded':
            break  # Stop at first success
    
    # Days since last failed payment
    if failed:
        last_failed = failed[0]  # Most recent failed
        days_since_failed = (datetime.now(ZoneInfo('UTC')) - last_failed['transaction_date']).days
    else:
        days_since_failed = None
    
    # Most common failure code
    if failed:
        failure_codes = [t['failure_code'] for t in failed if t['failure_code']]
        if failure_codes:
            most_common = max(set(failure_codes), key=failure_codes.count)
        else:
            most_common = None
    else:
        most_common = None
    
    return {
        'total_transactions': total,
        'succeeded_transactions': len(succeeded),
        'failed_transactions': len(failed),
        'pending_transactions': len(pending),
        'refunded_transactions': len(refunded),
        'success_rate': round(success_rate, 4),
        'failure_rate': round(failure_rate, 4),
        'consecutive_failures': consecutive_failures,
        'days_since_last_failed': days_since_failed,
        'most_common_failure_code': most_common
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 4: CARD EXPIRY PARSING
# -------------------------------------------------------------------------------------

def parse_card_expiry(card_expiry: Optional[str]) -> Optional[date]:
    """
    Parse card expiry from MM/YY format to date (last day of month).
    
    Args:
        card_expiry: String in "MM/YY" format
    
    Returns:
        Date object (last day of expiry month) or None
    
    Examples:
        "12/25" → 2025-12-31
        "03/26" → 2026-03-31
    """
    if not card_expiry:
        return None
    
    try:
        # Parse MM/YY
        parts = card_expiry.strip().split('/')
        if len(parts) != 2:
            return None
        
        month = int(parts[0])
        year = int(parts[1])
        
        # Convert 2-digit year to 4-digit
        if year < 100:
            year += 2000
        
        # Get last day of month
        if month == 12:
            last_day = date(year, 12, 31)
        else:
            # Last day = first day of next month - 1 day
            last_day = date(year, month + 1, 1) - timedelta(days=1)
        
        return last_day
    
    except (ValueError, IndexError):
        return None


def extract_card_expiry_info(
    transactions: List[Dict],
    calculation_date: date
) -> Dict[str, Any]:
    """
    Extract card expiry information from transactions.
    
    Returns:
        Dict with:
        - has_card_on_file (bool)
        - card_expiry_date (date or None)
        - days_until_expiry (int or None)
        - card_expired (bool)
        - card_expiry_risk_score (float 0-15)
    """
    
    # Get most recent card expiry from succeeded transactions
    card_transactions = [
        t for t in transactions 
        if t['payment_method'] == 'card' and t['card_expiry']
    ]
    
    if not card_transactions:
        return {
            'has_card_on_file': False,
            'card_expiry_date': None,
            'days_until_expiry': None,
            'card_expired': False,
            'card_expiry_risk_score': 0.0
        }
    
    # Use most recent card expiry
    most_recent = card_transactions[0]  # Sorted DESC by transaction_date
    card_expiry_str = most_recent['card_expiry']
    card_expiry_date = parse_card_expiry(card_expiry_str)
    
    if not card_expiry_date:
        return {
            'has_card_on_file': True,
            'card_expiry_date': None,
            'days_until_expiry': None,
            'card_expired': False,
            'card_expiry_risk_score': 0.0
        }
    
    # Calculate days until expiry
    days_until = (card_expiry_date - calculation_date).days
    card_expired = days_until < 0
    
    # Risk scoring
    if card_expired:
        risk_score = 15.0  # Max risk
    elif days_until <= 30:
        risk_score = 15.0  # Critical (< 30 days)
    elif days_until <= 60:
        risk_score = 10.0  # Warning (< 60 days)
    else:
        risk_score = 0.0
    
    return {
        'has_card_on_file': True,
        'card_expiry_date': card_expiry_date,
        'days_until_expiry': days_until,
        'card_expired': card_expired,
        'card_expiry_risk_score': risk_score
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 5: PAYMENT METHOD DISTRIBUTION
# -------------------------------------------------------------------------------------

def extract_payment_method_distribution(
    transactions: List[Dict]
) -> Dict[str, Any]:
    """
    Analyze payment method usage patterns.
    
    Returns:
        Dict with:
        - primary_payment_method (str or None)
        - payment_method_counts (Dict[str, int])
        - payment_method_diversity (int) - number of unique methods used
    """
    if not transactions:
        return {
            'primary_payment_method': None,
            'payment_method_counts': {},
            'payment_method_diversity': 0
        }
    
    # Count by payment method
    method_counts = {}
    for transaction in transactions:
        method = transaction['payment_method'] or 'unknown'
        method_counts[method] = method_counts.get(method, 0) + 1
    
    # Primary method = most used
    if method_counts:
        primary_method = max(method_counts, key=method_counts.get)
    else:
        primary_method = None
    
    return {
        'primary_payment_method': primary_method,
        'payment_method_counts': method_counts,
        'payment_method_diversity': len(method_counts)
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 6: BATCH CUSTOMER RETRIEVAL
# -------------------------------------------------------------------------------------

def get_customers_to_process(
    calculation_date: date,
    config: Dict
) -> List[str]:
    """
    Get list of customer IDs that need processing.
    
    Includes:
    - Customers with active subscriptions
    - Customers with recent transactions (within retention window)
    
    Returns:
        List of customer IDs (strings)
    """
    
    try:
        # Get retention window from config
        retention_days = config.get('data_quality', {}).get('retention_days', 365)
        retention_cutoff = calculation_date - timedelta(days=retention_days)
        
        # Query for customers with activity
        query = """
            SELECT DISTINCT customer_id
            FROM (
                -- Customers with active subscriptions
                SELECT customer_id FROM subscriptions
                WHERE status IN ('active', 'trialing', 'past_due', 'paused')
                
                UNION
                
                -- Customers with recent transactions
                SELECT customer_id FROM revenue_transactions
                WHERE transaction_date::date >= :retention_cutoff
                
                UNION
                
                -- Customers with open/unpaid invoices
                SELECT customer_id FROM invoices
                WHERE status IN ('open', 'draft')
            ) customers
        """
        
        result = execute_query(query, {
            "retention_cutoff": retention_cutoff
        })
        
        customer_ids = [str(row[0]) for row in result]
        
        logger.info(f"Found {len(customer_ids)} customers to process for {calculation_date}")
        return customer_ids
    
    except Exception as e:
        logger.error(f"Error getting customers to process: {str(e)}")
        return []