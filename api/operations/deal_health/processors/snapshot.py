"""
=====================================================================================
DEAL HEALTH SNAPSHOT LAYER
=====================================================================================
Purpose: Clean data extraction from source tables

Responsibilities:
- Extract raw data from source tables
- Handle NULL values gracefully
- No business logic - pure data retrieval

NOTE: PostgreSQL handles timezone conversions automatically for timestamptz columns.
We only need timezone awareness when building date boundaries for queries.
=====================================================================================
"""

from datetime import date, datetime, timedelta, time
from typing import Dict, List, Any, Optional
from zoneinfo import ZoneInfo


from api.database.initialize import execute_query, logger 



# -------------------------------------------------------------------------------------
# SNAPSHOT 1: DEAL BASICS
# -------------------------------------------------------------------------------------

def extract_deal_basics(
    opportunity_id: str, 
    calculation_date: date,
) -> Optional[Dict[str, Any]]:
    """
    Extract core opportunity fields.
    
    Returns:
        Dict with keys:
        - opportunity_id (str)
        - account_id (str or None)
        - current_stage (int)
        - deal_amount_usd (float)
        - expected_close_date (date or None)
        - close_date (date or None)
        - is_closed (bool)
        - is_won (bool)
        - created_date (datetime) - PostgreSQL returns this timezone-aware
        - updated_date (datetime) - PostgreSQL returns this timezone-aware
        - days_since_created (int)
        - days_to_expected_close (int or None)
    """
  
    try:
        query = """
            SELECT 
                o.id,
                o.account_id,
                o.stage,
                o.amount_usd AS amount,
                o.expected_close_date,
                o.close_date,
                o.is_closed,
                o.is_won,
                o.created_date,
                o.updated_date
            FROM opportunities o
            WHERE o.id = :opportunity_id
        """
        
        result = execute_query(query, {"opportunity_id": opportunity_id})
        
        if not result:
            logger.warning(f"No opportunity found for ID: {opportunity_id}")
            return None
        
        row = result[0]
        
        # PostgreSQL returns timestamptz as timezone-aware datetime
        created_date = row[8]  # Already has tzinfo from PostgreSQL
        updated_date = row[9]  # Already has tzinfo from PostgreSQL
        
        # Extract date component for calculations (Python handles this automatically)
        created_date_only = created_date.date() if created_date else None
        
        # Calculate date-based metrics
        days_since_created = (calculation_date - created_date_only).days if created_date_only else 0
        
        expected_close = row[4]  # Plain date, no timezone
        days_to_expected_close = (expected_close - calculation_date).days if expected_close else None
        
        return {
            'opportunity_id': str(row[0]),
            'account_id': str(row[1]) if row[1] else None,
            'current_stage': int(row[2]) if row[2] is not None else 0,
            'deal_amount': float(row[3]) if row[3] is not None else 0.0,
            'expected_close_date': row[4],  # Plain date
            'close_date': row[5],  # Plain date
            'is_closed': bool(row[6]),
            'is_won': bool(row[7]),
            'created_date': created_date,  # Keep as timezone-aware datetime
            'updated_date': updated_date,  # Keep as timezone-aware datetime
            'days_since_created': days_since_created,
            'days_to_expected_close': days_to_expected_close
        }
    
    except Exception as e:
        logger.error(f"Error extracting deal basics for {opportunity_id}: {str(e)}")
        return None


# -------------------------------------------------------------------------------------
# SNAPSHOT 2: STAGE HISTORY - UPDATED
# -------------------------------------------------------------------------------------

def extract_stage_history(
    opportunity_id: str,
    calculation_date: date,
    config: Dict
) -> List[Dict[str, Any]]:
    """Extract full stage history with correct days_in_stage calculation"""
    
    query = """
        SELECT 
            stage,
            previous_stage,
            stage_entry_date,
            stage_exit_date,
            -- Calculate days_in_stage correctly:
            CASE 
                WHEN stage_exit_date IS NOT NULL THEN days_in_stage  -- Use stored value
                ELSE EXTRACT(DAY FROM CURRENT_TIMESTAMP - stage_entry_date)::INTEGER  -- Calculate for current stage
            END as days_in_stage_calculated
        FROM deal_stage_history
        WHERE opportunity_id = :opportunity_id
        ORDER BY stage_entry_date ASC
    """
    
    result = execute_query(query, {"opportunity_id": opportunity_id})
    
    history = []
    for row in result:
        history.append({
            'stage': int(row[0]),
            'previous_stage': int(row[1]) if row[1] is not None else None,
            'stage_entry_date': row[2],  # Already timezone-aware from PostgreSQL
            'stage_exit_date': row[3] if row[3] else None,
            'days_in_stage': int(row[4]) if row[4] is not None else 0
        })
    
    return history



