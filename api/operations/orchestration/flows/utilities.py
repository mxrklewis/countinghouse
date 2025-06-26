"""
Flow Utility Functions
==================================================================
Helper functions for flow orchestration.


"""

from typing import List, Set
from datetime import date, timedelta
from datetime import datetime
from api.database.initialize import execute_query, logger



# ==============================================================================
#  MISSING DATE DETECTION
# ==============================================================================

def find_missing_calculation_dates(
    target_table: str,
    start_date: date,
    end_date: date,
    date_column: str = 'calculation_date',
) -> List[date]:
    
    """
    Find missing calculation dates in target table.
        
    Returns:
        List of missing dates (sorted)

    """

    logger.info(f"🔍 Checking for missing dates in {target_table}")
    logger.info(f"   Range: {start_date} to {end_date}")
    

    # generate expected dates
    expected_dates: Set[date] = set()

    current = start_date

    while current <= end_date:
        expected_dates.add(current)
        current += timedelta(days=1)
    

    logger.info(f"   Expected: {len(expected_dates)} dates")
    

    try:
        # query existing dates
        query = f"""
            SELECT DISTINCT {date_column}::date as calc_date
            FROM {target_table}
            WHERE {date_column} BETWEEN '{start_date}' AND '{end_date}'
        """
        
        result = execute_query(
            query,
            {
                "start_date": start_date,
                "end_date": end_date
            }
        )

        existing_dates: Set[date] = {
            row[0] for row in result
        } if result else set()

        logger.info(f"   Existing: {len(existing_dates)} dates")

        # find missing
        missing_dates = sorted(expected_dates - existing_dates)
        
        logger.info(f"   ✅ Missing: {len(missing_dates)} dates")
        

        if missing_dates:
            preview = missing_dates[:10]
            logger.info(f"   📋 Preview: {preview}" + 
                       (f" ... +{len(missing_dates)-10} more" if len(missing_dates) > 10 else ""))
        
        return missing_dates
        

    except Exception as e:
        logger.error(f"❌ Error finding missing dates: {str(e)}")
        raise






# ==============================================================================
#  SUMMARY BUILDERS
# ==============================================================================

def build_sector_summary(
    sector_name: str,
    calculation_date: date,
    execution_time_seconds: float,
    validation_results: dict,
    schema_results: dict,
    storage_stats: dict,
    sector_metrics: dict,
    retention_stats: dict = None,
    errors: List[str] = None
) -> dict:
    """
    Build structured sector summary - PURE PASS THROUGH &  NO indexing
    
    Args:
        sector_name: Sector name
        calculation_date: Date processed
        execution_time_seconds: Execution time
        validation_results: PASS THROUGH (don't index into it)
        schema_results: PASS THROUGH (don't index into it)
        storage_stats: PASS THROUGH (don't index into it)
        sector_metrics: PASS THROUGH (don't index into it)
        retention_stats: PASS THROUGH (don't index into it)
        errors: List of errors
        
    Returns:
        Nested summary dict
    """
    

    # PURE PASS THROUGH - no indexing!
    summary = {
        'sector': sector_name,
        'calculation_date': calculation_date,
        'execution': {
            'duration_seconds': execution_time_seconds,
            'status': 'success' if not errors else 'completed_with_errors',
            'errors': errors or []
        },
        'table_validation': validation_results,
        'setup': schema_results,
        'storage': storage_stats,
        'metrics': sector_metrics,
        'timestamp': None
    }
    
    if retention_stats:
        summary['retention'] = retention_stats
    
    
    # SIMPLE LOGS
    logger.info("=" * 80)
    logger.info(f"📊 FLOW SUMMARY: {sector_name.upper()}")
    logger.info("=" * 80)
    logger.info(f"   Date:                {calculation_date}")
    logger.info(f"   Execution Time:      {execution_time_seconds:.2f}s")
    logger.info(f"   Status:              {summary['execution']['status'].upper()}")
    logger.info("=" * 80)
    
    return summary





def build_master_summary(
    sector_summaries: List[dict],
    overall_start_time = None,
    overall_end_time = None
) -> dict:
    """
    Build master summary - PURE PASS THROUGH & NO indexing
    
    Args:
        sector_summaries: List of sector summaries
        overall_start_time: Overall start time
        overall_end_time: Overall end time
        
    Returns:
        Master summary with nested sector summaries
    """

    logger.info("🎯 Building master summary...")
    

    # calculate duration
    total_duration = 0

    if overall_start_time and overall_end_time:
        total_duration = (overall_end_time - overall_start_time).total_seconds()
    
    else:
        total_duration = sum(s['execution']['duration_seconds'] for s in sector_summaries)


    # if 'execution' is missing, it returns {}, then looks for 'status' in that
    successful = sum(1 for s in sector_summaries if s.get('execution', {}).get('status') == 'success')
    
    failed = len(sector_summaries) - successful
    

    # PURE PASS THROUGH - no assumptions about storage/metrics structure
    master = {
        'execution': {
            'total_duration_seconds': total_duration,
            'total_sectors': len(sector_summaries),
            'successful_sectors': successful,
            'failed_sectors': failed,
            'start_time': overall_start_time.isoformat() if overall_start_time else None,
            'end_time': overall_end_time.isoformat() if overall_end_time else None
        },
        'sectors': sector_summaries,  # PURE PASS THROUGH
        'timestamp': datetime.now().isoformat()
    }
    

    # SIMPLE LOGS
    logger.info("=" * 80)
    logger.info("🎯 MASTER SUMMARY")
    logger.info("=" * 80)
    logger.info(f"   Duration:            {total_duration:.2f}s")
    logger.info(f"   Total Sectors:       {len(sector_summaries)}")
    logger.info(f"   Successful:          {successful}")
    logger.info(f"   Failed:              {failed}")
    logger.info("-" * 80)
    logger.info("   SECTOR BREAKDOWN:")



    for s in sector_summaries:
        icon = "✅" if s.get('execution', {}).get('status') == 'success' else "❌"

        duration = s.get('execution', {}).get('duration_seconds')
        logger.info(f"   {icon} {s['sector']:25} {(duration or 0):>8.2f}s")

    logger.info("=" * 80)
    

    return master






# ==============================================================================
# DATE RANGE HELPERS
# ==============================================================================

