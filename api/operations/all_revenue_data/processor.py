"""
=====================================================================================
REVENUE HEALTH ORCHESTRATOR
=====================================================================================
Purpose: Main execution logic for revenue_health_daily calculations

Calculates:
- revenue_health_daily (one row per customer × date)
- churn_risk_daily (one row per customer × date)
- payment_health_daily (one row per customer × date)

Daily snapshots for operational metrics.
=====================================================================================
"""

from datetime import date, datetime
from typing import Dict, List, Any, Optional

from prefect import flow, task
from prefect.task_runners import ConcurrentTaskRunner
from api.database.initialize import logger


# Snapshot layers
from api.operations.all_revenue_data.snapshots.transactions import (
    extract_transactions_by_customer,
    extract_transaction_windows,
    extract_payment_patterns,
    extract_card_expiry_info,
    extract_payment_method_distribution,
    get_customers_to_process
)
from api.operations.all_revenue_data.snapshots.subscriptions import (
    extract_subscriptions_by_customer,
    extract_cancellation_signals,
    extract_trial_status,
    calculate_subscription_tenure,
    extract_subscription_status_summary,
    extract_next_billing_info,
    calculate_total_mrr_arr
)
from api.operations.all_revenue_data.snapshots.invoices import (
    extract_invoices_by_customer,
    extract_open_overdue_invoices,
    extract_payment_timing_metrics,
    extract_dunning_metrics,
    calculate_invoice_fulfillment_rate
)
from api.operations.all_revenue_data.attributionengine import (
    classify_revenue_type,
    calculate_lifetime_value,
    calculate_attribution_confidence,
    identify_high_value_customer
)

# Metrics layers
from api.operations.all_revenue_data.metrics.churn import (
    calculate_payment_failure_risk,
    calculate_card_expiry_risk,
    calculate_cancellation_pending_risk,
    calculate_subscription_status_risk,
    detect_silent_churn,
    calculate_trial_conversion_risk,
    calculate_composite_churn_risk,
    calculate_invoice_dunning_risk
)
from api.operations.all_revenue_data.metrics.payment import (
    calculate_payment_success_rates,
    calculate_payment_health_score,
    analyze_payment_failures,
    calculate_dunning_effectiveness,
    analyze_payment_method_health,
    calculate_on_time_payment_metrics
)
from api.operations.all_revenue_data.metrics.mrr import (
    calculate_revenue_health_score,
    calculate_revenue_momentum,
    check_sufficient_transaction_history,
    calculate_avg_transaction_value,
    calculate_revenue_windows,
    calculate_transaction_count_windows,
    extract_primary_subscription_info
)




# -------------------------------------------------------------------------------------
# MAIN CALCULATION: REVENUE HEALTH DAILY
# -------------------------------------------------------------------------------------

@task

