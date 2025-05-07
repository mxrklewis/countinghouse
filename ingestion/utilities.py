import requests
import httpx
import json
import logging

from typing import Optional, Any
from pydantic import BaseModel


logger = logging.getLogger('http-database-caller')


endpoints = ['health', 'busy', 'reset', 'tables', 'attach']


# get from env
database_url = 'http://localhost:8002/database'




def _handle_response(response: requests.Response) -> dict[str, Any]:
    """
    Internal helper that standardizes the output format.
    """

    result = {
        "success": response.ok,
        "status_code": response.status_code,
        "data": None,
        "error": None
    }

    # attempt to parse JSON, fallback to text if API returns raw string
    try:
        content = response.json()
    
    except ValueError:
        content = response.text


    # 1.success
    if response.ok:
        logger.info(f"✅ Query Successful ({response.status_code})")
        result["data"] = content
        
    # 2.error
    else:
        logger.warning(f"⚠️  Request Failed ({response.status_code})")
        result["error"] = content

    return result




# http://processor:8000 not 8002

def http_database_caller(
    endpoint: Optional[str] = None,
    data: Optional[dict[str, any]] = None,
    params: Optional[dict[str, any]] = None,
    post: Optional[bool] = None
):
    """
    Wrapper for calling Database API

    Uses:
        GET: params = params 
        POST: json = payload 
    """

    if endpoint:
        # strip endpoints with '/' in them
        endpoint = endpoint[1:] if endpoint.startswith("/") else endpoint

        # convert endpoints to lowercase
        endpoint = endpoint.lower()

        # check if endpoint exists
        if endpoint not in endpoints :
            return {
                'error': 'Invalid Endpoint'
            }
        
        url = f'http://localhost:8002/database/{endpoint}'


    elif endpoint is None:
        url = 'http://localhost:8002/database'
        
 
    try:
        if endpoint is None :
            # ensure post = True to avoid accidental endpoint hit     
            if not post:
                return {
                    'error': 'set Post to True',
                    'endpoint': f'{url}'
                }
            
            payload = {
                "sql": data
            }

            response = requests.post(url, json=payload) # payload


        elif endpoint == 'health' :
            response = requests.get(url) # params 

        
