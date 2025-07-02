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

def get_date_range_list(start_date: date, end_date: date) -> List[date]:
    """
    Generate list of dates in range (inclusive).
    
    Args:
        start_date: Start date
        end_date: End date
        
    Returns:
        List of dates from start to end (inclusive)
    """

    dates = []

    current = start_date

    while current <= end_date:
        dates.append(current)
        current += timedelta(days=1)

    return dates




def validate_date_range(start_date: date, end_date: date) -> bool:
    """
    Validate that date range is logical.
    
    Args:
        start_date: Start date
        end_date: End date
        
    Returns:
        True if valid, False otherwise
        
    Raises:
        ValueError: If date range is invalid
    """

    if start_date > end_date:
        raise ValueError(f"Start date {start_date} is after end date {end_date}")
    

    # warn if range is very large
    days = (end_date - start_date).days + 1

    if days > 365:
        logger.warning(f"⚠️ Large date range: {days} days. Consider batching.")
    
    return True






# ==============================================================================
#  DATA QUALITY CHECKS
# ==============================================================================

def run_quality_checks(
    metrics: dict,
    quality_checks_config: list,
    config: dict
) -> List[str]:
    
    """
    Run data quality checks on metrics.
    
    Supported check types:
    - threshold: Min/max value checks
    - range: Value must be within range
    - null_check: Value should not be null/zero
    - comparison: Compare two metrics
    - percentage: Metric as percentage of another
    
    Args:
        metrics: Sector metrics to validate
        quality_checks_config: List of check definitions
        config: Full config dict
        
    Returns:
        List of quality issues (empty if all pass)

    """

    logger.info("🔍 Running quality checks...")
    
    issues = []
    
    for check in quality_checks_config:
        check_name = check.get('name', 'unknown')
        check_type = check.get('type')
        severity = check.get('severity', 'warning')
        
        try:
            issue = None
            
            # threshold check
            if check_type == 'threshold':
                metric_name = check.get('metric')
                metric_value = metrics.get(metric_name)
                
                if metric_value is None:
                    issue = f"[{severity.upper()}] {check_name}: Metric '{metric_name}' not found"
                else:
                    min_val = check.get('min')
                    max_val = check.get('max')
                    
                    if min_val is not None and metric_value < min_val:
                        issue = f"[{severity.upper()}] {check_name}: {metric_name}={metric_value} below min {min_val}"
                    elif max_val is not None and metric_value > max_val:
                        issue = f"[{severity.upper()}] {check_name}: {metric_name}={metric_value} above max {max_val}"
            

            # range check
            elif check_type == 'range':
                metric_name = check.get('metric')
                metric_value = metrics.get(metric_name)
                min_val = check.get('min')
                max_val = check.get('max')
                
                if metric_value is None:
                    issue = f"[{severity.upper()}] {check_name}: Metric '{metric_name}' not found"
                elif min_val is not None and metric_value < min_val:
                    issue = f"[{severity.upper()}] {check_name}: {metric_name}={metric_value} out of range [{min_val}, {max_val}]"
                elif max_val is not None and metric_value > max_val:
                    issue = f"[{severity.upper()}] {check_name}: {metric_name}={metric_value} out of range [{min_val}, {max_val}]"
            

            # null check
            elif check_type == 'null_check':
                metric_name = check.get('metric')
                metric_value = metrics.get(metric_name)
                
                if metric_value is None or metric_value == 0:
                    issue = f"[{severity.upper()}] {check_name}: {metric_name} is null or zero"
            

            # comparison check
            elif check_type == 'comparison':
                metric1 = check.get('metric1')
                metric2 = check.get('metric2')
                operator = check.get('operator')
                
                val1 = metrics.get(metric1)
                val2 = metrics.get(metric2)
                
                if val1 is None or val2 is None:
                    issue = f"[{severity.upper()}] {check_name}: Metrics not found"
                else:
                    if operator == 'gt' and not (val1 > val2):
                        issue = f"[{severity.upper()}] {check_name}: {metric1}={val1} not > {metric2}={val2}"
                    elif operator == 'lt' and not (val1 < val2):
                        issue = f"[{severity.upper()}] {check_name}: {metric1}={val1} not < {metric2}={val2}"
            
            
            # percentage check
            elif check_type == 'percentage':
                numerator = check.get('numerator')
                denominator = check.get('denominator')
                max_pct = check.get('max_percentage')
                min_pct = check.get('min_percentage')
                
                num_val = metrics.get(numerator, 0)
                denom_val = metrics.get(denominator, 0)
                
                if denom_val == 0:
                    issue = f"[{severity.upper()}] {check_name}: Denominator is zero"
                else:
                    pct = (num_val / denom_val) * 100
                    
                    if max_pct and pct > max_pct:
                        issue = f"[{severity.upper()}] {check_name}: {pct:.1f}% exceeds max {max_pct}%"
                    elif min_pct and pct < min_pct:
                        issue = f"[{severity.upper()}] {check_name}: {pct:.1f}% below min {min_pct}%"
            
            if issue:
                issues.append(issue)
                logger.warning(f"   ⚠️ {issue}")
        

        except Exception as e:
            error = f"[ERROR] {check_name}: {str(e)}"
            issues.append(error)
            logger.error(f"   ❌ {error}")
    

    if not issues:
        logger.info("   ✅ All checks passed")
    else:
        logger.warning(f"   ⚠️ {len(issues)} issues found")
    
    
    return issues