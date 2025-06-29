"""
Sector Flows - Convenience Orchestration
==============================================================
Generic convinience flow templates that work for any sector.

"""

from typing import Dict, List, Callable, Any, Optional
from datetime import date, datetime, timedelta

from prefect import flow, task
from api.database.initialize import logger

import time


# import tasks
from api.operations.orchestration.flows.tasks import (
    load_configs,
)


from api.operations.orchestration.flows.sector.main import sector_daily_flow
from api.operations.orchestration.flows.sector.enhanced import enhanced_flow_wrapper

from api.operations.orchestration.flows.utilities import find_missing_calculation_dates, run_quality_checks



# ==============================================================================
#  CONVENIENCE FLOW 1: Backfill (Date Range)
# ==============================================================================

@flow(
    name="sector_backfill",
    description="Backfill sector data for a date range",
    log_prints=True
)

def enhanced_sector_backfill_flow(
    sector_name: str,
    start_date: date,
    end_date: date,
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    inter_date_delay: float = 1.0,
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    
    """
    Enhanced backfill flow - auto-detects config paths.
    """

    return enhanced_flow_wrapper(
        flow_fn=sector_backfill_flow,
        sector_name=sector_name,
        base_config_name=base_config_name,
        start_date=start_date,
        end_date=end_date,
        processor_fn=processor_fn,
        upsert_fn=upsert_fn,
        metric_extractor_fn=metric_extractor_fn,
        inter_date_delay=inter_date_delay
    )



@task 
def sector_backfill_flow(
    sector_name: str,
    start_date: date,
    end_date: date,
    pipeline_config_path: str,
    metrics_config_path: str,
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    root_config_path: str = None,
    inter_date_delay: float = 1.0
) -> Dict[str, Any]:
    
    """
    Backfill data for a date range.
        
    Returns: Aggregate summary for all dates
    """

    logger.info("=" * 70)
    logger.info(f"🔄 BACKFILL FLOW: {sector_name.upper()}")
    logger.info(f"📅 Date Range: {start_date} to {end_date}")
    logger.info("=" * 70)
    

    summaries = []

    current_date = start_date
    total_days = (end_date - start_date).days + 1
    

    while current_date <= end_date:

        day_num = (current_date - start_date).days + 1
        logger.info(f"\n📅 Processing date {day_num}/{total_days}: {current_date}")
        
        try:
            summary = sector_daily_flow(
                sector_name,
                current_date,
                pipeline_config_path,
                metrics_config_path,
                processor_fn,
                upsert_fn,
                metric_extractor_fn,
                root_config_path
            )
            summaries.append(summary)
            
            # Inter-date delay
            if current_date < end_date:
                time.sleep(inter_date_delay)


        except Exception as e:
            logger.error(f"❌ Error processing {current_date}: {str(e)}")
            summaries.append({
                'status': 'failed',
                'error': str(e),
                'sector': sector_name,
                'calculation_date': current_date,
                'timestamp': datetime.now()
            })
        
        current_date += timedelta(days=1)
    

    # aggregate results
    successful = sum(1 for s in summaries if s.get('status') == 'success')
    failed = sum(1 for s in summaries if s.get('status') == 'failed')
    
    logger.info("=" * 70)
    logger.info("📊 BACKFILL SUMMARY")
    logger.info("=" * 70)
    logger.info(f"   Total Dates:     {total_days}")
    logger.info(f"   Successful:      {successful}")
    logger.info(f"   Failed:          {failed}")
    logger.info("=" * 70)
    

    return {
        'sector': sector_name,
        'start_date': start_date,
        'end_date': end_date,
        'total_dates': total_days,
        'successful': successful,
        'failed': failed,
        'summaries': summaries,
        'timestamp': datetime.now()
    }






# ==============================================================================
#  CONVENIENCE FLOW 2: Replay (Re-process specific dates)
# ==============================================================================

@flow(
    name="sector_replay",
    description="Re-process specific dates (for corrections)",
    log_prints=True
)

def enhanced_sector_replay_flow(
    sector_name: str,
    dates_to_replay: List[date],
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    
    """
    Enhanced replay flow - auto-detects config paths.
    """

    return enhanced_flow_wrapper(
        flow_fn=sector_replay_flow,
        sector_name=sector_name,
        base_config_name=base_config_name,
        dates_to_replay=dates_to_replay,
        processor_fn=processor_fn,
        upsert_fn=upsert_fn,
        metric_extractor_fn=metric_extractor_fn
    )




@task
def sector_replay_flow(
    sector_name: str,
    dates_to_replay: List[date],
    pipeline_config_path: str,
    metrics_config_path: str,
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    root_config_path: str = None
) -> Dict[str, Any]:
    
    """
    Re-process specific dates (useful for corrections/bug fixes).
        
    Returns: Aggregate summary

    """

    logger.info("=" * 70)
    logger.info(f"🔁 REPLAY FLOW: {sector_name.upper()}")
    logger.info(f"📅 Dates to replay: {len(dates_to_replay)}")
    logger.info("=" * 70)
    

    summaries = []
    
    for idx, replay_date in enumerate(dates_to_replay, 1):
        logger.info(f"\n🔁 Replaying date {idx}/{len(dates_to_replay)}: {replay_date}")
        
        try:
            summary = sector_daily_flow(
                sector_name,
                replay_date,
                pipeline_config_path,
                metrics_config_path,
                processor_fn,
                upsert_fn,
                metric_extractor_fn,
                root_config_path
            )
            summaries.append(summary)
            

        except Exception as e:
            logger.error(f"❌ Error replaying {replay_date}: {str(e)}")
            summaries.append({
                'status': 'failed',
                'error': str(e),
                'sector': sector_name,
                'calculation_date': replay_date,
                'timestamp': datetime.now()
            })
    

    successful = sum(1 for s in summaries if s.get('status') == 'success')
    
    logger.info("=" * 70)
    logger.info(f"✅ Replayed {successful}/{len(dates_to_replay)} dates successfully")
    logger.info("=" * 70)
    

    return {
        'sector': sector_name,
        'dates_replayed': dates_to_replay,
        'successful': successful,
        'failed': len(dates_to_replay) - successful,
        'summaries': summaries,
        'timestamp': datetime.now()
    }






# ==============================================================================
#  CONVENIENCE FLOW 3: Incremental Catchup (Fill gaps)
# ==============================================================================

@flow(
    name="sector_catchup",
    description="Fill missing dates in data (incremental catchup)",
    log_prints=True
)

def enhanced_sector_catchup_flow(
    sector_name: str,
    start_date: date,
    end_date: date,
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    
    """
    Enhanced catchup flow - auto-detects config paths.
    """

    return enhanced_flow_wrapper(
        flow_fn=sector_catchup_flow,
        sector_name=sector_name,
        base_config_name=base_config_name,
        start_date=start_date,
        end_date=end_date,
        processor_fn=processor_fn,
        upsert_fn=upsert_fn,
        metric_extractor_fn=metric_extractor_fn
    )



@task
def sector_catchup_flow(
    sector_name: str,
    start_date: date,
    end_date: date,
    pipeline_config_path: str,
    metrics_config_path: str,
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    root_config_path: str = None
) -> Dict[str, Any]:
    
    """
    Identify and process missing dates in data (incremental catchup).
    
    This checks which dates are missing data and only processes those.
        
    Returns: Catchup summary
    """

    logger.info("=" * 70)

    logger.info(f"📈 CATCHUP FLOW: {sector_name.upper()}")
    logger.info(f"📅 Checking range: {start_date} to {end_date}")

    logger.info("=" * 70)
    

    # load config to get target table
    config = load_configs(
        pipeline_config_path,
        metrics_config_path,
        root_config_path
    )
    
    
    missing_dates = find_missing_calculation_dates(
        target_table=config['target_table'],
        start_date=start_date,
        end_date=end_date,
        date_column='calculation_date'  # configurable if needed
    )
    

    if not missing_dates:
        logger.info("✅ No missing dates found - data is up to date")
        return {
            'sector': sector_name,
            'start_date': start_date,
            'end_date': end_date,
            'missing_dates': [],
            'message': 'No missing dates found',
            'timestamp': datetime.now()
        }
    
    logger.info(f"📋 Found {len(missing_dates)} missing dates to process")
    

    # use replay flow to process missing dates
    return sector_replay_flow(
        sector_name,
        missing_dates,
        pipeline_config_path,
        metrics_config_path,
        processor_fn,
        upsert_fn,
        metric_extractor_fn,
        root_config_path
    )







# ==============================================================================
#  CONVENIENCE FLOW 4: Health Check (Validate data quality)
# ==============================================================================


@flow(
    name="sector_health_check",
    description="Validate data quality for a date (no writes)",
    log_prints=True
)

def enhanced_sector_health_check_flow(
    sector_name: str,
    calculation_date: date,
    metric_extractor_fn: Optional[Callable] = None,
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    
    """
    Enhanced health check flow - auto-detects config paths.
    """

    return enhanced_flow_wrapper(
        flow_fn=sector_health_check_flow,
        sector_name=sector_name,
        base_config_name=base_config_name,
        calculation_date=calculation_date,
        metric_extractor_fn=metric_extractor_fn
    )



@task
def sector_health_check_flow(
    sector_name: str,
    calculation_date: date,
    pipeline_config_path: str,
    metrics_config_path: str,
    metric_extractor_fn: Optional[Callable] = None,
    root_config_path: str = None
) -> Dict[str, Any]:
    
    """
    Health check - validate data quality without processing/writing.
        
    Returns: Health check summary
    """

    logger.info("=" * 70)
    logger.info(f"🏥 HEALTH CHECK: {sector_name.upper()}")
    logger.info(f"📅 Date: {calculation_date}")
    logger.info("=" * 70)
    

    try:
        # load config
        config = load_configs(
            pipeline_config_path,
            metrics_config_path,
            root_config_path
        )
        

        # extract metrics
        if metric_extractor_fn:
            metrics = metric_extractor_fn(calculation_date, config)
        

        quality_checks_config = config.get('data_quality_checks', [])
        quality_issues = run_quality_checks(metrics, quality_checks_config, config)
        
        status = 'healthy' if not quality_issues else 'issues_found'
        

        logger.info("=" * 70)
        logger.info(f"📊 HEALTH CHECK RESULTS: {status.upper()}")
        logger.info("=" * 70)


        for key, value in metrics.items():
            logger.info(f"   {key}: {value}")

        if quality_issues:
            logger.warning("⚠️ Quality Issues Found:")
            for issue in quality_issues:
                logger.warning(f"   • {issue}")

        logger.info("=" * 70)
        

        return {
            'sector': sector_name,
            'calculation_date': calculation_date,
            'status': status,
            'metrics': metrics,
            'quality_issues': quality_issues,
            'timestamp': datetime.now()
        }
       
        
    except Exception as e:
        logger.error(f"❌ Health check failed: {str(e)}")
        return {
            'sector': sector_name,
            'calculation_date': calculation_date,
            'status': 'error',
            'error': str(e),
            'timestamp': datetime.now()
        }