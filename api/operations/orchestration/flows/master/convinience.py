"""
Master Convenience Flows
================================================================================
Master-level wrappers for backfill, replay, catchup, and health check flows.

These run convenience flows across MULTIPLE sectors.
"""

from typing import List, Dict, Callable, Any
from datetime import date, datetime

from prefect import flow, task
from api.database.initialize import logger


# import from other modules
from api.operations.orchestration.flows.sector.convinience import (
    enhanced_sector_backfill_flow,
    enhanced_sector_replay_flow,
    enhanced_sector_catchup_flow,
    enhanced_sector_health_check_flow
)



#==============================================================================
#  MASTER BACKFILL FLOW
#==============================================================================

@task

def master_backfill_flow(
    sectors_to_run: List[str],
    sector_functions_map: Dict[str, Dict[str, Callable]],
    start_date: date,
    end_date: date,
    inter_date_delay: float = 1.0,
    base_config_name: str = 'base_config.yaml'

) -> Dict[str, Any]:
    
    """
    Master backfill flow - backfill multiple sectors for a date range.
    
    Args:
        sectors_to_run: List of sector names
        sector_functions_map: Dict mapping sectors to their functions
        start_date: Start date (inclusive)
        end_date: End date (inclusive)
        inter_date_delay: Delay between dates (seconds)
        base_config_name: Base config filename
        
    Returns:
        Master summary with all sector backfill results
        
    """

    overall_start_time = datetime.now()
    
    total_days = (end_date - start_date).days + 1
    
    logger.info("=" * 80)
    logger.info("🔄 MASTER BACKFILL FLOW - STARTING")
    logger.info("=" * 80)
    logger.info(f"   Date Range:          {start_date} to {end_date}")
    logger.info(f"   Total Days:          {total_days}")
    logger.info(f"   Sectors to Run:      {len(sectors_to_run)}")
    logger.info(f"   Sector List:         {', '.join(sectors_to_run)}")
    logger.info(f"   Inter-Date Delay:    {inter_date_delay}s")
    logger.info("=" * 80)
    

    sector_results = []
    
    # loop through each sector
    for idx, sector_name in enumerate(sectors_to_run, 1):

        logger.info(f"\n{'='*80}")
        logger.info(f"🔄 SECTOR {idx}/{len(sectors_to_run)}: {sector_name.upper()} - BACKFILL")
        logger.info("=" * 80)
        

        try:
            # get functions for this sector
            sector_funcs = sector_functions_map.get(sector_name)
            
            if not sector_funcs:
                error_msg = f"No functions defined for sector: {sector_name}"
                logger.error(f"❌ {error_msg}")
                sector_results.append({
                    'sector': sector_name,
                    'status': 'failed',
                    'error': error_msg,
                    'successful': 0,
                    'failed': total_days,
                    'total_dates': total_days
                })
                continue
            

            # run backfill for this sector
            logger.info(f"   🚀 Starting backfill for {sector_name}...")
            

            result = enhanced_sector_backfill_flow(
                sector_name=sector_name,
                start_date=start_date,
                end_date=end_date,
                processor_fn=sector_funcs.get('processor'),
                upsert_fn=sector_funcs.get('upsert'),
                metric_extractor_fn=sector_funcs.get('metrics'),
                inter_date_delay=inter_date_delay,
                base_config_name=base_config_name
            )
            
            sector_results.append(result)
            
            # log completion
            logger.info(f"\n   ✅ {sector_name.upper()} BACKFILL COMPLETE")
            logger.info(f"   • Total Dates:    {result.get('total_dates', 0)}")
            logger.info(f"   • Successful:     {result.get('successful', 0)}")
            logger.info(f"   • Failed:         {result.get('failed', 0)}")


        except Exception as e:
            logger.error(f"❌ Exception in {sector_name} backfill: {str(e)}")
            sector_results.append({
                'sector': sector_name,
                'status': 'failed',
                'error': str(e),
                'successful': 0,
                'failed': total_days,
                'total_dates': total_days
            })
    

    overall_end_time = datetime.now()
    

    # build summary
    total_successful = sum(r.get('successful', 0) for r in sector_results)
    total_failed = sum(r.get('failed', 0) for r in sector_results)
    
    master_summary = {
        'flow_type': 'master_backfill',
        'start_date': start_date,
        'end_date': end_date,
        'total_days': total_days,
        'execution': {
            'total_duration_seconds': (overall_end_time - overall_start_time).total_seconds(),
            'total_sectors': len(sectors_to_run),
            'start_time': overall_start_time.isoformat(),
            'end_time': overall_end_time.isoformat()
        },
        'aggregate_results': {
            'total_date_sector_combinations': len(sectors_to_run) * total_days,
            'total_successful': total_successful,
            'total_failed': total_failed
        },
        'sectors': sector_results,
        'timestamp': datetime.now().isoformat()
    }
    

    # final log
    logger.info("\n" + "=" * 80)
    logger.info("🔄 MASTER BACKFILL FLOW - COMPLETE")
    logger.info("=" * 80)
    logger.info(f"   Total Duration:      {master_summary['execution']['total_duration_seconds']:.2f}s")
    logger.info(f"   Sectors Processed:   {len(sectors_to_run)}")
    logger.info(f"   Date Range:          {start_date} to {end_date} ({total_days} days)")
    logger.info(f"   Total Successful:    {total_successful}/{len(sectors_to_run) * total_days}")
    logger.info(f"   Total Failed:        {total_failed}/{len(sectors_to_run) * total_days}")
    logger.info("=" * 80)
    
    return master_summary







