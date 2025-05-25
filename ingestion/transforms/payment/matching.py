
import httpx
import logging


from base import httpx_attach_db, httpx_query_db
from extras import _handle_response

from transforms.payment.setup import (
    NORMALIZED_TRANSACTIONS, 
    FINALIZED_COMPANIES,
    FINALIZED_CONTACTS,
    FINALIZED_DEALS
)



MATCHING_URL = 'http://localhost:8001'



logger = logging.getLogger('initialize-transaction-matching')




# ENTITIES = transactions | customers

def run_stripe_entity_batch_matching_api(entity): 
    # run matching API

    payload = {
        'entity_type': entity,
        'limit': 1000,
        'min_confidence': 0.4,
        'auto_accept_threshold': 0.9
    }

    url = f'{MATCHING_URL}/matching/stripe/batch'

    response = httpx.post(url, json=payload)


    return _handle_response(response)






def stripe_entity_matching(
    entity: str
):
    
    # attach databases [standalone]


    # standardize
    entity = entity.lower()

    # created normalized views
    if 'transaction' in entity:
        transactions_response = httpx_query_db(NORMALIZED_TRANSACTIONS)
        
    else:
        data = ''
        customers_response = httpx_query_db(data) # <-- NORMALIZED_CUSTOMERS



    # created finalized views
    companies_response = httpx_query_db(FINALIZED_COMPANIES)
    contacts_response = httpx_query_db(FINALIZED_CONTACTS)
    deals_response = httpx_query_db(FINALIZED_DEALS)

   
    # log responses
    responses = {
        'Companies': companies_response,
        'Contacts': contacts_response,
        'Deals': deals_response
    }

    if 'transaction' in entity:
        responses['Transactions'] = transactions_response
    else:
        responses['Customers'] = customers_response


    for name, response in responses.items():
        if response.get('success'):
            logger.info(f'✅ Normalized {name} View Created')
        else:
            logger.info(f'❌ Normalized {name} View NOT Created')


    
    # run batch matching
    final_response = run_stripe_entity_batch_matching_api(entity)

    entity = entity.capitalize()

    # returns True (boolean)
    if final_response.get('success'):
        return {
            'status': 'success',
            'message': f'✅ Success: {entity} linked to Companies',
            'details': final_response
        }
    
    else:
        return {
            'status': 'failed',
            'message': f'❌ Failed: {entity} could not be linked to Companies',
            'details': final_response
        } 
        
    
# upsert entity from matches into final?