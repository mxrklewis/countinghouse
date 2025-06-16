"""
orchestration layer: deterministic, testable, reusable execution

purpose:
    coordinates the engagement and health calculation workflow.
    orchestrates snapshot extraction, metric derivation, and result assembly.

philosophy:
    - single responsibility: coordinate, don't calculate
    - deterministic: same inputs always produce same outputs
    - testable: clear interfaces between layers
    - reusable: can be called from batch jobs, apis, or scheduled tasks

exports:
    - process_account_engagement_per_account
    - process_account_engagement_batch
    - get_available_accounts
"""

from datetime import date, datetime, timezone, timedelta
from typing import Dict, Any, List

from api.database.initialize import execute_query, logger


from api.operations.account_engagement.processors.snapshot import (
    fetch_activity_snapshot, 
    fetch_transaction_snapshot
)

from api.operations.account_engagement.processors.metrics import (
    derive_activity_metrics,
    derive_transaction_metrics,
    calculate_engagement_score,
    calculate_health_score,
    calculate_composite_score,
    classify_ghost_risk,
    classify_health_risk,
    classify_account_status
)




def get_available_accounts() -> List[str]:
    """
    retrieve list of account ids to process.
    
    queries the accounts table to get all valid account identifiers.
    accounts must have a non-null id to be included.
    
    returns:
        list of account_id strings
        returns empty list if query fails
    """
    
    try:
        query = """
            SELECT DISTINCT id 
            FROM accounts 
            WHERE id IS NOT NULL
            ORDER BY id;
        """
        
        results = execute_query(query)
        account_ids = [row[0] for row in results]
        
        logger.info(f"found {len(account_ids)} accounts to process")
        return account_ids
    
    except Exception as e:
        logger.error(f"failed to retrieve account list: {str(e)}")
        return []




def process_account_engagement_per_account(
    account_id: str,
    config: dict,
    calculation_date: date
) -> Dict[str, Any]:
    """
    process engagement and health metrics for a single account.
    
    execution flow:
        1. fetch activity snapshot (from activities table)
        2. fetch transaction snapshot (from transactions table)
        3. derive activity base metrics
        4. derive transaction base metrics
        5. calculate engagement score
        6. calculate health score
        7. calculate composite score
        8. classify ghost risk
        9. classify health risk
        10. classify account status
        11. assemble final result with metadata
    
    error handling:
        - if any step fails, falls back to defaults from config
        - logs errors but doesn't raise to prevent batch job failures
        - ensures every account gets a result, even if degraded
    
    args:
        account_id: target account identifier
        calculation_date: date for metric calculation (simple date, not timestamptz)
        config: full configuration dictionary
    
    returns:
        comprehensive metrics dictionary ready for storage
        includes all metrics, scores, classifications, and metadata
    """
    
    try:
        # layer 1: snapshot extraction
        logger.debug(f"processing account {account_id} for date {calculation_date}")
        
        activity_snapshot = fetch_activity_snapshot(account_id, calculation_date, config)
        transaction_snapshot = fetch_transaction_snapshot(account_id, calculation_date, config)
        
        # layer 2: metric derivation - base metrics
        activity_metrics = derive_activity_metrics(activity_snapshot, calculation_date, config)
        transaction_metrics = derive_transaction_metrics(transaction_snapshot, calculation_date, config)
        
        # layer 2: metric derivation - scoring
        engagement_score = calculate_engagement_score(activity_metrics, config)
        health_score = calculate_health_score(transaction_metrics, config)
        composite_score = calculate_composite_score(engagement_score, health_score, config)
        
        # layer 2: metric derivation - classification
        is_ghost = classify_ghost_risk(activity_metrics, config)
        is_health_risk = classify_health_risk(transaction_metrics, config)
        account_status = classify_account_status(
            engagement_score,
            health_score,
            is_ghost,
            is_health_risk,
            config
        )
        
        # assemble result
        result = {
            # identifiers
            'account_id': account_id,
            'calculation_date': calculation_date,
            
            # activity metrics
            **activity_metrics,
            
            # transaction metrics
            **transaction_metrics,
            
            # scores
            'engagement_score': engagement_score,
            'account_health_score': health_score,
            'composite_score': composite_score,
            
            # classification
            'is_ghost_risk': is_ghost,
            'is_health_risk': is_health_risk,
            'account_status': account_status,
            
            # metadata
            'created_date': datetime.now(timezone.utc),
            'updated_date': datetime.now(timezone.utc)
        }
        
        logger.info(
            f"✅ account {account_id} processed successfully | "
            f"engagement: {engagement_score} | health: {health_score} | status: {account_status}"
        )
        
        return result
    
    except Exception as e:
        import traceback
        logger.error(
            "Exception caught",
            error=str(e),
            error_type=type(e).__name__,
            traceback=traceback.format_exc()
        )
        
        # fallback to defaults to ensure batch doesn't fail
        defaults = config['fallback_defaults'].copy()
        defaults.update({
            'account_id': account_id,
            'calculation_date': calculation_date,
            'created_date': datetime.now(timezone.utc),
            'updated_date': datetime.now(timezone.utc)
        })
        
        return defaults




def process_account_engagement(
    config: dict,
    calculation_date: date,
    account_ids: List[str] = None
) -> List[Dict[str, Any]]:
    """
    process engagement and health metrics for multiple accounts.
    
    batch processing workflow:
        1. retrieve account list (if not provided)
        2. iterate through accounts
        3. process each account individually
        4. collect results
        5. return aggregated results
    
    resilience:
        - individual account failures don't stop the batch
        - failed accounts get default values
        - comprehensive logging for debugging
    
    args:
        calculation_date: date for metric calculation
        config: full configuration dictionary
        account_ids: optional list of specific accounts to process
                    if none, processes all accounts
    
    returns:
        list of metrics dictionaries, one per account
    """
    
    results = []
    
    try:
        # step 1: determine accounts to process
        if account_ids is None:
            account_ids = get_available_accounts()
        
        if not account_ids:
            logger.warning("no accounts found to process")
            return results
        
        logger.info(f"starting batch processing for {len(account_ids)} accounts on {calculation_date}")
        
        # step 2: process each account
        for idx, account_id in enumerate(account_ids, 1):
            logger.debug(f"processing account {idx}/{len(account_ids)}: {account_id}")
            
            metrics = process_account_engagement_per_account(
                account_id=account_id,
                calculation_date=calculation_date,
                config=config
            )
            
            results.append(metrics)
        
        # step 3: summary logging
        successful = sum(1 for r in results if r.get('account_status') != 'unknown')
        failed = len(results) - successful
        
        logger.info(
            f"✅ batch processing complete | "
            f"total: {len(results)} | successful: {successful} | failed: {failed}"
        )
        
        # step 4: status distribution summary
        status_distribution = {}
        for result in results:
            status = result.get('account_status', 'unknown')
            status_distribution[status] = status_distribution.get(status, 0) + 1
        
        logger.info(f"status distribution: {status_distribution}")
        
    except Exception as e:
        logger.error(f"❌ batch processing failed catastrophically: {str(e)}")
    
    return results