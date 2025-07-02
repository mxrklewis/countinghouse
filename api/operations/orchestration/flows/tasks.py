"""
Flow Task Wrappers
=============================================================================
Thin Prefect task wrappers around existing utility functions.
"""

from typing import Dict, List, Callable, Any, Optional
from datetime import date, datetime
from prefect import task

from dataclasses import dataclass


# import your existing functions
from api.database.initialize import load_config, logger
from api.database.tablechecks import validate_all_tables
from api.database.targetfunctions import manage_target_table
from api.database.upsertexecutors import batch_upsert
from api.database.targetfunctions import apply_retention_policy

# import utilities
from api.operations.orchestration.flows.utilities import build_sector_summary




@dataclass

class SectorConfig:
    """
    Smart configuration container with automatic merging
    """

    sector_name: str
    pipeline_config: Dict
    metrics_config: Dict
    root_config: Optional[Dict] = None
    
    
    def merge_all(self) -> Dict:
        """
        Merge all configs into ONE FLAT dict.
        """

        merged = {}
        
        # start with root (lowest priority)
        if self.root_config:
            merged.update(self.root_config)
        
        # override with metrics
        merged.update(self.metrics_config)
        
        # override with pipeline (highest priority)
        merged.update(self.pipeline_config)
        
        return merged




# ==============================================================================
# TASK 1: Load Configuration
# ==============================================================================

@task(
    name="load_configs",
    description="Load all sector configs and return SectorConfig object",
    retries=2,
    retry_delay_seconds=5
)

def load_configs(
    sector_name: str,
    pipeline_config_path: str,
    metrics_config_path: str,
    root_config_path: str = None
) -> SectorConfig:
    
    """
    Load all configuration files and return SectorConfig object.
    
    Returns:
        SectorConfig object (call .merge_all() to get flat dict)

    """

    logger.info(f"⚙️ Loading configs for {sector_name}...")
    

    # load root config (optional)
    root_config = None

    if root_config_path:
        try:
            root_config = load_config(root_config_path)
            logger.info(f"   ✅ Base config loaded")
        
        except FileNotFoundError:
            logger.info("   ℹ️ No base config (optional)")
    

    # load pipeline config (required)
    pipeline_config = load_config(pipeline_config_path)
    logger.info(f"   ✅ Pipeline config loaded")
    

    # load metrics config (required)
    metrics_config = load_config(metrics_config_path)
    logger.info(f"   ✅ Metrics config loaded")
    

    # create SectorConfig object
    sector_config = SectorConfig(
        sector_name=sector_name,
        pipeline_config=pipeline_config,
        metrics_config=metrics_config,
        root_config=root_config
    )
    

    logger.info(f"✅ All configs loaded for {sector_name}")
    return sector_config







# ==============================================================================
# TASK 2: Validate Tables (Hard Gate)
# ==============================================================================

@task(
    name="validate_tables",
    description="Validate source tables exist and have required columns",
    retries=1,
    retry_delay_seconds=3
)

def validate_tables(config: Dict) -> Dict[str, bool]:


    logger.info("🚪 HARD GATE: Validating tables...")
    

    validation_results = validate_all_tables(config)
    

    failed_reports = []

    for table, status in validation_results.items():
    
        specific_failures = [check_name for check_name, passed in status.items() if not passed]
        
        if specific_failures:
            reason_str = ", ".join(specific_failures)
            failed_reports.append(f"{table} failed on: [{reason_str}]")


    if failed_reports:
        error_summary = "\n".join(failed_reports)
        logger.error(f"❌ Database Validation Failed:\n{error_summary}")

        return {
            'status': 'failed',
            'message': f"Validation failed for {len(failed_reports)} tables.",
            'grounds': error_summary,  
            'details': validation_results 
        }


    logger.info("✅ All tables passed all checks.")

    return {
        'status': 'success',
        'message': "All tables validated.",
        'details': validation_results
    }








# ==============================================================================
# TASK 3: Setup Database Schema
# ==============================================================================

@task(
    name="setup_schema",
    description="Create target tables and indexes if needed",
    retries=2,
    retry_delay_seconds=5
)

