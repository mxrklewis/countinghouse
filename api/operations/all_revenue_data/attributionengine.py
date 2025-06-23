"""
=====================================================================================
ATTRIBUTION ENGINE
=====================================================================================
Purpose: Link transactions → invoices → subscriptions intelligently
Version: 1.0.0
Last Updated: 2025-12-20

Handles fragile links:
- transaction.subscription_id may be NULL (one-time charges)
- transaction.invoice_id may be NULL (direct charges)
- invoice.subscription_id may be NULL (one-time invoices)

Attribution logic:
1. Direct: transaction.subscription_id matches
2. Invoice-linked: transaction.invoice_id → invoice.subscription_id
3. Customer-level: Same customer, temporal overlap
=====================================================================================
"""

from typing import Dict, List, Any


# -------------------------------------------------------------------------------------
# ATTRIBUTION 1: TRANSACTION TO SUBSCRIPTION
# -------------------------------------------------------------------------------------

def attribute_transaction_to_subscription(
    transaction: Dict,
    subscriptions: List[Dict],
    invoices: List[Dict]
) -> Dict[str, Any]:
    """
    Determine which subscription (if any) a transaction belongs to.
    
    Attribution logic:
    1. DIRECT: transaction.subscription_id matches subscription.id
    2. INVOICE_LINKED: transaction.invoice_id → invoice.subscription_id
    3. TEMPORAL: Customer-level, overlaps with subscription period
    4. UNATTRIBUTED: One-time payment, no subscription link
    
    Returns:
        Dict with:
        - attribution_type (str) - direct, invoice_linked, temporal, unattributed
        - subscription_id (str or None)
        - confidence (float 0-1)
    """
    transaction_date = transaction['transaction_date'].date()
    
    # LEVEL 1: Direct link
    if transaction['subscription_id']:
        return {
            'attribution_type': 'direct',
            'subscription_id': transaction['subscription_id'],
            'confidence': 1.0
        }
    
    # LEVEL 2: Invoice-linked
    if transaction['invoice_id']:
        # Find invoice
        matching_invoice = next(
            (inv for inv in invoices if inv['id'] == transaction['invoice_id']),
            None
        )
        
        if matching_invoice and matching_invoice['subscription_id']:
            return {
                'attribution_type': 'invoice_linked',
                'subscription_id': matching_invoice['subscription_id'],
                'confidence': 0.9  # High confidence
            }
    
    # LEVEL 3: Temporal overlap (customer-level inference)
    for subscription in subscriptions:
        raw_start = subscription.get('current_period_start')
        period_start = raw_start.date() if raw_start else None

        raw_end = subscription.get('current_period_end')
        period_end = raw_end.date() if raw_end else None
        
        # Check if transaction falls within subscription period
        if period_start and period_end and (period_start <= transaction_date <= period_end):
            return {
                'attribution_type': 'temporal',
                'subscription_id': subscription['id'],
                'confidence': 0.5  # Medium confidence
            }
    
    # LEVEL 4: Unattributed (one-time payment)
    return {
        'attribution_type': 'unattributed',
        'subscription_id': None,
        'confidence': 0.0
    }


# -------------------------------------------------------------------------------------
# ATTRIBUTION 2: REVENUE CLASSIFICATION
# -------------------------------------------------------------------------------------

def classify_revenue_type(
    transactions: List[Dict],
    subscriptions: List[Dict],
    invoices: List[Dict]
) -> Dict[str, Any]:
    """
    Classify revenue into subscription vs one-time.
    
    Returns:
        Dict with:
        - subscription_revenue_usd (float)
        - one_time_revenue_usd (float)
        - total_revenue_usd (float)
        - subscription_revenue_pct (float 0-1)
        - one_time_revenue_pct (float 0-1)
        - attributed_transactions (int)
        - unattributed_transactions (int)
    """
    subscription_revenue = 0.0
    one_time_revenue = 0.0
    attributed_count = 0
    unattributed_count = 0
    
    for transaction in transactions:
        # Only count succeeded transactions
        if transaction['payment_status'] != 'succeeded':
            continue
        
        amount = transaction['transaction_amount_usd']
        
        # Attribute transaction
        attribution = attribute_transaction_to_subscription(
            transaction, subscriptions, invoices
        )
        
        if attribution['subscription_id']:
            subscription_revenue += amount
            attributed_count += 1
        else:
            one_time_revenue += amount
            unattributed_count += 1
    
    total_revenue = subscription_revenue + one_time_revenue
    
    if total_revenue > 0:
        subscription_pct = subscription_revenue / total_revenue
        one_time_pct = one_time_revenue / total_revenue
    else:
        subscription_pct = 0.0
        one_time_pct = 0.0
    
    return {
        'subscription_revenue_usd': round(subscription_revenue, 2),
        'one_time_revenue_usd': round(one_time_revenue, 2),
        'total_revenue_usd': round(total_revenue, 2),
        'subscription_revenue_pct': round(subscription_pct, 4),
        'one_time_revenue_pct': round(one_time_pct, 4),
        'attributed_transactions': attributed_count,
        'unattributed_transactions': unattributed_count
    }


# -------------------------------------------------------------------------------------
# ATTRIBUTION 3: LIFETIME VALUE CALCULATION
# -------------------------------------------------------------------------------------

