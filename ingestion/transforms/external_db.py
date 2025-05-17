from typing import Optional
import httpx
from pathlib import Path

import os
from dotenv import load_dotenv


load_dotenv()

def get_duckdb_db():
    path = '/app/api/external-db/user.duckdb'

    return path


SOURCE_PATH = os.environ.get('SOURCE_PATH')


# EXPORTED TO PROCESSOR
# TO BE CALLED AS AN API 

def read_local_db(
    source_path: Optional[str] = None
):
    """
    Returns Binary data
    """
    if not source_path:
        source_path = SOURCE_PATH

    # open source file and read data (get bytes: binary data)
    with open (source_path, 'rb') as file:
        data = file.read()

    return data



def load_db(
    data: any
):
    
    dir_path = '/app/api/other_db'

    dest_path = f'{dir_path}/external.duckdb'


    # open the file we're writing to (save bytes: binary data)
    with open (dest_path, 'wb') as file:
        file.write(data)

    return {
        'success': True,
        'details': 'External Database mounted to volume'
    }




DATABASE_URL = 'http://localhost:8002'

from base import serialize_for_json
import base64

def get_duckdb_db_major():

    data = read_local_db()

    data_b64 = base64.b64encode(data).decode("ascii")

    url = f'{DATABASE_URL}/add-external-db'

    payload = {
        'data': data_b64
    }

    response = httpx.post(url, json=payload)

    print(response)