def process_all_revenue_data_per_customer(
    customer_id: str,
    calculation_date: date,
    config: Dict
) -> Dict[str, Any]:
    
    """
    Calculate complete revenue health metrics for a single customer.
    
    Returns three records:
    1. revenue_health_daily
    2. churn_risk_daily
    3. payment_health_daily

    """
    
    try:
        logger.info(f"📊 Calculating revenue health for customer: {customer_id}")
        
        # -------------------------------------------------------------------------
        # PHASE 1: DATA SNAPSHOT EXTRACTION
        # -------------------------------------------------------------------------
        
        # Extract transactions
        transactions = extract_transactions_by_customer(customer_id, calculation_date, config)
        transaction_windows = extract_transaction_windows(customer_id, calculation_date, config)
        payment_patterns = extract_payment_patterns(transactions, config)
        card_info = extract_card_expiry_info(transactions, calculation_date)
        payment_method_dist = extract_payment_method_distribution(transactions)
        
        # Extract subscriptions
        subscriptions = extract_subscriptions_by_customer(customer_id, calculation_date, config)
        cancellation_signals = extract_cancellation_signals(subscriptions, calculation_date)
        trial_status = extract_trial_status(subscriptions, calculation_date)
        subscription_tenure = calculate_subscription_tenure(subscriptions, calculation_date)
        subscription_summary = extract_subscription_status_summary(subscriptions)
        next_billing = extract_next_billing_info(subscriptions, calculation_date)
        mrr_arr = calculate_total_mrr_arr(subscriptions, only_active=True)
        
        # Extract invoices
        invoices = extract_invoices_by_customer(customer_id, calculation_date, config)
        open_overdue = extract_open_overdue_invoices(customer_id, calculation_date, config)
        payment_timing = extract_payment_timing_metrics(invoices)
        dunning_metrics = extract_dunning_metrics(invoices, transactions, config)
        invoice_fulfillment = calculate_invoice_fulfillment_rate(invoices)
        
        # Attribution
        revenue_classification = classify_revenue_type(transactions, subscriptions, invoices)
        ltv = calculate_lifetime_value(transactions, config)
        attribution_confidence = calculate_attribution_confidence(transactions, subscriptions, invoices)
        
        logger.info(f"   📥 Extracted: {len(transactions)} trans, {len(subscriptions)} subs, {len(invoices)} invoices")
        
        # -------------------------------------------------------------------------
        # PHASE 2: CHURN RISK METRICS
        # -------------------------------------------------------------------------
        
        payment_failure_risk = calculate_payment_failure_risk(payment_patterns, config)
        card_expiry_risk = calculate_card_expiry_risk(card_info, config)
        cancellation_risk = calculate_cancellation_pending_risk(cancellation_signals, config)
        subscription_status_risk = calculate_subscription_status_risk(subscription_summary, config)
        silent_churn = detect_silent_churn(cancellation_signals, config)
        trial_conversion = calculate_trial_conversion_risk(trial_status, payment_patterns, card_info, config)
        composite_churn = calculate_composite_churn_risk(
            payment_failure_risk, card_expiry_risk, cancellation_risk, subscription_status_risk, config
        )
        invoice_dunning_risk = calculate_invoice_dunning_risk(open_overdue, dunning_metrics, config)
        
        # High-value customer flag
        is_high_value = identify_high_value_customer(
            mrr_arr['total_mrr_usd'],
            ltv['lifetime_value_usd'],
            config
        )
        
        # -------------------------------------------------------------------------
        # PHASE 3: PAYMENT HEALTH METRICS
        # -------------------------------------------------------------------------
        
        success_rates = calculate_payment_success_rates(transaction_windows, config)
        payment_health = calculate_payment_health_score(
            success_rates, payment_timing, payment_patterns, config
        )
        failure_analysis = analyze_payment_failures(transactions, config)
        dunning_effectiveness = calculate_dunning_effectiveness(dunning_metrics, config)
        payment_method_health = analyze_payment_method_health(payment_method_dist, card_info, config)
        on_time_metrics = calculate_on_time_payment_metrics(payment_timing, config)
        
        # -------------------------------------------------------------------------
        #  PHASE 4: REVENUE HEALTH METRICS
        # -------------------------------------------------------------------------
        
        revenue_windows = calculate_revenue_windows(transaction_windows)
        transaction_counts = calculate_transaction_count_windows(transaction_windows)
        avg_transaction_value = calculate_avg_transaction_value(transactions)
        primary_sub_info = extract_primary_subscription_info(subscriptions)
        
        revenue_health = calculate_revenue_health_score(
            mrr_arr,
            revenue_windows,
            subscription_summary,
            payment_health,
            config
        )
        
        revenue_momentum = calculate_revenue_momentum(revenue_windows, config)
        
        sufficient_history = check_sufficient_transaction_history(
            transactions, subscription_tenure, config
        )
        
        # -------------------------------------------------------------------------
        # PHASE 5: ASSEMBLE RESULTS
        # -------------------------------------------------------------------------
        
        # Get account_id (external reference)
        account_id = transactions[0]['account_id'] if transactions else None
        
        # REVENUE HEALTH DAILY RECORD
        revenue_health_daily = {
            # Identifiers
            'customer_id': customer_id,
            'calculation_date': calculation_date,
            'account_id': account_id,
            
            # MRR & ARR
            'current_mrr_usd': mrr_arr['total_mrr_usd'],
            'current_arr_usd': mrr_arr['total_arr_usd'],
            
            # Revenue totals
            'total_revenue_30d_usd': revenue_windows['total_revenue_30d_usd'],
            'total_revenue_90d_usd': revenue_windows['total_revenue_90d_usd'],
            'total_revenue_lifetime_usd': revenue_windows['total_revenue_lifetime_usd'],
            
            # Transaction metrics
            'avg_transaction_value_usd': avg_transaction_value,
            'transaction_count_30d': transaction_counts['transaction_count_30d'],
            'transaction_count_lifetime': transaction_counts['transaction_count_lifetime'],
            
            # Subscription health
            'active_subscription_count': primary_sub_info['active_subscription_count'],
            'primary_subscription_status': primary_sub_info['primary_subscription_status'],
            'subscription_tenure_days': subscription_tenure['subscription_tenure_days'],
            
            # Billing details
            'primary_billing_period': primary_sub_info['primary_billing_period'],
            'next_billing_date': next_billing['next_billing_date'],
            'days_until_next_billing': next_billing['days_until_next_billing'],
            'next_billing_amount_usd': next_billing['next_billing_amount_usd'],
            
            # Health classification
            'revenue_health_score': revenue_health['revenue_health_score'],
            'revenue_health_classification': revenue_health['revenue_health_classification'],
            
            # Flags
            'has_active_subscription': primary_sub_info['has_active_subscription'],
            'has_multiple_subscriptions': primary_sub_info['has_multiple_subscriptions'],
            'sufficient_transaction_history': sufficient_history,
            
            # Metadata
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow()
        }
        
        # CHURN RISK DAILY RECORD
        churn_risk_daily = {
            'customer_id': customer_id,
            'calculation_date': calculation_date,
            'account_id': account_id,
            
            # Composite churn risk
            'churn_risk_score': composite_churn['churn_risk_score'],
            'churn_risk_classification': composite_churn['churn_risk_classification'],
            
            # Payment failure signals
            'payment_failure_risk_score': payment_failure_risk['payment_failure_risk_score'],
            'consecutive_payment_failures': payment_failure_risk['consecutive_payment_failures'],
            'days_since_last_failed_payment': payment_failure_risk['days_since_last_failed_payment'],
            'total_failed_payments_30d': payment_failure_risk['total_failed_payments_30d'],
            
            # Card expiry risk
            'card_expiry_risk_score': card_expiry_risk['card_expiry_risk_score'],
            'days_until_card_expiry': card_expiry_risk['days_until_card_expiry'],
            'card_expired': card_expiry_risk['card_expired'],
            
            # Subscription signals
            'subscription_past_due': subscription_status_risk['subscription_past_due'],
            'subscription_paused': subscription_status_risk['subscription_paused'],
            'has_cancellation_pending': cancellation_risk['has_cancellation_pending'],
            'days_since_cancel_clicked': cancellation_risk['days_since_cancel_clicked'],
            'days_until_cancellation': cancellation_risk['days_until_cancellation'],
            
            # Silent churn
            'is_silent_churn': silent_churn['is_silent_churn'],
            'silent_churn_days_remaining': silent_churn['silent_churn_days_remaining'],
            
            # Trial conversion
            'is_in_trial': trial_conversion['is_in_trial'],
            'trial_conversion_risk_score': trial_conversion['trial_conversion_risk_score'],
            'days_until_trial_end': trial_conversion['days_until_trial_end'],
            
            # Invoice/dunning
            'overdue_invoice_count': invoice_dunning_risk['overdue_invoice_count'],
            'overdue_amount_usd': invoice_dunning_risk['overdue_amount_usd'],
            'max_overdue_days': invoice_dunning_risk['max_overdue_days'],
            'dunning_attempt_count': invoice_dunning_risk['dunning_attempt_count'],
            
            # High-value flag
            'is_high_value_customer': is_high_value,
            'mrr_usd': mrr_arr['total_mrr_usd'],
            'lifetime_value_usd': ltv['lifetime_value_usd'],
            
            # Engagement signals (placeholders)
            'email_engagement_declining': None,
            'days_since_last_login': None,
            
            # Metadata
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow()
        }
        
        # PAYMENT HEALTH DAILY RECORD
        payment_health_daily = {
            'customer_id': customer_id,
            'calculation_date': calculation_date,
            
            # Payment health score
            'payment_health_score': payment_health['payment_health_score'],
            'payment_health_classification': payment_health['payment_health_classification'],
            
            # Success rates
            'payment_success_rate_30d': success_rates['payment_success_rate_30d'],
            'payment_success_rate_90d': success_rates['payment_success_rate_90d'],
            'payment_success_rate_lifetime': success_rates['payment_success_rate_lifetime'],
            
            # Payment timing
            'avg_days_to_payment': on_time_metrics['avg_days_to_payment'],
            'median_days_to_payment': on_time_metrics['median_days_to_payment'],
            'longest_payment_delay_days': on_time_metrics['longest_payment_delay_days'],
            
            # Payment method
            'primary_payment_method': payment_method_health['primary_payment_method'],
            'payment_method_diversity_count': payment_method_health['payment_method_diversity_count'],
            
            # Failure analysis
            'total_failures_30d': failure_analysis['total_failures_30d'],
            'total_failures_lifetime': failure_analysis['total_failures_lifetime'],
            'most_common_failure_code': failure_analysis['most_common_failure_code'],
            'last_failure_date': failure_analysis['last_failure_date'],
            
            # Dunning effectiveness
            'dunning_recovery_rate': dunning_effectiveness['dunning_recovery_rate'],
            'avg_dunning_recovery_days': dunning_effectiveness['avg_dunning_recovery_days'],
            'total_dunning_attempts': dunning_effectiveness['total_dunning_attempts'],
            
            # Invoice health
            'on_time_payment_rate': on_time_metrics['on_time_payment_rate'],
            'avg_invoice_age_days': open_overdue.get('avg_invoice_age_days', 0),
            
            # Metadata
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow()
        }
        
        logger.info(f"   ✅ Revenue Health: {revenue_health['revenue_health_score']:.1f} | "
                   f"Churn Risk: {composite_churn['churn_risk_score']:.1f} ({composite_churn['churn_risk_classification']}) | "
                   f"Payment Health: {payment_health['payment_health_score']:.1f}")
        
        return {
            'revenue_health': revenue_health_daily,
            'churn_risk': churn_risk_daily,
            'payment_health': payment_health_daily
        }
    
    except Exception as e:
        logger.error(f"❌ Error calculating revenue health for {customer_id}: {str(e)}")
        raise