def calculate_lifetime_value(
    transactions: List[Dict],
    config: Dict
) -> Dict[str, float]:
    """
    Calculate total lifetime value (LTV) from all succeeded transactions.
    
    Returns:
        Dict with:
        - lifetime_value_usd (float)
        - avg_transaction_value_usd (float)
    """
    succeeded_transactions = [
        t for t in transactions 
        if t['payment_status'] == 'succeeded'
    ]
    
    if not succeeded_transactions:
        return {
            'lifetime_value_usd': 0.0,
            'avg_transaction_value_usd': 0.0
        }
    
    ltv = sum(t['transaction_amount_usd'] for t in succeeded_transactions)
    avg_transaction = ltv / len(succeeded_transactions)
    
    return {
        'lifetime_value_usd': round(ltv, 2),
        'avg_transaction_value_usd': round(avg_transaction, 2)
    }


# -------------------------------------------------------------------------------------
# ATTRIBUTION 4: INVOICE-TRANSACTION MATCHING
# -------------------------------------------------------------------------------------

def match_invoices_to_transactions(
    invoices: List[Dict],
    transactions: List[Dict]
) -> Dict[str, List[str]]:
    """
    Create mapping of invoices to their transactions.
    
    Returns:
        Dict mapping invoice_id → [transaction_ids]
    """
    invoice_to_transactions = {}
    
    for invoice in invoices:
        invoice_id = invoice['id']
        
        # Find transactions linked to this invoice
        linked_transactions = [
            t['transaction_id'] for t in transactions
            if t['invoice_id'] == invoice_id
        ]
        
        invoice_to_transactions[invoice_id] = linked_transactions
    
    return invoice_to_transactions


# -------------------------------------------------------------------------------------
# ATTRIBUTION 5: SUBSCRIPTION-TRANSACTION MATCHING
# -------------------------------------------------------------------------------------

def match_subscriptions_to_transactions(
    subscriptions: List[Dict],
    transactions: List[Dict],
    invoices: List[Dict]
) -> Dict[str, List[Dict]]:
    """
    Create mapping of subscriptions to their attributed transactions.
    
    Returns:
        Dict mapping subscription_id → [transaction objects with attribution]
    """
    subscription_to_transactions = {}
    
    for subscription in subscriptions:
        sub_id = subscription['id']
        subscription_to_transactions[sub_id] = []
        
        for transaction in transactions:
            attribution = attribute_transaction_to_subscription(
                transaction, [subscription], invoices
            )
            
            if attribution['subscription_id'] == sub_id:
                transaction_with_attribution = transaction.copy()
                transaction_with_attribution['attribution'] = attribution
                subscription_to_transactions[sub_id].append(transaction_with_attribution)
    
    return subscription_to_transactions


# -------------------------------------------------------------------------------------
# ATTRIBUTION 6: ATTRIBUTION CONFIDENCE SCORE
# -------------------------------------------------------------------------------------

def calculate_attribution_confidence(
    transactions: List[Dict],
    subscriptions: List[Dict],
    invoices: List[Dict]
) -> Dict[str, Any]:
    """
    Calculate overall attribution confidence for a customer.
    
    Returns:
        Dict with:
        - avg_attribution_confidence (float 0-1)
        - direct_attribution_pct (float 0-1)
        - invoice_linked_pct (float 0-1)
        - temporal_pct (float 0-1)
        - unattributed_pct (float 0-1)
    """
    if not transactions:
        return {
            'avg_attribution_confidence': 0.0,
            'direct_attribution_pct': 0.0,
            'invoice_linked_pct': 0.0,
            'temporal_pct': 0.0,
            'unattributed_pct': 0.0
        }
    
    # Attribute all transactions
    attributions = [
        attribute_transaction_to_subscription(t, subscriptions, invoices)
        for t in transactions
    ]
    
    # Calculate average confidence
    avg_confidence = sum(a['confidence'] for a in attributions) / len(attributions)
    
    # Count by type
    total = len(attributions)
    direct_count = sum(1 for a in attributions if a['attribution_type'] == 'direct')
    invoice_count = sum(1 for a in attributions if a['attribution_type'] == 'invoice_linked')
    temporal_count = sum(1 for a in attributions if a['attribution_type'] == 'temporal')
    unattributed_count = sum(1 for a in attributions if a['attribution_type'] == 'unattributed')
    
    return {
        'avg_attribution_confidence': round(avg_confidence, 3),
        'direct_attribution_pct': round(direct_count / total, 3),
        'invoice_linked_pct': round(invoice_count / total, 3),
        'temporal_pct': round(temporal_count / total, 3),
        'unattributed_pct': round(unattributed_count / total, 3)
    }


# -------------------------------------------------------------------------------------
# ATTRIBUTION 7: HIGH-VALUE CUSTOMER DETECTION
# -------------------------------------------------------------------------------------

def identify_high_value_customer(
    mrr_usd: float,
    lifetime_value_usd: float,
    config: Dict
) -> bool:
    """
    Determine if customer is high-value based on MRR and LTV thresholds.
    
    Returns:
        Boolean - True if high-value
    """
    criteria = config.get('high_value_customer', {}).get('criteria', {})
    
    min_mrr = criteria.get('min_mrr_usd', 1000)
    min_ltv = criteria.get('min_lifetime_value_usd', 10000)
    
    return mrr_usd >= min_mrr or lifetime_value_usd >= min_ltv