"""
Core Flows - Main and Convinience
===============================================================================
Most Enhanced and Simplified Flows For Day to Day Use ! 

Only Master Flows (enter one sector to run a single flow)
"""

from typing import List
from pathlib import Path

from datetime import date
from prefect import flow

from api.operations.orchestration.flows.master.main import master_daily_flow
from api.operations.orchestration.flows.master.convinience import (
    master_backfill_flow,
    master_replay_flow,
    master_catchup_flow,
    master_health_check_flow
)

from api.operations.orchestration.builders import (
    get_all_sector_functions,
)





#==============================================================================
#                              MAIN FLOWS
#==============================================================================

@flow(
    name="master_daily",
    description="Run daily flow for multiple sectors and generate master summary",
    log_prints=True
)

def run_master_daily(
    sectors_to_run: List[str],
    calculation_date: date = None,
    sectors_base_path: str = None
):
    """
    Ultra Enhanced Master Flow - auto-imports everything!

    Example:
        >>> master = run_master_daily(
        ...     ['account_engagement', 'deal_health'],
        ...     date.today(),
        ...     sectors_base_path='data_pipelines/'
        ... )

    Returns: Master summary
    """

    print("\n" + "="*60)
    print("🔍 DEBUG INFO")
    print("="*60)
    print(f"Current working directory: {Path.cwd()}")
    print(f"Script location: {Path(__file__).parent}")
    print("="*60)


    # get yesterday's date
    if calculation_date is None:
        calculation_date = date.today()
    

    # auto-build the map
    sectors_map = get_all_sector_functions(sectors_to_run, sectors_base_path)
    

    # run master flow
    return master_daily_flow(
        sectors_to_run=sectors_to_run,
        sector_functions_map=sectors_map,
        calculation_date=calculation_date
    )







#==============================================================================
#                              CONVINIENCE FLOWS
#==============================================================================


@flow(
    name="master_backfill",
    description="Backfill multiple sectors for a date range",
    log_prints=True
)

def run_master_backfill(
    sectors_to_run: List[str],
    start_date: date,
    end_date: date,
    inter_date_delay: float = 1.0,
    sectors_base_path: str = None
):
    """
    Ultra-enhanced master backfill - auto-imports everything

    Example:
        >>> master = run_master_backfill(
        ...     ['account_engagement', 'deal_health'],
        ...     date(2025, 1, 1),
        ...     date(2025, 1, 31),
        ...     sectors_base_path='data_pipelines'
        ... )
        
    Returns: Master backfill summary
    """
    
    # auto-build the map
    sectors_map = get_all_sector_functions(sectors_to_run, sectors_base_path)
    

    # run master backfill
    return master_backfill_flow(
        sectors_to_run=sectors_to_run,
        sector_functions_map=sectors_map,
        start_date=start_date,
        end_date=end_date,
        inter_date_delay=inter_date_delay
    )







@flow(
    name="master_replay",
    description="Replay specific dates for multiple sectors",
    log_prints=True
)

def run_master_replay(
    sectors_to_run: List[str],
    dates_to_replay: List[date],
    sectors_base_path: str = None
):
    """
    Ultra-simplified master replay - auto-imports everything!
        
    Example:
        >>> master = run_master_replay(
        ...     ['account_engagement', 'deal_health'],
        ...     [date(2025, 1, 15), date(2025, 1, 20)],
        ...     sectors_base_path='data_pipelines'
        ... )

    Returns: Master replay summary
    """

    # auto-build the map
    sectors_map = get_all_sector_functions(sectors_to_run, sectors_base_path)
    

    # run master replay
    return master_replay_flow(
        sectors_to_run=sectors_to_run,
        sector_functions_map=sectors_map,
        dates_to_replay=dates_to_replay
    )







@flow(
    name="master_catchup",
    description="Find and fill missing dates for multiple sectors",
    log_prints=True
)

def run_master_catchup(
    sectors_to_run: List[str],
    start_date: date,
    end_date: date,
    sectors_base_path: str = None
):
    """
    Ultra-simplified master catchup - auto-imports everything!
        
    Example:
        >>> master = run_master_catchup(
        ...     ['account_engagement', 'deal_health'],
        ...     date(2025, 1, 1),
        ...     date(2025, 1, 31),
        ...     sectors_base_path='data_pipelines'
        ... )

    Returns: Master catchup summary
    """
    
    # auto-build the map
    sectors_map = get_all_sector_functions(sectors_to_run, sectors_base_path)
    

    # run master catchup
    return master_catchup_flow(
        sectors_to_run=sectors_to_run,
        sector_functions_map=sectors_map,
        start_date=start_date,
        end_date=end_date
    )







@flow(
    name="master_health_check",
    description="Run health checks for multiple sectors",
    log_prints=True
)

def run_master_health_check(
    sectors_to_run: List[str],
    calculation_date: date = None,
    sectors_base_path: str = None
):
    """
    Ultra-enhanced master health check - auto-imports everything!
        
    Example:
        >>> master = run_master_health_check(
        ...     ['account_engagement', 'deal_health'],
        ...     sectors_base_path='data_pipelines'
        ... )

            
    Returns: Master health check summary
    """
    
    if calculation_date is None:
        calculation_date = date.today()
    

    # auto-build the map
    sectors_map = get_all_sector_functions(sectors_to_run, sectors_base_path)
    

    # run master health check
    return master_health_check_flow(
        sectors_to_run=sectors_to_run,
        sector_functions_map=sectors_map,
        calculation_date=calculation_date
    )






"""
    USAGE
=============================================================================

from orchestration.core import (
    run_master_daily,
    run_master_backfill,
    run_master_replay,
    run_master_catchup,
    run_master_health_check
)

sectors = ['account_engagement', 'deal_health']

# Daily
master = run_master_daily(sectors, date.today(), sectors_base_path='data_pipelines')

# Backfill
master = run_master_backfill(sectors, date(2025, 1, 1), date(2025, 1, 31), sectors_base_path='data_pipelines')

# Replay
master = run_master_replay(sectors, [date(2025, 1, 15)], sectors_base_path='data_pipelines')

# Catchup
master = run_master_catchup(sectors, date(2025, 1, 1), date(2025, 1, 31), sectors_base_path='data_pipelines')

# Health Check
master = run_master_health_check(sectors, sectors_base_path='data_pipelines')

"""