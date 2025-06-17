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

