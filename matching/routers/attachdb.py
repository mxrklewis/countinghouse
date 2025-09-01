import httpx
import logging

import os
from dotenv import load_dotenv

load_dotenv()


logger = logging.getLogger()


# internal docker 
base_url = 'http://processor:8000/database'

POSTGRES_URL = os.environ.get('POSTGRES_URL')


def get_attached_databases():
    url = f'{base_url}/attached'
    
    response = httpx.get(url)
    
    data = response.json()
    dbs = data.get('attached_databases')

    aliases = [ db['alias'] for db in dbs ]
        
    return aliases



def attach_database(
    username: str
):
    DATABASES = {
        'machinelearning': {
                    'url': f'{POSTGRES_URL}/MachineLearning',
                    'alias': 'pg_machinelearning',
                    'db_type': 'postgres'
                },

        'user': {
                    'url': f'{POSTGRES_URL}/{username}',
                    'alias': f'pg_{username}',
                    'db_type': 'postgres'
                }
    }

    final_aliases = {}

    for database, json in DATABASES.items():

        alias = json['alias']

        url = f'{base_url}/attach'
    
        aliases = get_attached_databases()


        if alias in aliases:
            final_aliases[database] = alias
        
        else:
            payload = {
                'alias': json.get('alias'),
                'connection_string': json.get('url'),
                'db_type': json.get('db_type')
            }

            # attach db
            response = httpx.post(url, json=payload)

            logger.info(response)


            if response.is_success:
                final_aliases[database] = alias


    return final_aliases['user']