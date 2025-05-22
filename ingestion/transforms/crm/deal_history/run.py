import logging

from transforms.crm.deal_history.backfill import DEAL_STAGE_BACKFILL
from transforms.crm.deal_history.history import UPDATE_DEAL_STAGE_HISTORY

from base import httpx_query_db


logger = logging.getLogger('initialize-deal-stage-scan')



def deal_stage_history_scan():

    backfill_counter = 0
    update_history_counter = 0
    
    for query in DEAL_STAGE_BACKFILL:
        backfill_response = httpx_query_db(query)

        if backfill_response.get('success'):
            backfill_counter += 1


    for query in UPDATE_DEAL_STAGE_HISTORY:
        update_history_response = httpx_query_db(query)

        if update_history_response.get('success'):
            update_history_counter += 1

    
    
    backfill = backfill_response.get('data', {}).get('data', [])[0]
    update_history = update_history_response.get('data', {}).get('data', [])

    if backfill['unique_opportunities'] == backfill['total_records'] != 0:
        logger.info(f'{backfill['unique_opportunities']} Opportunities Backfilled' )

    
    if backfill_counter == len(DEAL_STAGE_BACKFILL):
        logger.info('✅ Deal Stage Backfill Scan Executed')
    else:
        logger.info('❌ Deal Stage Backfill Scan NOT Executed')

    
    if update_history_counter == len(UPDATE_DEAL_STAGE_HISTORY):
        logger.info('✅ Deal Stage History Update Scan Executed')
    else:
        logger.info('❌ Deal Stage History Update Scan NOT Executed')



    return {
        'backfill': backfill, 
        'history': update_history[0] if update_history is not None else 'Executed'
    }