def setup_schema(config: Dict) -> Dict[str, Any]:


    logger.info("🏗️ Setting up database schema...")
    
    
    result = manage_target_table(config)


    # identify which specific checks returned False
    failed_report = [check for check, passed in result.items() if not passed]

    if failed_report:
        reasons = ", ".join(failed_report)

        logger.error(f"❌ Schema setup failed on grounds: {reasons}")

        return {
            'status': 'failed',
            'message': reasons,
            'details': result
        }


    logger.info("✅ Schema setup: success")

    return {
        'status': 'success',
        'details': result
    }







# ==============================================================================
# TASK 4: Process Sector Data (Wrapper for sector-specific logic)
# ==============================================================================

@task(
    name="process_sector_data",
    description="Process sector-specific data",
    retries=3,
    retry_delay_seconds=[10, 30, 60]
)

def process_sector_data(
    calculation_date: date,
    config: Dict,
    processor_fn: Callable
) -> List[Dict]:
    
    """
    Generic task that calls sector-specific processing function.
    
    Args:
        calculation_date: Date to process
        config: Configuration dict
        processor_fn: Sector-specific processor function
        
    Returns:
        List of records to upsert
    """

    logger.info(f"⚙️ Processing data for {calculation_date}...")

    # Call sector-specific processor - NOTE : CONFIG IS ALWAYS BEFORE CALC_DATE
    records = processor_fn(config, calculation_date)
    
    logger.info(f"✅ Generated {len(records)} records")
    return records
    






# ==============================================================================
# TASK 5: Store Data 
# ==============================================================================

@task(
    name="store_data",
    description="Batch upsert records to database",
    retries=3,
    retry_delay_seconds=[10, 30, 60]
)

def store_data(
    records: List[Dict],
    upsert_fn: Callable,
    entity_name: str
) -> Dict[str, int]:
   

    logger.info(f"💾 Storing {len(records)} records for {entity_name}...")
     
    results = batch_upsert(records, upsert_fn, entity_name)


    if results["error_count"] > 0:
        logger.warning(
            f"⚠️ {results['error_count']} records failed out of {results['total_records']}"
        )

    else:
        logger.info("✅ Entire batch processed successfully.")

    
    return results






# ==============================================================================
# TASK 6: Apply Retention Policy
# ==============================================================================

@task(
    name="retention_policy",
    description="Clean up old data based on retention policy",
    retries=2,
    retry_delay_seconds=10
)

def retention_policy(
    config: Dict
) -> Dict[str, Any]:
 

    logger.info("🗑️  Applying retention policy...")
    
    results = apply_retention_policy(config)

    return results







# ==============================================================================
# TASK 7: Generate Comprehensive Summary
# ==============================================================================

@task(
    name="generate_summary",
    description="Generate comprehensive flow execution summary",
    retries=1,
    retry_delay_seconds=5
)

def generate_summary(
    sector_name: str,
    calculation_date: date,
    validation_results: Dict,
    schema_results: Dict,
    storage_stats: Dict,
    start_time: datetime,
    config: Dict,
    retention_stats: Dict = None,
    metric_extractor_fn: Optional[Callable] = None

) -> Dict[str, Any]:
    
    
    logger.info("📊 Generating summary...")
    
    execution_time_seconds = (datetime.now() - start_time).total_seconds()
    

    # extract sector metrics
    sector_metrics = {}
    errors = []
    
    if metric_extractor_fn:
        try:
            sector_metrics = metric_extractor_fn(calculation_date, config)
            logger.info("✅ Metrics extracted")
        
        except Exception as e:
            error_msg = f"Error extracting metrics: {str(e)}"
            logger.error(f"⚠️ {error_msg}")
            errors.append(error_msg)
            sector_metrics = {'error': str(e)}
    

    # PURE PASS THROUGH - build using utilities 
    summary = build_sector_summary(
        sector_name=sector_name,
        calculation_date=calculation_date,
        execution_time_seconds=execution_time_seconds,
        validation_results=validation_results,
        schema_results=schema_results,
        storage_stats=storage_stats,
        sector_metrics=sector_metrics,
        retention_stats=retention_stats,
        errors=errors if errors else None
    )
    
    summary['timestamp'] = datetime.now()
    
    logger.info("✅ Summary generated")
    return summary