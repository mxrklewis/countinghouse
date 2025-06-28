"""
Sector Flows - Main & Convenience Orchestration
==============================================================
Generic flow templates that work for any sector.

"""

from typing import Dict, Callable, Any, Optional
from datetime import date, datetime

from prefect import flow
from api.database.initialize import logger

from collections import defaultdict

from api.operations.orchestration.flows.sector.enhanced import enhanced_flow_wrapper
from api.operations.orchestration.builders import get_subsector_upsert_function


# import tasks
from api.operations.orchestration.flows.tasks import (
    load_configs,
    validate_tables,
    setup_schema,
    process_sector_data,
    store_data,
    retention_policy,
    generate_summary
)



@flow(
    name="sector_daily",
    description="Generic daily flow for any sector",
    log_prints=True
)

def enhanced_sector_daily_flow(
    sector_name: str,
    calculation_date: date,
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    base_config_name: str = 'base_config.yaml'
) -> Dict[str, Any]:
    
    """
    Enhanced daily flow - auto-detects config paths.
    """
    
    return enhanced_flow_wrapper(
        flow_fn=sector_daily_flow,          
        sector_name=sector_name,            
        base_config_name=base_config_name,
        calculation_date=calculation_date,
        processor_fn=processor_fn,
        upsert_fn=upsert_fn,
        metric_extractor_fn=metric_extractor_fn
    )



def sector_daily_flow(
    sector_name: str,
    calculation_date: date,
    pipeline_config_path: str,
    metrics_config_path: str,
    processor_fn: Callable,
    upsert_fn: Callable,
    metric_extractor_fn: Optional[Callable] = None,
    root_config_path: str = None
    
) -> Dict[str, Any]:
    
    
    # EXTREMELY IMPORTANT IMPORT (MUST BE INSIDE THE FUNCTION)
    from api.routers.operations import CURRENT_PATH
    
    
    start_time = datetime.now()
    
    logger.info("=" * 70)
    logger.info(f"🚀 DAILY FLOW: {sector_name.upper()}")
    logger.info(f"📅 Date: {calculation_date}")
    logger.info("=" * 70)
    

    try:
        # Step 1: Load configuration (returns SectorConfig object)
        sector_config = load_configs(
            sector_name=sector_name,
            pipeline_config_path=pipeline_config_path,
            metrics_config_path=metrics_config_path,
            root_config_path=root_config_path
        )
        
        # merge 
        config = sector_config.merge_all()



        # Step 2: Validate tables (HARD GATE)
        validation_results = validate_tables(config)


        # Step 3: Setup database schema
        schema_result = setup_schema(config)



        # Step 4: Process sector data
        records = process_sector_data(
            calculation_date,
            config,
            processor_fn
        )
        
        if not records:
            logger.warning("⚠️ No records generated")
            return {
                'status': 'completed',
                'message': 'No records to process',
                'sector': sector_name,
                'calculation_date': calculation_date,
                'timestamp': datetime.now()
            }
        

        print(records)

        # Step 5: Store data
        first_item = records[0]

        has_top_level_data = any(
            isinstance(v, (str, int, float, bool, type(None))) # check for actual values 
            for v in first_item.values()
        )


        if not has_top_level_data:
            # === MULTI TABLE ===
            logger.info(f"🔀 Detected multi-table output in list structure")


            # 1. initialize buckets for each sector
            sector_batches = defaultdict(list)


            # 2. flatten the list: collect all records into their respective sector buckets
            for row in records:

                for sub_sector, data in row.items():
                    # specific fix: ensure we always append a clean dictionary, not a list
                    if isinstance(data, list):
                        sector_batches[sub_sector].extend(data)
                    
                    else:
                        sector_batches[sub_sector].append(data)


            # 3. insert complete batches (One DB call per sector)
            for sub_sector_name, batch_data in sector_batches.items():
                try:
                    sub_funcs = get_subsector_upsert_function(sub_sector_name, CURRENT_PATH)
                    sub_upsert_fn = sub_funcs['upsert']
                    
                    logger.info(f"  -> Upserting batch of {len(batch_data)} records for '{sub_sector_name}'")

                    storage_stats = store_data(
                        batch_data, 
                        sub_upsert_fn, 
                        sub_sector_name 
                    )

                except Exception as e:
                    logger.error(f"❌ FAILED TO STORE BATCH {sub_sector_name}: {str(e)}")

        else:
            # === SINGLE TABLE ===
            storage_stats = store_data(
                records,
                upsert_fn,
                sector_name
            )


        # Step 6: Apply retention policy 
        retention_result = retention_policy(config) # handles dates within


        # Step 7: Generate comprehensive summary
        summary = generate_summary(
            sector_name,
            calculation_date,
            validation_results,  # ADDED
            schema_result,       # ADDED
            storage_stats,
            start_time,
            config,
            retention_result,
            metric_extractor_fn
        )
                
   
        logger.info(f"🎉 Daily flow completed successfully for {sector_name}!")
        return summary



    except Exception as e:
        logger.error(f"❌ Flow failed: {str(e)}")
        return {
            'status': 'failed',
            'error': str(e),
            'sector': sector_name,
            'calculation_date': calculation_date,
            'execution_time_seconds': (datetime.now() - start_time).total_seconds(),
            'timestamp': datetime.now()
        }