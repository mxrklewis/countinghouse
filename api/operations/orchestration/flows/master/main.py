"""
Master Daily Flow 
===============================================================
Orchestrates daily processing for multiple sectors and generates master summary.

"""

from typing import List, Dict, Callable, Any
from datetime import date, datetime, timedelta

from prefect import flow, task

from api.database.initialize import logger


# import from other modules
from api.operations.orchestration.flows.sector.main import enhanced_sector_daily_flow
from api.operations.orchestration.flows.utilities import build_master_summary


# ==============================================================================
# MASTER DAILY FLOW
# ==============================================================================

@task

def master_daily_flow(
    sectors_to_run: List[str],
    sector_functions_map: Dict[str, Dict[str, Callable]],
    calculation_date: date = None,
    base_config_name: str = 'base_config.yaml'

) -> Dict[str, Any]:
    
    """
    Master flow that runs daily processing for multiple sectors.
    
    This is the TOP-LEVEL orchestrator that:
        1. Takes a LIST of sectors to process
        2. Loops through each sector
        3. Runs sector_daily_flow_simple for each
        4. Collects all sector summaries
        5. Builds comprehensive master summary
    
        
    Args:
        sectors_to_run: List of sector names to process
                       Example: ['account_engagement', 'deal_health']
        
        sector_functions_map: Dict mapping sector names to their functions
                             Example:
                             {
                                 'account_engagement': {
                                     'processor': process_account_engagement_data,
                                     'upsert': upsert_account_engagement_records,
                                     'metrics': extract_account_engagement_metrics
                                 },
                                 'deal_health': {
                                     'processor': process_deal_health_data,
                                     'upsert': upsert_deal_health_records,
                                     'metrics': extract_deal_health_metrics
                                 }
                             }
        
        calculation_date: Date to process (default: yesterday)
        
        base_config_name: Base config filename (default: 'base_config.yaml')
        
    """

    overall_start_time = datetime.now()
    

    # default to yesterday if no date provided
    if calculation_date is None:
        calculation_date = (datetime.now() - timedelta(days=1)).date()
    

    logger.info("=" * 80)
    logger.info("🎯 MASTER DAILY FLOW - STARTING")
    logger.info("=" * 80)
    logger.info(f"   Date:                {calculation_date}")
    logger.info(f"   Sectors to Run:      {len(sectors_to_run)}")
    logger.info(f"   Sector List:         {', '.join(sectors_to_run)}")
    logger.info(f"   Base Config:         {base_config_name}")
    logger.info("=" * 80)
    
    sector_summaries = []
    


    #=========================================================================
    #  MAIN LOOP: Process Each Sector
    #=========================================================================
    
    for idx, sector_name in enumerate(sectors_to_run, 1):

        logger.info(f"\n{'='*80}")
        logger.info(f"📊 SECTOR {idx}/{len(sectors_to_run)}: {sector_name.upper()}")
        logger.info("=" * 80)
        

        try:
            # get functions for this sector
            sector_funcs = sector_functions_map.get(sector_name)
            
            # validate that functions exist for this sector
            if not sector_funcs:
                error_msg = f"No functions defined for sector: {sector_name}"
                logger.error(f"❌ {error_msg}")
                
                # add failed summary
                sector_summaries.append({
                    'sector': sector_name,
                    'calculation_date': calculation_date,
                    'execution': {
                        'duration_seconds': 0,
                        'status': 'failed',
                        'errors': [error_msg]
                    },
                    'storage': {
                        'records_inserted': 0,
                        'records_updated': 0,
                        'records_errored': 0,
                        'total_records_processed': 0
                    },
                    'metrics': {},
                    'timestamp': datetime.now()
                })
                continue
            

            # extract functions
            processor_fn = sector_funcs.get('processor')
            upsert_fn = sector_funcs.get('upsert')
            metric_extractor_fn = sector_funcs.get('metrics')
            

            # validate required functions
            if not processor_fn or not upsert_fn:
                error_msg = f"Missing required functions for sector: {sector_name}"
                logger.error(f"❌ {error_msg}")
                
                sector_summaries.append({
                    'sector': sector_name,
                    'calculation_date': calculation_date,
                    'execution': {
                        'duration_seconds': 0,
                        'status': 'failed',
                        'errors': [error_msg]
                    },
                    'storage': {
                        'records_inserted': 0,
                        'records_updated': 0,
                        'records_errored': 0,
                        'total_records_processed': 0
                    },
                    'metrics': {},
                    'timestamp': datetime.now()
                })
                continue
            

            logger.info(f"   ✅ Functions loaded for {sector_name}")
            logger.info(f"   • Processor:  {processor_fn.__name__}")
            logger.info(f"   • Upsert:     {upsert_fn.__name__}")
                   
            if metric_extractor_fn:
                logger.info(f"   • Metrics:    {metric_extractor_fn.__name__}")
            


            # run daily flow for this sector
            logger.info(f"\n   🚀 Starting daily flow for {sector_name}...")
            
            summary = enhanced_sector_daily_flow(
                sector_name=sector_name,
                calculation_date=calculation_date,
                processor_fn=processor_fn,
                upsert_fn=upsert_fn,
                metric_extractor_fn=metric_extractor_fn,
                base_config_name=base_config_name
            )
            
            sector_summaries.append(summary)
            


            # log sector completion
            status = summary.get('execution', {}).get('status')

            status_icon = "✅" if status == 'success' else "❌"
            
            logger.info(f"\n   {status_icon} {sector_name.upper()} COMPLETED")
            logger.info(f"   • Status:             {status.upper()}")
            logger.info(f"   • Duration:           {summary['execution']['duration_seconds']:.2f}s")
            
            if summary['execution'].get('errors'):
                logger.warning(f"   ⚠️ Errors encountered:")
                for error in summary['execution']['errors']:
                    logger.warning(f"      • {error}")


        except Exception as e:
            logger.error(f"❌ EXCEPTION while processing {sector_name}: {str(e)}")
            logger.exception(e)  # log full traceback
            
            # add failed summary
            sector_summaries.append({
                'sector': sector_name,
                'calculation_date': calculation_date,
                'execution': {
                    'duration_seconds': 0,
                    'status': 'failed',
                    'errors': [f"Exception: {str(e)}"]
                },
                'storage': {
                    'records_inserted': 0,
                    'records_updated': 0,
                    'records_errored': 0,
                    'total_records_processed': 0
                },
                'metrics': {},
                'timestamp': datetime.now()
            })
    
    overall_end_time = datetime.now()
    


    #=========================================================================
    #  BUILD MASTER SUMMARY
    #=========================================================================
    
    logger.info("\n" + "=" * 80)
    logger.info("🎯 BUILDING MASTER SUMMARY")
    logger.info("=" * 80)
    
    master_summary = build_master_summary(
        sector_summaries=sector_summaries,
        overall_start_time=overall_start_time,
        overall_end_time=overall_end_time
    )
    


    #=========================================================================
    #  FINAL SUMMARY LOG
    #=========================================================================
    
    logger.info("\n" + "=" * 80)
    logger.info("🎯 MASTER DAILY FLOW - COMPLETE")
    logger.info("=" * 80)
    logger.info(f"   Date:                 {calculation_date}")
    logger.info(f"   Total Duration:       {master_summary['execution']['total_duration_seconds']:.2f}s")
    logger.info(f"   Sectors Processed:    {master_summary['execution']['total_sectors']}")
    logger.info(f"   Successful:           {master_summary['execution']['successful_sectors']}")
    logger.info(f"   Failed:               {master_summary['execution']['failed_sectors']}")
    logger.info("-" * 80)
    logger.info("   SECTOR BREAKDOWN:")
    

    for sector_summary in master_summary['sectors']:
        status_icon = "✅" if sector_summary.get('execution', {}).get('status') == 'success' else "❌"

        logger.info(
            f"   {status_icon} {sector_summary['sector']:25} "
            f"{sector_summary.get('storage', {}).get('total_records_processed', 0):>8,} records "
            f"{sector_summary.get('execution', {}).get('duration_seconds', 0):>8.2f}s "
        )
    
    logger.info("=" * 80)
    

    # determine overall status
    if master_summary['execution']['failed_sectors'] == 0:
        logger.info("🎉 ALL SECTORS PROCESSED SUCCESSFULLY!")
    
    elif master_summary['execution']['successful_sectors'] > 0:
        logger.warning(f"⚠️ COMPLETED WITH {master_summary['execution']['failed_sectors']} FAILED SECTORS")
    
    else:
        logger.error("❌ ALL SECTORS FAILED")
    

    logger.info("=" * 80)
    
    return master_summary