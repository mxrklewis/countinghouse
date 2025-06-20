"""
=====================================================================================
DEAL HEALTH ORCHESTRATION LAYER
=====================================================================================
Purpose: Main execution logic - deterministic, testable, reusable

Responsibilities:
- Orchestrate snapshot extraction and metric calculation
- Handle batch processing with proper error recovery
- Provide clear logging and observability
=====================================================================================
"""

from datetime import date, datetime
from typing import Dict, List, Any, Optional

from prefect import task

from api.database.initialize import logger



# Import snapshot layer
from api.operations.deal_health.processors.snapshot import (
    extract_deal_basics,
    extract_stage_history,
    get_current_stage_info,
    extract_activities,
    extract_transactions,
    get_stage_duration_benchmarks,
    get_opportunities_to_process
)


# Import metrics layer
from api.operations.deal_health.processors.metrics import (
    calculate_activity_metrics_smart,
    calculate_transaction_metrics_simple,
    calculate_stage_performance,
    calculate_forecast_reliability,
    calculate_health_score,
    classify_risk_level,
    calculate_stage_velocity_score,
    classify_engagement_momentum,
    is_deal_stalled,
    is_deal_at_risk,
    needs_attention,
    calculate_data_completeness_score
)


# -------------------------------------------------------------------------------------
#  SINGLE OPPORTUNITY CALCULATION
# -------------------------------------------------------------------------------------

@task

def process_deal_health_per_opportunity(
    opportunity_id: str,
    calculation_date: date,
    config: Dict
) -> Dict[str, Any]:
    
    """
    Calculate all health metrics for a single opportunity.
    
    This is the core calculation function - deterministic and testable.
    
    Returns: Complete deal health record ready for insertion
    
    Raises:
        Exception: If calculation fails (after retries)
    """
    
    try:

        logger.info(f"📊 Calculating health for opportunity: {opportunity_id}")
        
        # -------------------------------------------------------------------------
        #  PHASE 1: DATA SNAPSHOT EXTRACTION
        # -------------------------------------------------------------------------
        
        # extract deal basics
        deal_basics = extract_deal_basics(opportunity_id, calculation_date)
        
        if not deal_basics:
            logger.warning(f"No deal basics found for {opportunity_id} - using fallbacks")
            return get_fallback_result(opportunity_id, calculation_date, config)
        
        account_id = deal_basics['account_id']
        current_stage = deal_basics['current_stage']
        opportunity_created_date = deal_basics['created_date']  # Timezone-aware
        

        # extract stage history
        stage_history = extract_stage_history(opportunity_id, calculation_date, config)
        current_stage_info = get_current_stage_info(opportunity_id, calculation_date, config)
        

        # get stage benchmarks
        benchmarks = get_stage_duration_benchmarks(current_stage, config)
        

        # extract activities (pass created_date for temporal inference)
        activities = extract_activities(
            opportunity_id, 
            account_id, 
            opportunity_created_date,
            calculation_date, 
            config
        )
        
        # extract transactions
        transactions = extract_transactions(opportunity_id, account_id, calculation_date, config)
        
        logger.info(f"   📥 Extracted: {len(activities)} activities, {len(transactions)} transactions")
        



        
        # -------------------------------------------------------------------------
        # PHASE 2: BASE METRICS CALCULATION
        # -------------------------------------------------------------------------
        
        activity_metrics = calculate_activity_metrics_smart(
            activities,
            opportunity_id,
            opportunity_created_date,
            deal_basics['updated_date'],
            current_stage,
            account_id,
            calculation_date,
            config
        )
        
        # transactions for tracking only (DON'T affect health)
        transaction_metrics = calculate_transaction_metrics_simple(
            transactions,
            opportunity_id,
            deal_basics['deal_amount'],
            calculation_date
        )
        
        stage_performance = calculate_stage_performance(
            stage_history,
            current_stage,
            current_stage_info['stage_duration_days'],
            benchmarks,
            config
        )
        
        forecast_reliability = calculate_forecast_reliability(
            opportunity_id,
            deal_basics['expected_close_date'],
            config
        )
        


        # -------------------------------------------------------------------------
        # PHASE 3: SCORING & CLASSIFICATION
        # -------------------------------------------------------------------------
        
        # Health score - NO TRANSACTION INFLUENCE
        health_score = calculate_health_score(
            deal_basics,
            activity_metrics,
            stage_performance,
            config
        )
        
        risk_level = classify_risk_level(health_score, config)
        
        stage_velocity_score = calculate_stage_velocity_score(
            stage_performance,
            activity_metrics,
            config
        )
        
        engagement_momentum = classify_engagement_momentum(activity_metrics, config)
        


        # -------------------------------------------------------------------------
        # PHASE 4: FLAGS & ADVANCED METRICS
        # -------------------------------------------------------------------------
        
        stalled = is_deal_stalled(activity_metrics, stage_performance, config)
        at_risk = is_deal_at_risk(health_score, risk_level, deal_basics, stage_performance, config)
        

        # -------------------------------------------------------------------------
        # PHASE 5: ASSEMBLE COMPLETE RESULT
        # -------------------------------------------------------------------------
        
        result = {
            # Identifiers
            'opportunity_id': opportunity_id,
            'calculation_date': calculation_date,
            'account_id': account_id,
            
            # Deal snapshot
            'current_stage': current_stage,
            'deal_amount_usd': deal_basics['deal_amount'],
            'expected_close_date': deal_basics['expected_close_date'],
            'days_since_created': deal_basics['days_since_created'],
            'days_to_expected_close': deal_basics['days_to_expected_close'],
            
            # Stage metrics
            'stage_duration_days': stage_performance['stage_duration_days'],
            'stage_duration_percentile': stage_performance['stage_duration_percentile'],
            'has_regressed': stage_performance['has_regressed'],
            
            # Activity metrics
            'activities_last_7_days': activity_metrics['activities_last_7_days'],
            'activities_last_30_days': activity_metrics['activities_last_30_days'],
            'opp_specific_activity_count': activity_metrics['opp_specific_activity_count'],
            'days_since_last_activity': activity_metrics['days_since_last_activity'],
            'activity_attribution_confidence': activity_metrics['activity_attribution_confidence'],
            
            # Transaction metrics
            'total_transacted_amount_usd': transaction_metrics['total_transacted_amount'],
            'transaction_fulfillment_rate': transaction_metrics['transaction_fulfillment_rate'],
            'transactions_last_30_days': transaction_metrics['transactions_last_30_days'],
            
            # Forecast metrics
            'forecast_stability_score': forecast_reliability['forecast_stability_score'],
            'close_date_slip_days': forecast_reliability['close_date_slip_days'],
            
            # Composite scores
            'health_score': health_score,
            'risk_level': risk_level,
            'stage_velocity_score': stage_velocity_score,
            'engagement_momentum': engagement_momentum,
            
            # Flags
            'is_stalled': stalled,
            'is_at_risk': at_risk,
            
            # Metadata (use simple datetime.utcnow for insertion timestamps)
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow()
        }
        
        # Calculate data completeness (needs full result)
        data_completeness = calculate_data_completeness_score(result, config)
        result['data_completeness_score'] = data_completeness
        
        # Update needs_attention with completeness info
        result['needs_attention'] = needs_attention(
            stalled, at_risk, data_completeness, config
        )
        
        return result
    
    except Exception as e:
        logger.error(f"❌ Error calculating health for {opportunity_id}: {str(e)}")
        raise