#==============================================================================
#  MASTER REPLAY FLOW
#==============================================================================

@task

def master_replay_flow(
    sectors_to_run: List[str],
    sector_functions_map: Dict[str, Dict[str, Callable]],
    dates_to_replay: List[date],
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    """
    Master replay flow - replay specific dates for multiple sectors.
    
    Args:
        sectors_to_run: List of sector names
        sector_functions_map: Dict mapping sectors to their functions
        dates_to_replay: List of specific dates to re-process
        base_config_name: Base config filename
        
    Returns:
        Master summary with all sector replay results

    """

    overall_start_time = datetime.now()
    
    logger.info("=" * 80)
    logger.info("🔁 MASTER REPLAY FLOW - STARTING")
    logger.info("=" * 80)
    logger.info(f"   Dates to Replay:     {len(dates_to_replay)}")
    logger.info(f"   Date List:           {dates_to_replay}")
    logger.info(f"   Sectors to Run:      {len(sectors_to_run)}")
    logger.info(f"   Sector List:         {', '.join(sectors_to_run)}")
    logger.info("=" * 80)
    

    sector_results = []
    
    # loop through each sector
    for idx, sector_name in enumerate(sectors_to_run, 1):

        logger.info(f"\n{'='*80}")
        logger.info(f"🔁 SECTOR {idx}/{len(sectors_to_run)}: {sector_name.upper()} - REPLAY")
        logger.info("=" * 80)
        

        try:
            # get functions
            sector_funcs = sector_functions_map.get(sector_name)
            
            if not sector_funcs:
                error_msg = f"No functions defined for sector: {sector_name}"
                logger.error(f"❌ {error_msg}")
                sector_results.append({
                    'sector': sector_name,
                    'status': 'failed',
                    'error': error_msg,
                    'successful': 0,
                    'failed': len(dates_to_replay)
                })
                continue
            
            # run replay
            logger.info(f"   🚀 Starting replay for {sector_name}...")
            
            result = enhanced_sector_replay_flow(
                sector_name=sector_name,
                dates_to_replay=dates_to_replay,
                processor_fn=sector_funcs.get('processor'),
                upsert_fn=sector_funcs.get('upsert'),
                metric_extractor_fn=sector_funcs.get('metrics'),
                base_config_name=base_config_name
            )
            
            sector_results.append(result)
            
            logger.info(f"\n   ✅ {sector_name.upper()} REPLAY COMPLETE")
            logger.info(f"   • Successful:     {result.get('successful', 0)}/{len(dates_to_replay)}")
            logger.info(f"   • Failed:         {result.get('failed', 0)}/{len(dates_to_replay)}")


        except Exception as e:
            logger.error(f"❌ Exception in {sector_name} replay: {str(e)}")
            sector_results.append({
                'sector': sector_name,
                'status': 'failed',
                'error': str(e),
                'successful': 0,
                'failed': len(dates_to_replay)
            })
    

    overall_end_time = datetime.now()
    

    # build summary
    total_successful = sum(r.get('successful', 0) for r in sector_results)
    total_failed = sum(r.get('failed', 0) for r in sector_results)
    
    master_summary = {
        'flow_type': 'master_replay',
        'dates_replayed': dates_to_replay,
        'execution': {
            'total_duration_seconds': (overall_end_time - overall_start_time).total_seconds(),
            'total_sectors': len(sectors_to_run)
        },
        'aggregate_results': {
            'total_replays': len(sectors_to_run) * len(dates_to_replay),
            'total_successful': total_successful,
            'total_failed': total_failed
        },
        'sectors': sector_results,
        'timestamp': datetime.now().isoformat()
    }
    
    logger.info("\n" + "=" * 80)
    logger.info("🔁 MASTER REPLAY FLOW - COMPLETE")
    logger.info("=" * 80)
    logger.info(f"   Total Successful:    {total_successful}")
    logger.info(f"   Total Failed:        {total_failed}")
    logger.info("=" * 80)
    
    return master_summary







#==============================================================================
#  MASTER CATCHUP FLOW
#==============================================================================

@task

def master_catchup_flow(
    sectors_to_run: List[str],
    sector_functions_map: Dict[str, Dict[str, Callable]],
    start_date: date,
    end_date: date,
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    
    """
    Master catchup flow - intelligently find and fill missing dates for multiple sectors.
        
    Example:
        >>> master = master_catchup_flow(
        ...     sectors_to_run=['account_engagement', 'deal_health'],
        ...     sector_functions_map=sectors_map,
        ...     start_date=date(2025, 1, 1),
        ...     end_date=date(2025, 1, 31)
        ... )
    """

    overall_start_time = datetime.now()
    
    logger.info("=" * 80)
    logger.info("📈 MASTER CATCHUP FLOW - STARTING")
    logger.info("=" * 80)
    logger.info(f"   Date Range:          {start_date} to {end_date}")
    logger.info(f"   Sectors to Run:      {len(sectors_to_run)}")
    logger.info(f"   Sector List:         {', '.join(sectors_to_run)}")
    logger.info("=" * 80)
    

    sector_results = []
    
    # loop through each sector
    for idx, sector_name in enumerate(sectors_to_run, 1):

        logger.info(f"\n{'='*80}")
        logger.info(f"📈 SECTOR {idx}/{len(sectors_to_run)}: {sector_name.upper()} - CATCHUP")
        logger.info("=" * 80)
        

        try:
            # get functions
            sector_funcs = sector_functions_map.get(sector_name)
            
            if not sector_funcs:
                error_msg = f"No functions defined for sector: {sector_name}"
                logger.error(f"❌ {error_msg}")
                sector_results.append({
                    'sector': sector_name,
                    'status': 'failed',
                    'error': error_msg,
                    'missing_dates': []
                })
                continue
            

            # run catchup
            logger.info(f"   🚀 Starting catchup for {sector_name}...")
            
            result = enhanced_sector_catchup_flow(
                sector_name=sector_name,
                start_date=start_date,
                end_date=end_date,
                processor_fn=sector_funcs.get('processor'),
                upsert_fn=sector_funcs.get('upsert'),
                metric_extractor_fn=sector_funcs.get('metrics'),
                base_config_name=base_config_name
            )
            

            sector_results.append(result)
            
            missing_count = len(result.get('missing_dates', []))
            logger.info(f"\n   ✅ {sector_name.upper()} CATCHUP COMPLETE")
            logger.info(f"   • Missing Dates Found: {missing_count}")
            
            
            if missing_count > 0:
                logger.info(f"   • All missing dates filled successfully")
            
            else:
                logger.info(f"   • No missing dates - data is complete!")


        except Exception as e:
            logger.error(f"❌ Exception in {sector_name} catchup: {str(e)}")
            sector_results.append({
                'sector': sector_name,
                'status': 'failed',
                'error': str(e),
                'missing_dates': []
            })


    overall_end_time = datetime.now()
    

    # build summary
    total_missing_dates = sum(len(r.get('missing_dates', [])) for r in sector_results)
    
    master_summary = {
        'flow_type': 'master_catchup',
        'start_date': start_date,
        'end_date': end_date,
        'execution': {
            'total_duration_seconds': (overall_end_time - overall_start_time).total_seconds(),
            'total_sectors': len(sectors_to_run)
        },
        'aggregate_results': {
            'total_missing_dates_found': total_missing_dates,
            'total_missing_dates_filled': total_missing_dates
        },
        'sectors': sector_results,
        'timestamp': datetime.now().isoformat()
    }


    logger.info("\n" + "=" * 80)
    logger.info("📈 MASTER CATCHUP FLOW - COMPLETE")
    logger.info("=" * 80)
    logger.info(f"   Total Missing Dates:  {total_missing_dates}")
    logger.info("=" * 80)
    
    return master_summary







#==============================================================================
#  MASTER HEALTH CHECK FLOW
#==============================================================================

@task

def master_health_check_flow(
    sectors_to_run: List[str],
    sector_functions_map: Dict[str, Dict[str, Callable]],
    calculation_date: date = None,
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    
    """
    Master health check flow - validate data quality for multiple sectors.
        
    Example:
        >>> master = master_health_check_flow(
        ...     sectors_to_run=['account_engagement', 'deal_health'],
        ...     sector_functions_map=sectors_map,
        ...     calculation_date=date.today()
        ... )
    """

    overall_start_time = datetime.now()
    
    if calculation_date is None:
        calculation_date = date.today()
    

    logger.info("=" * 80)
    logger.info("🏥 MASTER HEALTH CHECK FLOW - STARTING")
    logger.info("=" * 80)
    logger.info(f"   Date:                {calculation_date}")
    logger.info(f"   Sectors to Check:    {len(sectors_to_run)}")
    logger.info(f"   Sector List:         {', '.join(sectors_to_run)}")
    logger.info("=" * 80)
    

    sector_results = []
    

    # loop through each sector
    for idx, sector_name in enumerate(sectors_to_run, 1):

        logger.info(f"\n{'='*80}")
        logger.info(f"🏥 SECTOR {idx}/{len(sectors_to_run)}: {sector_name.upper()} - HEALTH CHECK")
        logger.info("=" * 80)
        
        try:
            # get functions
            sector_funcs = sector_functions_map.get(sector_name)
            
            if not sector_funcs or not sector_funcs.get('metrics'):
                error_msg = f"No metric extractor for sector: {sector_name}"
                logger.error(f"❌ {error_msg}")
                sector_results.append({
                    'sector': sector_name,
                    'status': 'error',
                    'error': error_msg,
                    'quality_issues': []
                })
                continue
            

            # run health check
            result = enhanced_sector_health_check_flow(
                sector_name=sector_name,
                calculation_date=calculation_date,
                metric_extractor_fn=sector_funcs.get('metrics'),
                base_config_name=base_config_name
            )
            
            sector_results.append(result)
            

            # log result
            status_icon = "✅" if result['status'] == 'healthy' else "⚠️"
            
            logger.info(f"\n   {status_icon} {sector_name.upper()} HEALTH CHECK")
            logger.info(f"   • Status: {result['status'].upper()}")
            

            if result.get('quality_issues'):
                logger.warning(f"   • Issues Found: {len(result['quality_issues'])}")
                
                for issue in result['quality_issues'][:5]:  # Show first 5
                    logger.warning(f"      • {issue}")
            
            else:
                logger.info(f"   • No issues found - data is healthy!")


        except Exception as e:
            logger.error(f"❌ Exception in {sector_name} health check: {str(e)}")
            sector_results.append({
                'sector': sector_name,
                'status': 'error',
                'error': str(e),
                'quality_issues': []
            })
    

    overall_end_time = datetime.now()
    

    # build summary
    healthy_sectors = sum(1 for r in sector_results if r.get('status') == 'healthy')
    total_issues = sum(len(r.get('quality_issues', [])) for r in sector_results)
    
    master_summary = {
        'flow_type': 'master_health_check',
        'calculation_date': calculation_date,
        'execution': {
            'total_duration_seconds': (overall_end_time - overall_start_time).total_seconds(),
            'total_sectors': len(sectors_to_run),
            'healthy_sectors': healthy_sectors,
            'unhealthy_sectors': len(sectors_to_run) - healthy_sectors
        },
        'aggregate_results': {
            'total_quality_issues': total_issues
        },
        'sectors': sector_results,
        'timestamp': datetime.now().isoformat()
    }
    

    logger.info("\n" + "=" * 80)
    logger.info("🏥 MASTER HEALTH CHECK FLOW - COMPLETE")
    logger.info("=" * 80)
    logger.info(f"   Healthy Sectors:      {healthy_sectors}/{len(sectors_to_run)}")
    logger.info(f"   Total Issues Found:   {total_issues}")
    logger.info("=" * 80)
    
    return master_summary