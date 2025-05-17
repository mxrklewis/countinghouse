
import time
import logging
import os
from dotenv import load_dotenv

load_dotenv()

from base import httpx_attach_db
from transforms.external_db import get_duckdb_db


# store in env
# POSTGRES_URL will change eventually

POSTGRES_URL = os.environ.get('POSTGRES_URL')
USER_DB = 'RefinedBase'


EXTERNAL_DUCKDB = get_duckdb_db()


DATABASES = {
    'machinelearning': {
                'url': f'{POSTGRES_URL}/MachineLearning',
                'alias': 'pg_machinelearning',
                'db_type': 'postgres'
            },

    'user': {
                'url': f'{POSTGRES_URL}/{USER_DB}',
                'alias': 'pg_user',   # fixed
                'db_type': 'postgres'
            },

    'export': {
                'url': EXTERNAL_DUCKDB,
                'alias': 'duck_export',   # fixed
                'db_type': 'duckdb'
            },
}



logger = logging.getLogger('initialize-attach-db')



def attach_relevant_databases():
    
    responses = []

    for database, json in DATABASES.items():    # not .values()
        
        response = httpx_attach_db(

            host_url= json.get('url'),
            alias=json.get('alias'),
            db_type=json.get('db_type')
        )
        

        # capitalize the first letter for proper formatting
        database = database.capitalize()

        if response.get('success'):
            logger.info(f'✅ {database} Database Retrieved')

        else:
            logger.info(f'❌ {database} Database Could NOT be Retrieved')

        
        # wait for 1 sec in between
        time.sleep(1)

        responses.append(response)

    
    
    return responses