
import logging
import os
from dotenv import load_dotenv

load_dotenv()

from base import httpx_query_db
from TABLES import DEAL_MATCHES

from transforms.crm.deals.sql import DEAL_LINKS_TABLE, DEAL_LINKING_ENGINE
from transforms.crm.deals.setup import INSERT_DEAL_MATCHES



# store in env 
POSTGRES_URL = os.environ.get('POSTGRES_URL')


logger = logging.getLogger('initialize-deal-matching')




# database was already attached 


def run_deal_matching():

    # ----------------------------------------------------------------
    #  create unmatched deals table 
    # ----------------------------------------------------------------

    sql = f"""

        CREATE TABLE IF NOT EXISTS unmatched_deals AS

            SELECT DISTINCT d.*
            FROM raw_deals d

            WHERE
            
                NOT EXISTS (SELECT 1 FROM {DEAL_MATCHES} m WHERE m.deal_id = d.id)
                
                OR

                NOT EXISTS (SELECT 1 FROM {DEAL_MATCHES});

    """


    create_unmatched_deals = httpx_query_db(sql)

    if create_unmatched_deals.get('success'):
        logger.info('✅ Unmatched Deals Table Created')
    
    else:
        logger.info('❌ Unmatched Deals Table NOT Created')




    # ----------------------------------------------------------------
    #  run matching 
    # ----------------------------------------------------------------

    create_linking_table = httpx_query_db(DEAL_LINKS_TABLE)

    run_linking_engine = httpx_query_db(DEAL_LINKING_ENGINE)


    if run_linking_engine.get('success') == 'true' and create_linking_table.get('success'):
        logger.info('✅ Success: Deals Linked to Entities')
    
    else:
        logger.info('❌ Failed: Deals NOT linked to Entities')




    # ----------------------------------------------------------------
    # upsert into deal_matches
    # ----------------------------------------------------------------

    insert_matches = httpx_query_db(INSERT_DEAL_MATCHES)   # uses pg_user.public.deal_matches


    if insert_matches.get('success'):
        logger.info('✅ Success: Linked Deals Safely Stored')
    
    else:
        logger.info('❌ Failed: Linked Deals were not Stored')



    return None 