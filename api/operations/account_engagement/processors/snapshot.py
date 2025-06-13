"""
Snapshot layer: data extraction

purpose:
    clean separation of data retrieval from business logic.
    extracts raw activity and transaction snapshots from database.

philosophy:
    - no business logic here
    - no scoring or classification
    - pure data extraction with minimal transformation
    - timestamptz handled via DATE() conversion in sql

exports:
    - fetch_activity_snapshot
    - fetch_transaction_snapshot
"""

from datetime import date, timedelta
from typing import Dict, Any

from api.database.initialize import execute_query, logger



def fetch_activity_snapshot(
    account_id: str,
    calculation_date: date,
    config: dict
) -> Dict[str, Any]:
    """
    extract activity metrics snapshot for a given account and date.
    
    retrieves:
        - email send/receive counts (today)
        - email counts within reply window
        - meeting counts (today)
        - unique contact counts
        - opportunity-linked activity counts
        - total activity counts
        - last activity date
        - recent vs previous activity counts (for trend analysis)
    
    fragile signal consideration:
        - outgoing emails may be under-recorded
        - caller should check reliability before using in calculations
    
    args:
        account_id: target account identifier
        calculation_date: date for which to calculate metrics
        config: full configuration dictionary
    
    returns:
        dictionary containing activity snapshot metrics
        returns empty dict if query fails or no data exists
    """
    
    email_type = config['email_metrics']['activity_type']
    meeting_type = config['meeting_metrics']['activity_type']
    reply_days = config['email_metrics']['reply_window_days']
    
    activity_trend = config['historical_context']['activity_trend']
    recent_days = activity_trend['recent_window_days']
    previous_days = activity_trend['previous_window_days']
    
    recent_start = calculation_date - timedelta(days=recent_days - 1)
    previous_start = calculation_date - timedelta(days=recent_days + previous_days - 1)
    previous_end = calculation_date - timedelta(days=recent_days)
    
    # activity count windows
    activity_windows = config['historical_context']['activity_windows']
    short_term = activity_windows['short_term_days']
    medium_term = activity_windows['medium_term_days']
    
    query = """
        WITH base AS (
            SELECT
                activity_type,
                flow,
                contact_id,
                opportunity_id,
                DATE(activity_date) AS local_date
            FROM activities
            WHERE account_id = :account_id
        )
        SELECT
            COUNT(*) FILTER (
                WHERE activity_type = :email_type 
                AND flow = 'outgoing' 
                AND local_date = :calc_date
            ) AS emails_sent,
            
            COUNT(*) FILTER (
                WHERE activity_type = :email_type 
                AND flow = 'incoming' 
                AND local_date = :calc_date
            ) AS emails_received,
            
            COUNT(*) FILTER (
                WHERE activity_type = :email_type 
                AND flow = 'incoming'
                AND local_date >= :calc_date - :reply_days
            ) AS inbound_window,
            
            COUNT(*) FILTER (
                WHERE activity_type = :email_type 
                AND flow = 'outgoing'
                AND local_date >= :calc_date - :reply_days
            ) AS outbound_window,
            
            COUNT(*) FILTER (
                WHERE activity_type = :meeting_type 
                AND local_date = :calc_date
            ) AS meetings_count,
            
            COUNT(DISTINCT contact_id) AS unique_contacts,
            
            COUNT(*) FILTER (
                WHERE opportunity_id IS NOT NULL
            ) AS opportunity_activities,
            
            COUNT(*) AS total_activities,
            
            MAX(local_date) AS last_activity_date,
            
            COUNT(*) FILTER (
                WHERE local_date >= :recent_start
            ) AS recent_activity,
            
            COUNT(*) FILTER (
                WHERE local_date >= :previous_start 
                AND local_date < :previous_end
            ) AS previous_activity,
            
            -- velocity metrics: activity counts by window
            COUNT(*) FILTER (
                WHERE local_date >= :calc_date - :short_term
            ) AS activities_7d,
            
            COUNT(*) FILTER (
                WHERE local_date >= :calc_date - :medium_term
            ) AS activities_30d
        FROM base;
    """
    
    params = {
        'account_id': account_id,
        'email_type': email_type,
        'meeting_type': meeting_type,
        'calc_date': calculation_date,
        'reply_days': reply_days,
        'recent_start': recent_start,
        'previous_start': previous_start,
        'previous_end': previous_end,
        'short_term': short_term,
        'medium_term': medium_term
    }
    
    try:
        result = execute_query(query, params)
        
        if not result or not result[0]:
            logger.warning(f"no activity data found for account {account_id}")
            return {}
        
        keys = [
            'emails_sent',
            'emails_received',
            'inbound_window',
            'outbound_window',
            'meetings_count',
            'unique_contacts',
            'opportunity_activities',
            'total_activities',
            'last_activity_date',
            'recent_activity',
            'previous_activity',
            'activities_7d',
            'activities_30d'
        ]
        
        snapshot = dict(zip(keys, result[0]))
        logger.debug(f"activity snapshot retrieved for account {account_id}: {snapshot}")
        
        return snapshot
    
    except Exception as e:
        logger.error(f"activity snapshot failed for account {account_id}: {e}")
        return {}