# -------------------------------------------------------------------------------------
#  BATCH PROCESSING
# -------------------------------------------------------------------------------------

@task

def process_all_revenue_data(
    config: Dict,
    calculation_date: Optional[date] = None,
    customer_ids: Optional[List[str]] = None
) -> Dict[str, Any]:
    
    """
    Calculate revenue health for multiple customers in parallel.
    
    Returns:
        Dict with:
        - success_count (int)
        - failure_count (int)
        - results (list of dicts)
        - errors (list)
    """
    
    if calculation_date is None:
        calculation_date = date.today()
    
    logger.info(f"🚀 Starting revenue health batch for {calculation_date}")
    

    # get customers to process
    if customer_ids is None:
        customer_ids = get_customers_to_process(calculation_date, config)
    
    logger.info(f"   📋 Processing {len(customer_ids)} customers")
    
    
    print(f"DEBUG: Type={type(config)} Value={config}")
    # batch settings
    batch_size = config.get('batch_processing', {}).get('batch_size', 100)
    
    results = []
    errors = []
    

    # process in batches
    for i in range(0, len(customer_ids), batch_size):
        batch = customer_ids[i:i + batch_size]
        batch_num = (i // batch_size) + 1
        total_batches = (len(customer_ids) + batch_size - 1) // batch_size
        
        logger.info(f"   🔄 Processing batch {batch_num}/{total_batches}")
        

        # submit tasks
        futures = []

        for customer_id in batch:
            future = process_all_revenue_data_per_customer.submit(customer_id, calculation_date, config)
            futures.append((customer_id, future))
        

        # collect results
        for customer_id, future in futures:
            try:
                result = future.result()
                results.append(result)

            except Exception as e:
                logger.error(f"   ❌ Failed: {customer_id} - {str(e)}")
                errors.append((customer_id, str(e)))
    

    # summary
    success_count = len(results)
    failure_count = len(errors)
    
    logger.info(f"")
    logger.info(f"📊 BATCH SUMMARY")
    logger.info(f"   ✅ Successful: {success_count}")
    logger.info(f"   ❌ Failed: {failure_count}")
    logger.info(f"   📈 Success Rate: {success_count / len(customer_ids) * 100:.1f}%")
    

    return results