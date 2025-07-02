"""
Builder Helper Functions (3)
===============================================================================
Roles:
    - Auto-import sector functions based on naming conventions.
    - Supports imports for multiple sectors at once.
    - Loads the list of sectors from config file.

"""

import importlib
import sys
import yaml
from pathlib import Path

from typing import Dict, Callable, List
from api.database.initialize import logger



# ==============================================================================
#  AUTO-IMPORT SINGLE SECTOR FUNCTIONS
# ==============================================================================

def get_sector_functions(
    sector_name: str,
    sectors_base_path: str = None
) -> Dict[str, Callable]:
    
    """
    Dynamically import sector functions from SEPARATE files.
    

    SUPPORTS FLEXIBLE PATHS:
    - If sectors_base_path is None: searches from current working directory
    - If sectors_base_path is relative: resolves from current working directory
    - If sectors_base_path is absolute: uses as-is
    

    File Structure:
    - {sectors_base_path}/{sector_name}/processor.py → process_{sector_name}_data()
    - {sectors_base_path}/{sector_name}/upsert.py    → upsert_{sector_name}_records()
    - {sectors_base_path}/{sector_name}/metrics.py   → extract_{sector_name}_metrics()
    

    Args:
        sector_name: Sector name (e.g., 'account_engagement')
        sectors_base_path: Base path where sectors are located (optional)
                          - None: search from current directory
                          - 'data_pipelines': relative path from current dir
                          - '/absolute/path/to/sectors': absolute path
        
    Returns:
        Dict with processor, upsert, and metrics functions
        {
            'processor': <function>,
            'upsert': <function>,
            'metrics': <function>
        }
        
    Raises:
        ImportError: If modules don't exist
        AttributeError: If functions don't exist
        
    Example:
        >>> # From current directory
        >>> funcs = get_sector_functions('account_engagement')
        
        >>> # From relative path
        >>> funcs = get_sector_functions('account_engagement', 'data_pipelines')
        
        >>> # From absolute path
        >>> funcs = get_sector_functions('account_engagement', '/home/user/sectors')
    """

    logger.info(f"🔌 Auto-importing functions for sector: {sector_name}")
    
    # handle base path
    path_added = False

    if sectors_base_path:
        # convert to Path object (handles both relative and absolute)
        sectors_path = Path(sectors_base_path).resolve()
        
        logger.info(f"   📁 Using sectors base path: {sectors_path}")
        
        # add to sys.path if not already there
        if str(sectors_path) not in sys.path:
            sys.path.insert(0, str(sectors_path))

            path_added = True
            logger.info(f"   ✅ Added to Python path")
    
    else:
        logger.info(f"   📁 Searching from current directory")
    

    try:
        # Import PROCESSOR module
        processor_module_name = f'{sector_name}.processor'
        processor_module = importlib.import_module(processor_module_name)

        processor_fn_name = f'process_{sector_name}' # EXACT NAMING STRUCTURE
        processor_fn = getattr(processor_module, processor_fn_name)
        
        logger.info(f"   ✅ Loaded processor: {processor_module_name}.{processor_fn_name}")
        

        # Import UPSERT module
        upsert_module_name = f'{sector_name}.upsert'
        upsert_module = importlib.import_module(upsert_module_name)
        
        upsert_fn_name = f'{sector_name}_upsert'  # EXACT NAMING STRUCTURE
        upsert_fn = getattr(upsert_module, upsert_fn_name)
        
        logger.info(f"   ✅ Loaded upsert:    {upsert_module_name}.{upsert_fn_name}")
        

        # Import METRICS module (optional)
        metric_fn = None
        try:
            metrics_module_name = f'{sector_name}.metrics'
            metrics_module = importlib.import_module(metrics_module_name)
           
            metrics_fn_name = f'extract_{sector_name}_metrics'
            metric_fn = getattr(metrics_module, metrics_fn_name)
            
            logger.info(f"   ✅ Loaded metrics:   {metrics_module_name}.{metrics_fn_name}")
        
        except (ImportError, AttributeError) as e:
            logger.warning(f"   ⚠️ Metrics function not found (optional): {str(e)}")
        

        return {
            'processor': processor_fn,
            'upsert': upsert_fn,
            'metrics': metric_fn
        }
        

    except ImportError as e:
        logger.error(f"❌ Could not import modules for sector '{sector_name}': {str(e)}")
        
        if sectors_base_path:
            logger.error(f"   Searched in: {Path(sectors_base_path).resolve() / sector_name}")
        
        else:
            logger.error(f"   Searched in: {Path.cwd() / sector_name}")
        
        raise ImportError(
            f"Sector modules not found for '{sector_name}'. "
            f"Expected structure: {sector_name}/processor.py and {sector_name}/upsert.py"
        )
    

    except AttributeError as e:
        logger.error(f"❌ Could not find required functions in {sector_name} modules: {str(e)}")
        
        raise AttributeError(
            f"Missing required functions in {sector_name} modules. "
            f"Expected: process_{sector_name}_data, {sector_name}_upsert"
        )
    

    finally:
        # clean up: remove from sys.path if we added it
        if path_added and sectors_base_path:
            
            sectors_path_str = str(Path(sectors_base_path).resolve())
            
            if sectors_path_str in sys.path:
                sys.path.remove(sectors_path_str)








