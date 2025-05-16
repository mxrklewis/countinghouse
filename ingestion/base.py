import httpx
import logging

from typing import Optional
from extras import _handle_response, pretty_print
from decimal import Decimal
from uuid import UUID
from datetime import datetime, date


logger = logging.getLogger('initialize-httpx-database')



# get from env 
DATABASE_URL = 'http://localhost:8002/database'




def httpx_query_db(
   data: dict[str, any]

):   
    """
    Executes SQL queries via Database API
    """

    try:
        payload = {
            "sql": data
        }
   

        response = httpx.post(DATABASE_URL, json=payload)

        formatted_response = _handle_response(response)
        pretty_print(formatted_response)

        return formatted_response


    except Exception as e:
        logger.error('Database API Error: {e}')




def httpx_attach_db(
    host_url: str,
    alias: str,
    db_type: str
):
    """
    Attaches any external database via Database API
    """
    
    url = f'{DATABASE_URL}/attach'
    
    try:
        # define payload
        payload = {
            'alias': alias,
            'connection_string': host_url,
            'db_type': db_type
        }


        response = httpx.post(url, json=payload)   # better than requests

        formatted_response = _handle_response(response)
        pretty_print(formatted_response)

        return formatted_response


    except Exception as e:
        logger.error(f'Database API Error: {e}')





def log(
        response: str,
        success_msg: str,
        error_msg: str
):
    
    if response.get('success'):
        logger.info(f'✅ Success: {success_msg}')
    
    else:
        logger.info(f'❌ Failed: {error_msg}')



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