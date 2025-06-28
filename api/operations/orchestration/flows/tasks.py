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