def get_subsector_upsert_function(
    sector_name: str,
    sectors_base_path: str = None

) -> Dict[str, Callable]:

    logger.info(f"🔌 Auto-importing upsert function for sector: {sector_name}")


    # handle base path
    path_added = False

    if sectors_base_path:
        # convert to Path object (handles both relative and absolute)
        sectors_path = Path(sectors_base_path).resolve()
        
        logger.info(f"   📁 Using sectors base path: {sectors_path}")
        
        # add to sys.path if not already there
        if str(sectors_path) not in sys.path:
            sys.path.insert(0, str(sectors_path))

            path_added = True
            logger.info(f"   ✅ Added to Python path")
    
    else:
        logger.info(f"   📁 Searching from current directory")
    



    try:
        # Import UPSERT module
        upsert_module_name = f'{sector_name}.upsert'
        upsert_module = importlib.import_module(upsert_module_name)
        
        upsert_fn_name = f'{sector_name}_upsert'  # EXACT NAMING STRUCTURE
        upsert_fn = getattr(upsert_module, upsert_fn_name)
        
        logger.info(f"   ✅ Loaded upsert:    {upsert_module_name}.{upsert_fn_name}")
        
        return {
            'upsert': upsert_fn,
        }

    except ImportError as e:
        logger.error(f"❌ Could not import modules for sector '{sector_name}': {str(e)}")
        raise ImportError(
            f"Sector modules not found for '{sector_name}'. "
            f"Expected: {sector_name}/upsert.py"
        )
    

    except AttributeError as e:
        logger.error(f"❌ Could not find required functions in {sector_name} modules: {str(e)}")
        raise AttributeError(
            f"Missing required functions in {sector_name} modules. "
            f"Expected: {sector_name}_upsert"
        )
    

    finally:
        # clean up: remove from sys.path if we added it
        if path_added and sectors_base_path:
            
            sectors_path_str = str(Path(sectors_base_path).resolve())
            
            if sectors_path_str in sys.path:
                sys.path.remove(sectors_path_str)






# ==============================================================================
# AUTO-IMPORT MULTIPLE SECTORS FUNCTIONS
# ==============================================================================

def get_all_sector_functions(
    sector_names: List[str],
    sectors_base_path: str = None
) -> Dict[str, Dict[str, Callable]]:
    """
    Auto-import functions for multiple sectors with flexible path support.
    
    This builds the sector_functions_map automatically!
    
    Args:
        sector_names: List of sector names
        sectors_base_path: Base path where sectors are located (optional)
                          - None: search from current directory
                          - 'data_pipelines': relative path
                          - '/absolute/path': absolute path
        
        
    Example:
        >>> # From current directory
        >>> sectors_map = get_all_sector_functions(['account_engagement', 'deal_health'])
        
        >>> # From relative path
        >>> sectors_map = get_all_sector_functions(
        ...     ['account_engagement', 'deal_health'],
        ...     sectors_base_path='data_pipelines'
        ... )
        
        >>> # From absolute path
        >>> sectors_map = get_all_sector_functions(
        ...     ['account_engagement', 'deal_health'],
        ...     sectors_base_path='/home/user/project/sectors'
        ... )
    """

    logger.info(f"🔌 Auto-importing functions for {len(sector_names)} sectors...")
    

    if sectors_base_path:
        from pathlib import Path
        resolved_path = Path(sectors_base_path).resolve()
        logger.info(f"   📁 Base path: {resolved_path}")
    

    sectors_map = {}
    failed_sectors = []
    

    for sector_name in sector_names:
        try:
            sectors_map[sector_name] = get_sector_functions(
                sector_name,
                sectors_base_path=sectors_base_path
            )

        except (ImportError, AttributeError) as e:
            logger.error(f"❌ Failed to load sector '{sector_name}': {str(e)}")
            failed_sectors.append(sector_name)
    

    if failed_sectors:
        logger.warning(f"⚠️ Failed to load {len(failed_sectors)} sectors: {failed_sectors}")
    
    logger.info(f"✅ Successfully loaded {len(sectors_map)}/{len(sector_names)} sectors")
    
    return sectors_map







# ==============================================================================
#  LOAD SECTORS FROM CONFIG
# ==============================================================================

def get_sectors_from_config(config_path: str = 'base_config.yaml') -> List[str]:
    """
    Load list of sectors from config file.
    
    Expects config to have a 'sectors' key with a list of sector names.
    
    Args:
        config_path: Path to config file
        
    Returns:
        List of sector names
    """

    logger.info(f"📄 Loading sectors from config: {config_path}")
    

    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)
    
    sectors = config.get('sectors', [])
    

    if not sectors:
        logger.warning("⚠️ No sectors found in config")
        return []
    

    logger.info(f"✅ Found {len(sectors)} sectors in config: {sectors}")
    return sectors