def get_current_stage_info(
    opportunity_id: str,
    calculation_date: date,
    config: Dict
) -> Dict[str, Any]:
    """Get current stage info with correct duration calculation"""
    
    query = """
        SELECT 
            stage,
            stage_entry_date,
            stage_exit_date,
            -- For current stage (exit_date NULL), calculate duration dynamically
            CASE 
                WHEN stage_exit_date IS NOT NULL THEN days_in_stage
                ELSE EXTRACT(DAY FROM CURRENT_TIMESTAMP - stage_entry_date)::INTEGER
            END as duration
        FROM deal_stage_history
        WHERE opportunity_id = :opportunity_id
        ORDER BY stage_entry_date DESC
        LIMIT 1
    """
    
    result = execute_query(query, {"opportunity_id": opportunity_id})
    
    if not result:
        return {
            'current_stage': 0,
            'stage_duration_days': 0,
            'stage_entry_date': None
        }
    
    row = result[0]
    
    return {
        'current_stage': int(row[0]),
        'stage_duration_days': int(row[3]) if row[3] is not None else 0,
        'stage_entry_date': row[1]
    }


# -------------------------------------------------------------------------------------
# SNAPSHOT 3: ACTIVITIES
# -------------------------------------------------------------------------------------

def extract_activities(
    opportunity_id: str,
    account_id: str,
    opportunity_created_date: datetime,
    calculation_date: date,
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Extract all activities related to this opportunity.
    Handles both direct (activity.opportunity_id) and inferred (account-level) links.
    
    Args:
        opportunity_created_date: When the opportunity was created (for temporal inference)
    
    Returns:
        List of activity records with:
        - activity_id (str)
        - activity_type (str)
        - activity_date (datetime) - timezone-aware from PostgreSQL
        - opportunity_id (str or None)
        - attribution_type ('direct', 'inferred', or 'unrelated')
    """
    
    try:
        # Build cutoff: end of calculation_date in UTC
        # This is the ONLY place we need explicit timezone handling
        cutoff_datetime = datetime.combine(
            calculation_date, 
            time.max  # 23:59:59.999999
        ).replace(tzinfo=ZoneInfo('UTC'))
        
        query = """
            SELECT 
                a.id,
                a.activity_type,
                a.activity_date,
                a.opportunity_id,
                a.flow
            FROM activities a
            WHERE a.account_id = :account_id
              AND a.activity_date <= :cutoff_datetime
            ORDER BY a.activity_date DESC
        """
        
        result = execute_query(query, {
            "account_id": account_id,
            "cutoff_datetime": cutoff_datetime
        })
        
        activities = []
        for row in result:
            # PostgreSQL returns timestamptz as timezone-aware
            activity_date = row[2]  # Already timezone-aware
            activity_opp_id = str(row[3]) if row[3] else None
            
            # Determine attribution
            if activity_opp_id == opportunity_id:
                attribution = 'direct'
            elif activity_opp_id is None:
                # Infer based on temporal overlap
                if activity_date >= opportunity_created_date:
                    attribution = 'inferred'
                else:
                    attribution = 'unrelated'
            else:
                # Linked to different opportunity
                attribution = 'unrelated'
            
            activities.append({
                'activity_id': str(row[0]),
                'activity_type': str(row[1]) if row[1] else 'unknown',
                'activity_date': activity_date,  # Keep timezone-aware
                'opportunity_id': activity_opp_id,
                'flow': str(row[4]) if row[4] else None,
                'attribution_type': attribution
            })
        
        return activities
    
    except Exception as e:
        logger.error(f"Error extracting activities for {opportunity_id}: {str(e)}")
        return []


# -------------------------------------------------------------------------------------
# SNAPSHOT 4: TRANSACTIONS
# -------------------------------------------------------------------------------------

def extract_transactions(
    opportunity_id: str,
    account_id: str,
    calculation_date: date,
    config: Dict
) -> List[Dict[str, Any]]:
    """
    Extract all transactions related to this opportunity.
    Handles both direct (transaction.opportunity_id) and account-level links.
    
    Returns:
        List of transaction records with:
        - transaction_id (str)
        - transaction_amount_usd (float)
        - transaction_date (date) - plain date, no timezone
        - currency (str)
        - payment_status (str or None)
        - transaction_type (str or None)
        - opportunity_id (str or None)
        - attribution_type ('direct' or 'account_level')
    """
    
    try:
        query = """
            SELECT 
                t.id,
                t.transaction_amount_usd AS transaction_amount,
                t.transaction_date,
                t.currency,
                t.payment_status,
                t.transaction_type,
                t.opportunity_id
            FROM revenue_transactions t
            WHERE t.account_id = :account_id
              AND t.transaction_date <= :calculation_date
            ORDER BY t.transaction_date DESC
        """
        
        result = execute_query(query, {
            "account_id": account_id,
            "calculation_date": calculation_date  # Plain date comparison
        })
        
        transactions = []
        for row in result:
            trans_opp_id = str(row[6]) if row[6] else None
            
            # Determine attribution
            if trans_opp_id == opportunity_id:
                attribution = 'direct'
            elif trans_opp_id is None:
                attribution = 'account_level'
            else:
                attribution = 'other_opportunity'
            
            transactions.append({
                'transaction_id': str(row[0]),
                'transaction_amount': float(row[1]) if row[1] is not None else 0.0,
                'transaction_date': row[2],  # Plain date, no timezone needed
                'currency': str(row[3]) if row[3] else 'USD',
                'payment_status': str(row[4]) if row[4] else None,
                'transaction_type': str(row[5]) if row[5] else None,
                'opportunity_id': trans_opp_id,
                'attribution_type': attribution
            })
        
        return transactions
    
    except Exception as e:
        logger.error(f"Error extracting transactions for {opportunity_id}: {str(e)}")
        return []


# -------------------------------------------------------------------------------------
# SNAPSHOT 5: HISTORICAL STAGE BENCHMARKS
# -------------------------------------------------------------------------------------

def get_stage_duration_benchmarks(
    stage: int,
    config: Dict
) -> Dict[str, float]:
    """
    Get historical benchmarks for how long deals typically stay in this stage.
    
    If historical data exists, calculate from closed deals.
    Otherwise, use config defaults.
    
    Returns:
        Dict with:
        - p25 (25th percentile days)
        - p50 (median days)
        - p75 (75th percentile days)
        - p90 (90th percentile days)
        - mean (average days)
    """
    
    try:
        # Try to calculate from historical data
        query = """
            SELECT 
                PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY days_in_stage) as p25,
                PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY days_in_stage) as p50,
                PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY days_in_stage) as p75,
                PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY days_in_stage) as p90,
                AVG(days_in_stage) as mean
            FROM (
                SELECT 
                    EXTRACT(day FROM stage_exit_date - stage_entry_date)::INTEGER as days_in_stage
                FROM deal_stage_history
                WHERE stage = :stage
                  AND stage_exit_date IS NOT NULL
                  AND opportunity_id IN (
                      SELECT id FROM opportunities WHERE is_closed = true
                  )
            ) stage_durations
            WHERE days_in_stage > 0
        """
        
        result = execute_query(query, {"stage": stage})
        
        if result and result[0][0] is not None:
            # We have historical data
            return {
                'p25': float(result[0][0]),
                'p50': float(result[0][1]),
                'p75': float(result[0][2]),
                'p90': float(result[0][3]),
                'mean': float(result[0][4])
            }
        else:
            # Fall back to config defaults
            logger.info(f"No historical data for stage {stage}, using config defaults")
            default_days = config['stages']['historical_duration_days'].get(stage, 21)
            
            return {
                'p25': default_days * 0.6,
                'p50': default_days,
                'p75': default_days * 1.4,
                'p90': default_days * 2.0,
                'mean': default_days
            }
    
    except Exception as e:
        logger.error(f"Error calculating stage benchmarks for stage {stage}: {str(e)}")
        
        return {
            'p25': 10.0,
            'p50': 21.0,
            'p75': 35.0,
            'p90': 50.0,
            'mean': 25.0
        }


# -------------------------------------------------------------------------------------
# SNAPSHOT 6: BATCH OPPORTUNITY RETRIEVAL
# -------------------------------------------------------------------------------------

def get_opportunities_to_process(
    calculation_date: date,
    config: Dict
) -> List[str]:
    """
    Get list of opportunity IDs that need processing for this calculation date.
    
    Includes:
    - All active opportunities (stages 1-5)
    - Recently closed opportunities (within retention window)
    
    Returns:
        List of opportunity IDs (strings)
    """
    
    try:
        active_stages = config['stages']['active_stages']
        closed_stages = config['stages']['closed_stages']
        retention_days = config['retention']['days_to_keep']
        
        # Calculate retention cutoff
        retention_cutoff = calculation_date - timedelta(days=retention_days)
        
        # Single query using UNION for better performance
        query = """
            SELECT id FROM opportunities
            WHERE stage = ANY(:active_stages)
              AND created_date::date <= :calculation_date
            
            UNION
            
            SELECT id FROM opportunities
            WHERE stage = ANY(:closed_stages)
              AND (close_date >= :retention_cutoff OR close_date IS NULL)
              AND created_date::date <= :calculation_date
        """
        
        result = execute_query(query, {
            "active_stages": active_stages,
            "closed_stages": closed_stages,
            "calculation_date": calculation_date,
            "retention_cutoff": retention_cutoff
        })
        
        opportunity_ids = [str(row[0]) for row in result]
        
        logger.info(f"Found {len(opportunity_ids)} opportunities to process for {calculation_date}")
        return opportunity_ids
    
    except Exception as e:
        logger.error(f"Error getting opportunities to process: {str(e)}")
        return []