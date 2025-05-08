import httpx

import json
import logging

from typing import Any
from pydantic import BaseModel

from decimal import Decimal
from uuid import UUID
from datetime import datetime, date


logger = logging.getLogger('initialize-base')



def _handle_response(response: httpx.Response ) -> dict[str, Any]:
    """
    Internal helper that standardizes the output format.
    """

    result = {
        'success': response.is_success, # boolean - True or False
        'status_code': response.status_code,
        'data': None,
        'error': None
    }


    # attempt to parse JSON, fallback to text if API returns raw string
    try:
        content = response.json()
    
    except ValueError:
        content = response.text


    # 1.success
    if response.is_success:
        logger.info(f"✅ Query Successful ({response.status_code})")
        result["data"] = content
        

    # 2.error
    else:
        logger.warning(f"⚠️  Request Failed ({response.status_code})")
        result["error"] = content


    return result





def pretty_print(data: Any, indent: int = 4) -> None:
    """
    Pretty print any data structure including Pydantic models, lists, dicts, etc.
    """

    def convert_to_dict(obj: Any) -> Any:
        """
        Recursively convert Pydantic models to dicts
        """
        
        if isinstance(obj, BaseModel):
            return obj.model_dump()
       
        elif isinstance(obj, list):
            return [convert_to_dict(item) for item in obj]
        
        elif isinstance(obj, dict):
            return {key: convert_to_dict(value) for key, value in obj.items()}
       
        else:
            return obj
    

    try:
        converted_data = convert_to_dict(data)
        print(json.dumps(converted_data, indent=indent, default=str))
    
    except Exception as e:
        # fallback: just print the object as-is
        print(f"Could not JSON serialize: {e}")
        print(data)




def serialize_for_json(obj):
    """
    Recursively convert objects to JSON-serializable types.
    Call this before json.dumps() to handle Decimal, datetime, etc.
    """
    if isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, (datetime, date)):
        return obj.isoformat()
    elif isinstance(obj, UUID):
        return str(obj)
    elif isinstance(obj, set):
        return list(obj)
    elif isinstance(obj, bytes):
        return obj.decode('utf-8')
    elif isinstance(obj, dict):
        return {key: serialize_for_json(value) for key, value in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [serialize_for_json(item) for item in obj]
    else:
        return obj