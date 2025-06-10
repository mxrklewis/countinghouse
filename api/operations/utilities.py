from enum import Enum

from typing import List, Optional
from fastapi import HTTPException




class Engine(str, Enum):
    ALL = 'All'
    ACCOUNTS = 'Accounts Engine'
    OPPORTUNITIES = 'Opportunities Engine'
    REVENUE = 'Revenue Engine'
    CUSTOM = 'custom'




VALID_SECTORS = ['account_engagement', 'deal_health', 'all_revenue_data']



def resolve_sectors(
    engine: Engine = Engine.ALL,
    custom_options: Optional[List[str]] = None
):
    
    sectors = []

    try:
        
        if engine == Engine.CUSTOM:

            if not custom_options:
                raise HTTPException(
                    status_code=400, 
                    detail="You chose Custom Options but provided no list!")
            

            # VALIDATION: check for any items in options that aren't in VALID_SECTORS - we use a set
            invalid_sectors = set(custom_options) - set(VALID_SECTORS)

            if invalid_sectors:
                raise HTTPException(
                    status_code=400, 
                    detail=f"Invalid sectors detected: {invalid_sectors}. Allowed sectors are: {VALID_SECTORS}")
                
            
            sectors = custom_options

        
        elif engine == Engine.ALL:
            sectors = VALID_SECTORS


        elif engine == Engine.ACCOUNTS:        
            sectors = ['account_engagement']


        elif engine == Engine.OPPORTUNITIES:        
            sectors = ['deal_health']

        
        elif engine == Engine.REVENUE:        
            sectors = ['all_revenue_data']


        return sectors


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")