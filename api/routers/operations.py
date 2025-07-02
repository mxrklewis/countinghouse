from datetime import date

from typing import List, Optional
from fastapi import APIRouter, HTTPException


from api.operations.orchestration.core import (
    run_master_daily,
    run_master_backfill,
    run_master_catchup,
    run_master_replay
)

from api.operations.utilities import (
    resolve_sectors,
    Engine
)



router = APIRouter()



"""
EXTREMELY IMPORTANT IMPORT
imported in :
    sector_daily_flow 
    enhanced_flow_wrapper
"""

CURRENT_PATH = '/app/api/operations'  # dont change for this api setup





# ================= SPECIFIC ROUTES FIRST =======================

# you have the option to add 'custom options' eventually


@router.get("/run/daily")

def run_daily_operations(
    calculation_date: Optional[date] = None,
    engine: Engine = Engine.ALL,
):
    """
    Run Daily Operations For One or Multiple Sectors 

    Choose from a set of engines to run
    """
    
    working_date = calculation_date or date.today()

    try:

        sectors = resolve_sectors(
            engine=engine
        )

        master = run_master_daily(sectors, working_date, CURRENT_PATH)

        return master 


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")
    





@router.get("/run/backfill")

def run_backfill_operations(
    start_date: date,
    end_date: date,
    inter_date_delay: float = 1.0,
    engine: Engine = Engine.ALL,
):
    """
    Backfills One or Multiple Sectors for a date range.

    Choose from a set of engines to run
    """

    try:

        sectors = resolve_sectors(
            engine=engine
        )

        master = run_master_backfill(
            sectors_to_run=sectors,
            start_date=start_date,
            end_date=end_date,
            inter_date_delay=inter_date_delay,
            sectors_base_path=CURRENT_PATH
        )

        return master 


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")
    





@router.get("/run/catchup")

def run_catchup_operations(
    start_date: date,
    end_date: date,
    engine: Engine = Engine.ALL
):
    """
    Intelligently finds and fill missing dates for One or Multiple Sectors. 

    Choose from a set of engines to run
    """

    try:

        sectors = resolve_sectors(
            engine=engine
        )

        master = run_master_catchup(
            sectors_to_run=sectors,
            start_date=start_date,
            end_date=end_date,
            sectors_base_path=CURRENT_PATH
        )

        return master 


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")






@router.get("/run/replay")

def run_replay_operations(
    dates_to_replay: List[date],
    engine: Engine = Engine.ALL,
):
    """
    Replay specific dates for One or Multiple Sectors.

    Choose from a set of engines to run
    """

    try:

        sectors = resolve_sectors(
            engine=engine
        )

        master = run_master_replay(
            sectors_to_run=sectors,
            dates_to_replay=dates_to_replay,
            sectors_base_path=CURRENT_PATH
        )

        return master 


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")