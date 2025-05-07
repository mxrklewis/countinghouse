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





