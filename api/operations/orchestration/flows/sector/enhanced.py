"""
Sector Flows - Enhanced Wrapper
==============================================================
Generic enhanced flow wrapper that work for any sector flow

"""

from typing import Dict, Callable, Any



def enhanced_flow_wrapper(
    flow_fn: Callable,
    sector_name: str,
    base_config_name: str = 'base_config.yaml',
    **kwargs

) -> Dict[str, Any]:
    
    """

    Wrapper that converts ANY full flow into the enhanced version.
    This constructs config paths automatically and calls the provided flow function.
    
    Assumes config structure:
        project_root/
        ├── base_config.yaml        # global settings (root dir)
        └── {sector_name}/
            ├── pipeline_config.yaml
            └── metrics_config.yaml
    
    Returns:
        Whatever the wrapped flow returns
        
    """
    
    # EXTREMELY IMPORTANT IMPORT (MUST BE INSIDE THE FUNCTION)
    from api.routers.operations import CURRENT_PATH


    # auto-construct config paths
    pipeline_config_path = f"{CURRENT_PATH}/{sector_name}/config.yaml"
    metrics_config_path = f"{CURRENT_PATH}/{sector_name}/metrics.yaml"
    root_config_path = f"{CURRENT_PATH}/{base_config_name}"
    

    # call the actual flow with constructed paths + all other kwargs
    return flow_fn(
        sector_name=sector_name,
        pipeline_config_path=pipeline_config_path,
        metrics_config_path=metrics_config_path,
        root_config_path=root_config_path,
        **kwargs
    )